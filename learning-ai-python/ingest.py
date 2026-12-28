import pymupdf  # PyMuPDF
from db import get_conn
from rag import embed_text


def init_chunks_table():
    with get_conn() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS document_chunks (
                id SERIAL PRIMARY KEY,
                source TEXT NOT NULL,
                page INT NOT NULL,
                chunk_index INT NOT NULL,
                tenant_id TEXT NOT NULL DEFAULT 'default',
                content TEXT NOT NULL,
                embedding vector(3072)
            );
        """)
    print("document_chunks table ready.")


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 150) -> list[str]:
    """Splits text into overlapping chunks starting and ending on whole words."""
    text = " ".join(text.split())
    if not text:
        return []

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]

        if end < len(text):
            last_period = chunk.rfind(". ")
            last_space = chunk.rfind(" ")
            cut = last_period + 1 if last_period > chunk_size * 0.6 else last_space
            if cut > 0:
                chunk = text[start : start + cut]
                end = start + cut

        chunk = chunk.strip()
        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        next_start = max(end - overlap, start + 1)
        if next_start > 0 and text[next_start - 1] != " ":
            next_space = text.find(" ", next_start)
            if next_space != -1 and next_space < end:
                next_start = next_space + 1
        start = next_start

    return chunks

def ingest_pdf_bytes(
    pdf_bytes: bytes,
    filename: str,
    tenant_id: str = "default",
    chunk_size: int = 800,
    overlap: int = 150,
) -> dict:
    """Parses a PDF page by page, chunks with overlap, embeds, and saves to pgvector."""
    init_chunks_table()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")

    total_chunks = 0
    with get_conn() as conn:
        for page_num, page in enumerate(doc, start=1):
            raw_text = page.get_text("text")
            chunks = chunk_text(raw_text, chunk_size=chunk_size, overlap=overlap)

            for idx, chunk in enumerate(chunks):
                vec = embed_text(chunk, task_type="RETRIEVAL_DOCUMENT")
                conn.execute(
                    """
                    INSERT INTO document_chunks (source, page, chunk_index, tenant_id, content, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (filename, page_num, idx, tenant_id, chunk, vec),
                )
                total_chunks += 1

    return {
        "source": filename,
        "pages": len(doc),
        "chunks_inserted": total_chunks,
        "tenant_id": tenant_id,
    }


if __name__ == "__main__":
    init_chunks_table()