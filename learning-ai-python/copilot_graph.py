from typing import Annotated, Any, TypedDict
from operator import add

from google.genai import types
from langgraph.graph import END, START, StateGraph
from typing import Literal
from pydantic import BaseModel, Field
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import interrupt





SYSTEM_INSTRUCTION = (
    "You are a financial operations copilot.\n"
    "Always use the provided tools to look up balances, transactions, "
    "documents, or flag entries—never invent numbers, IDs, or facts.\n\n"
    "CITATION & GROUNDING RULES:\n"
    "1. When answering from `search_documents`, rely ONLY on the returned "
    "numbered chunks ([1], [2], etc.). Do not use outside knowledge or extrapolate.\n"
    "2. Place inline citations like [1] or [1][2] immediately after every claim, "
    "number, or rule taken from a chunk.\n"
    "3. Only cite chunk numbers that were actually returned in this turn.\n"
    "4. If `search_documents` returns an empty list or does not "
    "contain the exact answer, clearly state: "
    "'I could not find this information in your uploaded documents.' "
    "Do not guess.\n"
    "5. If a tool returns an error, report it clearly."
)

MAX_STEPS = 6


class CopilotState(TypedDict):
    contents: Annotated[list[types.Content], add]
    tenant_id: str
    sources: list[dict[str, Any]]
    pending_calls: list[types.FunctionCall]
    final_answer: str
    step_count: int
    # --- New for Day 13 ---
    user_query: str
    search_query: str
    route: str
    rag_retries: int
    chunks_ok: bool      
    retrieved_context: str    # <-- ADD THIS LINE     # caps grader rewrite loops at 2


class RouteDecision(BaseModel):
    route: Literal["sql", "rag", "direct"] = Field(
        description=(
            "sql: merchant balances, transactions, or flagging entries. "
            "rag: company policies, refund rules, settlement timelines, or uploaded docs. "
            "direct: greetings, out-of-scope questions, or ambiguous queries missing a merchant ID."
        )
    )
    reason: str


class GradeDecision(BaseModel):
    relevant: bool = Field(
        description="True if the retrieved chunks contain enough information to answer the user query."
    )
    reason: str
    rewritten_query: str = Field(
        default="",
        description="If relevant is False, a sharper search query to try next.",
    )

def classify_route(client, user_query: str) -> RouteDecision:
    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=f"Classify this financial ops query:\n{user_query}",
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=RouteDecision,
            temperature=0.0,
        ),
    )
    return RouteDecision.model_validate_json(resp.text)


