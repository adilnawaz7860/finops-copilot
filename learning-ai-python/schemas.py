from pydantic import BaseModel, Field
from typing import Optional


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)


class AskResponse(BaseModel):
    answer: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    follow_up_suggestion: str


class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)

class CopilotRequest(BaseModel):
    query: str
    tenant_id: str = "default"
    thread_id: str | None = None

    
class ChatResponse(BaseModel):
    session_id: str
    reply: str

class DeleteSessionRequest(BaseModel):
    session_id : str = Field(..., min_length=1)


class LineItem(BaseModel):
    description: str
    quantity: int = Field(default=1, ge=1)
    unit_price: float = Field(..., ge=0.0)

class ExtractRequest(BaseModel):
    text: str = Field(..., min_length=5)

class InvoiceData(BaseModel):
    vendor_name: str
    invoice_number: str | None = None
    total_amount: float = Field(..., ge=0.0)
    currency: str = "INR"
    due_date: str | None = None
    line_items: list[LineItem] = Field(default_factory=list)





class SourceCitation(BaseModel):
    source: str
    page: int
    chunk_index: int
    similarity: float
    text_score: float = 0.0
    rrf_score: float = 0.0


class CopilotResponse(BaseModel):
    answer: str
    # ... keep any other existing fields you already have ...
    sources: list[SourceCitation] = Field(default_factory=list)

class SourceCitation(BaseModel):
    index: int
    source: str
    chunk_index: int
    page: Optional[int] = None
    score: Optional[float] = None
    rerank_score: Optional[float] = None
    content: Optional[str] = None