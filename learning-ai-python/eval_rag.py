from dotenv import load_dotenv
from google import genai
from google.genai import types
from langfuse import Evaluation, get_client
from pydantic import BaseModel, Field

load_dotenv()
langfuse = get_client()
client = genai.Client()

DATASET_NAME = "finops-rag-eval"


class JudgeScore(BaseModel):
    faithfulness: float = Field(
        description="Score from 0.0 to 1.0. 1.0 if every claim in the answer is supported by the context, 0.0 if it hallucinates unsupported facts."
    )
    relevance: float = Field(
        description="Score from 0.0 to 1.0. 1.0 if the answer directly addresses the question, 0.0 if off-topic."
    )
    reason: str = Field(description="Brief one-sentence explanation for the scores.")


def seed_rag_dataset():
    langfuse.create_dataset(
        name=DATASET_NAME,
        description="Golden RAG grounding cases for FinOps Copilot",
    )
    cases = [
        {
            "input": {
                "query": "What is our refund policy for chargebacks?",
                "context": "Standard chargebacks have a 7-business-day dispute window. Refunds are only issued if the merchant provides valid delivery proof within 48 hours of dispute notification.",
            },
            "expected_output": "Grounded answer mentioning 7 business days and 48-hour delivery proof.",
        },
        {
            "input": {
                "query": "Why did my settlement take 3 days?",
                "context": "Merchant settlements follow a T+2 business day SLA for standard accounts and T+1 for enterprise accounts. Weekends and bank holidays do not count as business days.",
            },
            "expected_output": "Grounded answer citing T+2 business days (excluding weekends/holidays).",
        },
        {
            "input": {
                "query": "Can I flag a transaction after a chargeback is settled?",
                "context": "Once a chargeback reaches 'Settled' status, the transaction is locked for automated flags. Manual escalation to Risk Ops is required via ticket.",
            },
            "expected_output": "Grounded answer saying automated flags are locked and manual Risk Ops escalation is required.",
        },
    ]
    for case in cases:
        langfuse.create_dataset_item(
            dataset_name=DATASET_NAME,
            input=case["input"],
            expected_output=case["expected_output"],
        )


def rag_task(*, item, **kwargs):
    # Replace this prompt call with your actual RAG answer node from copilot_graph.py when ready
    query = item.input["query"]
    context = item.input["context"]
    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=(
            "Answer the user question using ONLY the context below. "
            "If the context does not contain the answer, say you don't know.\n\n"
            f"Context:\n{context}\n\n"
            f"Question:\n{query}"
        ),
        config=types.GenerateContentConfig(temperature=0.0),
    )
    return resp.text


def llm_judge_evaluator(*, input, output, **kwargs):
    judge_prompt = f"""You are a strict RAG evaluator.

Question: {input["query"]}
Retrieved Context: {input["context"]}
Model Answer: {output}

Score faithfulness (supported ONLY by context) and relevance (answers the question)."""

    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=judge_prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=JudgeScore,
            temperature=0.0,
        ),
    )
    score = JudgeScore.model_validate_json(resp.text)
    return [
        Evaluation(name="faithfulness", value=score.faithfulness, comment=score.reason),
        Evaluation(name="relevance", value=score.relevance, comment=score.reason),
    ]


if __name__ == "__main__":
    # Uncomment ONLY on your very first run, then comment back out:
    # seed_rag_dataset()

    dataset = langfuse.get_dataset(DATASET_NAME)
    result = langfuse.run_experiment(
        name="rag-grounding-v1",
        description="LLM-as-a-judge faithfulness and relevance check",
        data=dataset.items,
        task=rag_task,
        evaluators=[llm_judge_evaluator],
    )
    print(result.format())
    langfuse.flush()