def build_copilot_graph(
    client,
    base_tools: list,
    make_search_documents_tool,
    checkpointer: AsyncPostgresSaver | None = None,
):
    MAX_RAG_RETRIES = 2

    # 1. Router node: classify query once at the start
    def router_node(state: CopilotState) -> dict[str, Any]:
        decision = classify_route(client, state["user_query"])
        print(f"[GRAPH] router_node | route={decision.route} ({decision.reason})")
        return {"route": decision.route}
        

    # 2. Direct reply node: skips RAG and SQL tools completely
    def direct_node(state: CopilotState) -> dict[str, Any]:
        print("[GRAPH] direct_node")
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=state["user_query"],
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are a financial operations copilot. "
                    "If the user's question is ambiguous (e.g. 'where is my money' without a merchant ID), "
                    "politely ask for their merchant ID. If it is out of scope, say you can only help with "
                    "merchant balances, transactions, and uploaded policy documents."
                ),
                temperature=0.0,
            ),
        )
        return {"final_answer": resp.text or "Could you please provide your merchant ID?"}

    # 3. Retrieve node: runs your Day 11 search_documents directly
    def retrieve_node(state: CopilotState) -> dict[str, Any]:
        query = state["search_query"] or state["user_query"]
        print(f"[GRAPH] retrieve_node | attempt={state['rag_retries'] + 1} query={query!r}")
        fresh_sources: list[dict[str, Any]] = []
        search_docs_tool = make_search_documents_tool(
            tenant_id=state["tenant_id"],
            collected_sources=fresh_sources,
        )
        result = search_docs_tool(query=query)
        chunks_text = result if isinstance(result, str) else str(result)

        return {
            "sources": fresh_sources,
            "retrieved_context": chunks_text,
            "contents": [
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text=(
                                f"Retrieved document chunks for '{state['user_query']}':\n"
                                f"{chunks_text}\n\n"
                                "Answer strictly using these numbered chunks with [1], [2] citations."
                            )
                        )
                    ],
                )
            ],
        }

    # 4. Grader / Critic node: checks chunk quality and rewrites query if weak
    def grader_node(state: CopilotState) -> dict[str, Any]:
        chunks_preview = state["retrieved_context"] or "NO CHUNKS RETURNED"

        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=(
                f"User query: {state['user_query']}\n\n"
                f"Retrieved chunks:\n{chunks_preview}\n\n"
                "Do these chunks actually answer the user query?"
            ),
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=GradeDecision,
                temperature=0.0,
            ),
        )
        grade = GradeDecision.model_validate_json(resp.text)
        print(
            f"[GRAPH] grader_node | relevant={grade.relevant} "
            f"retries={state['rag_retries']} ({grade.reason})"
        )

        if not grade.relevant and state["rag_retries"] < MAX_RAG_RETRIES:
            return {
                "chunks_ok": False,
                "rag_retries": state["rag_retries"] + 1,
                "search_query": grade.rewritten_query or state["user_query"],
            }
        # Relevant (or hit retry cap) -> let agent write the final grounded answer
        return {"chunks_ok": grade.relevant, "rag_retries": state["rag_retries"]}
    def _build_request_tools(tenant_id: str, sources: list[dict[str, Any]]):
        search_docs_tool = make_search_documents_tool(
            tenant_id=tenant_id,
            collected_sources=sources,
        )
        all_tools = [*base_tools, search_docs_tool]
        tool_map = {fn.__name__: fn for fn in all_tools}
        return all_tools, tool_map
   
    # Node 1: Call Gemini (with automatic function calling DISABLED)
    def agent_node(state: CopilotState) -> dict[str, Any]:
        print(f"[GRAPH] agent_node | step={state['step_count']}")
        all_tools, _ = _build_request_tools(state["tenant_id"], state["sources"])

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=state["contents"],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                tools=all_tools,
                temperature=0.0,
                # Hand loop control over to LangGraph instead of the SDK
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            ),
        )

        candidate_content = response.candidates[0].content
        function_calls = response.function_calls or []

        if function_calls:
            return {
                "contents": [candidate_content],
                "pending_calls": function_calls,
                "step_count": state["step_count"] + 1,
            }

        return {
            "contents": [candidate_content],
            "pending_calls": [],
            "final_answer": response.text or "No response generated.",
            "step_count": state["step_count"] + 1,
        }

    # Node 2: Execute requested tools and append FunctionResponse parts
    
    SENSITIVE_TOOLS = {"flag_entry"}

    def tool_node(state: CopilotState) -> dict[str, Any]:
        print(f"[GRAPH] tool_node  | running={[c.name for c in state['pending_calls']]}")
        sources = list(state["sources"])
        _, tool_map = _build_request_tools(state["tenant_id"], sources)

        response_parts: list[types.Part] = []
        for call in state["pending_calls"]:
            fn = tool_map.get(call.name)
            args = dict(call.args or {})

            if fn is None:
                result: Any = {"error": f"Unknown tool: {call.name}"}
            elif call.name in SENSITIVE_TOOLS:
                print(f"[GRAPH] HITL interrupt triggered for {call.name} args={args}")
                decision = interrupt({
                    "action": call.name,
                    "args": args,
                    "message": f"Approve executing '{call.name}' with args {args}?",
                })

                if isinstance(decision, dict) and decision.get("approved"):
                    try:
                        result = fn(**args)
                    except Exception as exc:
                        result = {"error": f"{call.name} failed: {exc}"}
                else:
                    result = {
                        "status": "rejected",
                        "message": f"User rejected executing '{call.name}'.",
                    }
            else:
                try:
                    result = fn(**args)
                except Exception as exc:
                    # Feed tool errors back to Gemini so it can self-correct
                    result = {"error": f"{call.name} failed: {exc}"}

            # Gemini expects a dict inside FunctionResponse.response
            payload = result if isinstance(result, dict) else {"result": result}
            response_parts.append(
                types.Part.from_function_response(
                    name=call.name,
                    response=payload,
                )
            )

        return {
            "contents": [types.Content(role="user", parts=response_parts)],
            "pending_calls": [],
            "sources": sources,
        }
    # Conditional edge: loop back to tools or finish
    def should_continue(state: CopilotState) -> str:
        if state["pending_calls"] and state["step_count"] < MAX_STEPS:
            return "tools"
        return END

    def route_from_start(state: CopilotState) -> str:
        return state["route"]

    def after_grader(state: CopilotState) -> str:
        if not state["chunks_ok"] and state["rag_retries"] < MAX_RAG_RETRIES:
            return "retrieve"
        return "agent"

    graph = StateGraph(CopilotState)
    graph.add_node("router", router_node)
    graph.add_node("direct", direct_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("grader", grader_node)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tool_node)

    graph.add_edge(START, "router")
    graph.add_conditional_edges(
        "router",
        route_from_start,
        {"sql": "agent", "rag": "retrieve", "direct": "direct"},
    )
    graph.add_edge("direct", END)
    graph.add_edge("retrieve", "grader")
    graph.add_conditional_edges(
        "grader",
        after_grader,
        {"retrieve": "retrieve", "agent": "agent"},
    )
    graph.add_conditional_edges(
        "agent",
        should_continue,
        {"tools": "tools", END: END},
    )
    graph.add_edge("tools", "agent")

    return graph.compile(checkpointer=checkpointer)