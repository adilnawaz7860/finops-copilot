import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types
import psycopg
from pgvector.psycopg import register_vector
from functools import lru_cache

USE_LOCAL_RERANKER = os.getenv("USE_LOCAL_RERANKER", "false").lower() == "true"
RERANK_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L6-v2"

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgrespassword@localhost:5433/copilot",
)
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 3072

client = genai.Client()


def get_conn():
    conn = psycopg.connect(DB_URL, autocommit=True)
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    register_vector(conn)
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS compliance_policies (
                id BIGSERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding vector({EMBEDDING_DIM})
            )
        """)


def embed_text(text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]:
    result = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=text,
        config=types.EmbedContentConfig(task_type=task_type),
    )
    return result.embeddings[0].values


def load_and_index_policies(file_path: str = "policies.txt"):
    init_db()
    raw = Path(file_path).read_text(encoding="utf-8").strip()

    # Each policy block is separated by a blank line
    blocks = [b.strip() for b in raw.split("\n\n") if b.strip()]

    with get_conn() as conn:
        # Clear old rows so re-running this script doesn't create duplicates
        conn.execute("TRUNCATE TABLE compliance_policies")

        for block in blocks:
            lines = block.splitlines()
            title = lines[0].strip()
            content = "\n".join(lines).strip()
            vector = embed_text(content, task_type="RETRIEVAL_DOCUMENT")

            conn.execute(
                """
                INSERT INTO compliance_policies (title, content, embedding)
                VALUES (%s, %s, %s)
                """,
                (title, content, vector),
            )
            print(f"Indexed: {title}")

    print(f"\nDone! Stored {len(blocks)} policy chunks in pgvector.")


def search_compliance_policies(query: str, top_k: int = 2) -> list[dict]:
    """Search internal compliance policies by semantic similarity."""
    query_vec = embed_text(query, task_type="RETRIEVAL_QUERY")

    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT title, content, 1 - (embedding <=> %s::vector) AS similarity
            FROM compliance_policies
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (query_vec, query_vec, top_k),
        ).fetchall()

    return [
        {
            "title": row[0],
            "content": row[1],
            "similarity": round(float(row[2]), 4),
        }
        for row in rows
    ]





@lru_cache(maxsize=1)
def get_reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANK_MODEL_NAME)


def rerank_chunks(query: str, chunks: list[dict], top_k: int = 5) -> list[dict]:
    """Use local CrossEncoder when USE_LOCAL_RERANKER=true, else RRF passthrough."""
    if not chunks:
        return []

    if not USE_LOCAL_RERANKER:
        results = []
        for chunk in chunks[:top_k]:
            updated = dict(chunk)
            updated["rerank_score"] = round(float(chunk.get("rrf_score", 0.0)), 6)
            results.append(updated)
        return results

    model = get_reranker()
    scores = model.predict([(query, chunk["content"]) for chunk in chunks])

    reranked = []
    for chunk, score in zip(chunks, scores):
        updated = dict(chunk)
        updated["rerank_score"] = round(float(score), 4)
        reranked.append(updated)

    reranked.sort(key=lambda x: x["rerank_score"], reverse=True)
    return reranked[:top_k]



def search_documents(query: str, tenant_id: str = "default", top_k: int = 5) -> list[dict]:
    """Hybrid search (pgvector + tsvector RRF) followed by cross-encoder reranking."""
    clean_query = rewrite_query(query)
    query_vec = embed_text(clean_query, task_type="RETRIEVAL_QUERY")
    candidate_k = max(top_k * 4, 20)

    with get_conn() as conn:
        rows = conn.execute(
            """
            WITH vector_search AS (
                SELECT
                    id,
                    source,
                    page,
                    chunk_index,
                    content,
                    1 - (embedding::halfvec(3072) <=> %s::halfvec(3072)) AS similarity,
                    ROW_NUMBER() OVER (
                        ORDER BY embedding::halfvec(3072) <=> %s::halfvec(3072)
                    ) AS rank
                FROM document_chunks
                WHERE tenant_id = %s
                ORDER BY embedding::halfvec(3072) <=> %s::halfvec(3072)
                LIMIT %s
            ),
            text_search AS (
                SELECT
                    id,
                    source,
                    page,
                    chunk_index,
                    content,
                    ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) AS text_score,
                    ROW_NUMBER() OVER (
                        ORDER BY ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) DESC
                    ) AS rank
                FROM document_chunks
                WHERE tenant_id = %s
                  AND tsv @@ websearch_to_tsquery('english', %s)
                ORDER BY ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) DESC
                LIMIT %s
            )
            SELECT
                COALESCE(v.source, t.source) AS source,
                COALESCE(v.page, t.page) AS page,
                COALESCE(v.chunk_index, t.chunk_index) AS chunk_index,
                COALESCE(v.content, t.content) AS content,
                COALESCE(v.similarity, 0.0) AS similarity,
                COALESCE(t.text_score, 0.0) AS text_score,
                COALESCE(1.0 / (60 + v.rank), 0.0)
                    + COALESCE(1.0 / (60 + t.rank), 0.0) AS rrf_score
            FROM vector_search v
            FULL OUTER JOIN text_search t ON v.id = t.id
            ORDER BY rrf_score DESC
            LIMIT %s
            """,
            (
                # vector_search CTE
                query_vec,
                query_vec,
                tenant_id,
                query_vec,
                candidate_k,
                # text_search CTE (use raw `query` so exact IDs aren't rewritten away)
                query,
                query,
                tenant_id,
                query,
                query,
                candidate_k,
                # final LIMIT: fetch all ~20 fused candidates for reranking
                candidate_k,
            ),
        ).fetchall()

    candidates = [
        {
            "source": row[0],
            "page": row[1],
            "chunk_index": row[2],
            "content": row[3],
            "similarity": round(float(row[4]), 4),
            "text_score": round(float(row[5]), 4),
            "rrf_score": round(float(row[6]), 6),
        }
        for row in rows
    ]

    return rerank_chunks(query, candidates, top_k=top_k)

def rewrite_query(user_query: str) -> str:
    """Rewrites a conversational question into a focused semantic search query."""
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=(
            "Rewrite the following user question into a concise, keyword-rich search query "
            "for retrieving relevant passages from internal documents. "
            "Return only the rewritten query, nothing else.\n\n"
            f"Question: {user_query}"
        ),
    )
    rewritten = (response.text or "").strip()
    print(f"[RAG rewrite] '{user_query}' -> '{rewritten}'")
    return rewritten if rewritten else user_query


def make_search_documents_tool(
    tenant_id: str,
    collected_sources: list[dict] | None = None,
):
    """Returns a tenant-locked search tool so the LLM cannot override tenant_id."""
    seen_indices: dict[tuple[str, int, int], int] = {}

    def search_docs(query: str, top_k: int = 5) -> list[dict]:
        """Search uploaded PDF document chunks relevant to the user's question."""
        results = search_documents(query=query, tenant_id=tenant_id, top_k=top_k)
        annotated_results: list[dict] = []

        for item in results:
            key = (item["source"], item["page"], item["chunk_index"])

            if key in seen_indices:
                citation_id = seen_indices[key]
            else:
                citation_id = (
                    len(collected_sources) + 1
                    if collected_sources is not None
                    else len(seen_indices) + 1
                )
                seen_indices[key] = citation_id
                if collected_sources is not None:
                    collected_sources.append(
                        {
                            "index": citation_id,
                            "source": item["source"],
                            "page": item["page"],
                            "chunk_index": item["chunk_index"],
                            "similarity": item.get("similarity"),
                            "text_score": item.get("text_score"),
                            "rrf_score": item.get("rrf_score"),
                            "rerank_score": item.get("rerank_score"),
                        }
                    )

            annotated_results.append(
                {
                    "citation_id": f"[{citation_id}]",
                    "source": item["source"],
                    "page": item["page"],
                    "chunk_index": item["chunk_index"],
                    "content": item["content"],
                }
            )

        return annotated_results

    search_docs.__name__ = "search_documents"
    return search_docs

if __name__ == "__main__":
    load_and_index_policies("policies.txt")

    test_query = "What is the limit for flagging a merchant payout?"
    print(f"\nTest query: {test_query}\n")
    for match in search_compliance_policies(test_query, top_k=2):
        print(f"[{match['similarity']}] {match['title']}")
        print(f"  {match['content']}\n")