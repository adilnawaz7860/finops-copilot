import hashlib
import os
import redis
import jwt
import json

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException , File, Form, Request, UploadFile, status
from fastapi.concurrency import asynccontextmanager
from fastapi.responses import StreamingResponse
from google import genai
from google.genai import types
from langgraph.types import Command
from pydantic import BaseModel
from rag import make_search_documents_tool
from schemas import AskRequest, AskResponse, ChatRequest, ChatResponse, CopilotRequest, ExtractRequest, InvoiceData
import logging
from ingest import ingest_pdf_bytes
from tools import COPILOT_TOOLS
from fastapi.middleware.cors import CORSMiddleware
from copilot_graph import build_copilot_graph
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from openinference.instrumentation.google_genai import GoogleGenAIInstrumentor
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from guardrails import check_prompt_injection, redact_pii
from datetime import datetime, timedelta, timezone

class LoginRequest(BaseModel):
    email: str
    password: str

# Simple demo users map for now (replace with Postgres lookup later)
DEMO_USERS = {
    "admin@finops.local": {
        "password": "admin-password",
        "sub": "user_admin",
        "role": "admin",
        "tenant_id": "default",
    },
    "analyst@finops.local": {
        "password": "analyst-password",
        "sub": "user_analyst",
        "role": "analyst",
        "tenant_id": "default",
    },
}









load_dotenv()
langfuse = get_client()
GoogleGenAIInstrumentor().instrument()
client = genai.Client()
logger = logging.getLogger(__name__)
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgrespassword@localhost:5433/copilot",
)



@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncConnectionPool(
        conninfo=DATABASE_URL,
        max_size=10,
        max_idle=60,  # drop idle connections after 60s before Neon kills them
        check=AsyncConnectionPool.check_connection,  # ping before handing out a connection
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,  # avoids prepared statement issues with Neon pooler
        },
    ) as pool:
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()  # creates checkpoints tables in Postgres if missing
        app.state.copilot_graph = build_copilot_graph(
            client=client,
            base_tools=COPILOT_TOOLS,
            make_search_documents_tool=make_search_documents_tool,
            checkpointer=checkpointer,
        )
        yield
        langfuse.shutdown()

app = FastAPI(title="AI Copilot API", lifespan=lifespan)

chat_sessions = {}

# 1. Strict CORS (no "*" in prod)
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

# 2. Rate limiting (slowapi)
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# 3. Redis client (gracefully falls back if Redis isn't running locally yet)
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/1")
cache = redis.from_url(REDIS_URL, decode_responses=True)

# 4. JWT Auth dependency
JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-env")
JWT_ALGORITHM = "HS256"
bearer_scheme = HTTPBearer()

def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload  # e.g. {"sub": "user_1", "role": "analyst"}
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )


def cache_key_for(query: str, role: str) -> str:
    digest = hashlib.sha256(f"{role}:{query.strip().lower()}".encode()).hexdigest()
    return f"finops:cache:{digest}"

@app.get("/health")
def health():
    return {"status": "ok"}





@app.post("/ask", response_model=AskResponse)
def ask(payload: AskRequest):
    print("1. Received question:", payload.question)
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=payload.question,
            config=types.GenerateContentConfig(
                system_instruction="Answer concisely and helpfully.",
                response_mime_type="application/json",
                response_schema=AskResponse,
            ),
        )
        print("2. Got response from Gemini:", response.text)
        return AskResponse.model_validate_json(response.text)
    except Exception:
        logger.exception("Error in /ask")
        raise HTTPException(status_code=500, detail="An error occurred while processing the request")


@app.post("/stream")
def stream_ask(payload: AskRequest):
    def generate():
        try:
            response = client.models.generate_content_stream(
                model="gemini-3.5-flash-lite",
                contents=payload.question,
                config=types.GenerateContentConfig(
                    system_instruction="Answer clearly in 3-4 sentences.",
                ),
            )
            for chunk in response:
                if chunk.text:
                    yield chunk.text
        except Exception:
            logger.exception("Error in /stream")
            yield "\n[Error]: Unable to complete the stream right now."

    return StreamingResponse(generate(), media_type="text/plain")

@app.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest):
    try:
        # Reuse existing session or start a new one
        if payload.session_id not in chat_sessions:
            chat_sessions[payload.session_id] = client.chats.create(
                model="gemini-3.5-flash-lite",
                config=types.GenerateContentConfig(
                    system_instruction="You are a concise, helpful assistant.",
                ),
            )

        session = chat_sessions[payload.session_id]
        response = session.send_message(payload.message)
        return ChatResponse(session_id=payload.session_id, reply=response.text)
    except Exception:
        logger.exception("Error in /chat")
        raise HTTPException(status_code=500, detail="An error occurred while processing the request")


@app.delete("/chat/{session_id}")
def delete_chat_session(session_id: str):
    print("Active sessions:", list(chat_sessions.keys()))
    print("Trying to delete:", session_id)

    if session_id in chat_sessions:
        del chat_sessions[session_id]
        return {"message": f"Session {session_id} deleted successfully"}
    raise HTTPException(
        status_code=404, detail=f"Session {session_id} not found"
    )


@app.post("/extract-invoice", response_model=InvoiceData)
def extract_invoice(payload: ExtractRequest):
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=(
                "Extract invoice details from the text below. "
                "Leave optional fields as null if they are not mentioned. "
                "Do not invent missing numbers or dates.\n\n"
                f"{payload.text}"
            ),
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=InvoiceData,
            ),
        )
        return InvoiceData.model_validate_json(response.text)
    except Exception:
        logger.exception("Invoice extraction failed")
        raise HTTPException(status_code=502, detail="Could not extract invoice details")



import json

@app.post("/copilot")
@limiter.limit("20/minute")
async def copilot(
    payload: CopilotRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    # 1. Input guardrails
    if check_prompt_injection(payload.query):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Query blocked by input safety guardrails.",
        )
    clean_query = redact_pii(payload.query)

    role = user.get("role", "analyst")
    tenant_id = payload.tenant_id or user.get("tenant_id", "default")
    thread_id = payload.thread_id or "default-thread"

    # 2. Check Redis cache (safe fallback if Redis hiccups)
    cache_key = cache_key_for(clean_query, f"{tenant_id}:{role}")
    try:
        cached = cache.get(cache_key)
        if cached:
            data = json.loads(cached)
            data["cached"] = True
            return data
    except redis.RedisError:
        logger.warning("Redis unavailable; skipping cache read")

    langfuse_handler = CallbackHandler()
    config = {
        "configurable": {"thread_id": thread_id, "role": role},
        "callbacks": [langfuse_handler],
        "metadata": {
            "langfuse_session_id": thread_id,
            "langfuse_user_id": user.get("sub", tenant_id),
            "langfuse_tags": ["finops-copilot", "copilot", role],
        },
    }

    try:
        initial_state = {
            "contents": [
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=clean_query)],
                )
            ],
            "tenant_id": tenant_id,
            "sources": [],
            "pending_calls": [],
            "final_answer": "",
            "step_count": 0,
            "user_query": clean_query,
            "search_query": clean_query,
            "route": "",
            "rag_retries": 0,
            "chunks_ok": False,
            "retrieved_context": "",
        }

        result = await request.app.state.copilot_graph.ainvoke(
            initial_state, config=config
        )

        # Never cache interrupted HITL approvals
        interrupts = result.get("__interrupt__")
        if interrupts:
            return {
                "status": "interrupted",
                "thread_id": thread_id,
                "interrupt": interrupts[0].value,
                "answer": "",
                "sources": result.get("sources", []),
                "cached": False,
            }

        response_body = {
            "status": "completed",
            "thread_id": thread_id,
            "answer": result.get("final_answer") or "No response generated.",
            "sources": result.get("sources", []),
            "cached": False,
        }

        # 3. Store completed read-only response in Redis for 5 minutes (300s)
        try:
            cache.setex(cache_key, 300, json.dumps(response_body))
        except redis.RedisError:
            logger.warning("Redis unavailable; skipping cache write")

        return response_body
    except Exception:
        logger.exception("Error in /copilot")
        raise HTTPException(
            status_code=500,
            detail="An error occurred while processing the copilot request",
        )


@app.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    tenant_id: str = Form("default"),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        result = ingest_pdf_bytes(pdf_bytes, filename=file.filename, tenant_id=tenant_id)
        return result
    except Exception:
        logger.exception("Error in /documents/upload")
        raise HTTPException(status_code=500, detail="Failed to ingest PDF document.")


class ResumeRequest(BaseModel):
    thread_id: str
    approved: bool

@app.post("/copilot/resume")
@limiter.limit("10/minute")
async def resume_copilot(
    payload: ResumeRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    # Least-privilege check: only privileged roles can approve/reject write actions
    if user.get("role") not in {"admin", "risk_ops"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to approve or reject actions.",
        )

    langfuse_handler = CallbackHandler()
    config = {
        "configurable": {
            "thread_id": payload.thread_id,
            "role": user.get("role"),
        },
        "callbacks": [langfuse_handler],
        "metadata": {
            "langfuse_session_id": payload.thread_id,
            "langfuse_user_id": user.get("sub", "unknown"),
            "langfuse_tags": ["finops-copilot", "resume"],
        },
    }
    try:
        result = await request.app.state.copilot_graph.ainvoke(
            Command(resume={"approved": payload.approved}),
            config=config,
        )

        interrupts = result.get("__interrupt__")
        if interrupts:
            return {
                "status": "interrupted",
                "thread_id": payload.thread_id,
                "interrupt": interrupts[0].value,
                "answer": "",
                "sources": result.get("sources", []),
            }

        return {
            "status": "completed",
            "thread_id": payload.thread_id,
            "answer": result.get("final_answer") or "No response generated.",
            "sources": result.get("sources", []),
        }
    except Exception:
        logger.exception("Error in /copilot/resume")
        raise HTTPException(
            status_code=500,
            detail="An error occurred while resuming the copilot request",
        )


@app.post("/auth/login")
def login(payload: LoginRequest):
    user = DEMO_USERS.get(payload.email.strip().lower())
    if not user or payload.password != user["password"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token_payload = {
        "sub": user["sub"],
        "role": user["role"],
        "tenant_id": user["tenant_id"],
        "exp": datetime.now(timezone.utc) + timedelta(hours=24),
    }
    token = jwt.encode(token_payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "email": payload.email,
            "role": user["role"],
            "tenant_id": user["tenant_id"],
        },
    }