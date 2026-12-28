from dotenv import load_dotenv
from google import genai
from langfuse import Evaluation, get_client

from copilot_graph import classify_route

load_dotenv()
langfuse = get_client()
client = genai.Client()

DATASET_NAME = "finops-router-eval"


def seed_dataset():
    langfuse.create_dataset(
        name=DATASET_NAME,
        description="Golden routing queries for FinOps Copilot",
    )
    cases = [
        {"input": {"query": "List transactions for M-101"}, "expected_output": "sql"},
        {"input": {"query": "What is the current balance of M-101?"}, "expected_output": "sql"},
        {"input": {"query": "What is our refund policy for chargebacks?"}, "expected_output": "rag"},
        {"input": {"query": "Flag TXN-1 for review"}, "expected_output": "sql"},
        {"input": {"query": "Tell me a joke about cricket"}, "expected_output": "direct"},
        {"input": {"query": "Where is my money?"}, "expected_output": "direct"},
    ]
    for case in cases:
        langfuse.create_dataset_item(
            dataset_name=DATASET_NAME,
            input=case["input"],
            expected_output=case["expected_output"],
        )

def add_tricky_cases():
    tricky_cases = [
        {
            "input": {"query": "Can I flag a transaction after a chargeback is already settled?"},
            "expected_output": "rag",
        },
        {
            "input": {"query": "Show me my balance"},
            "expected_output": "direct",
        },
        {
            "input": {"query": "Why did M-101's settlement take 3 days? What does our SLA say?"},
            "expected_output": "rag",
        },
        {
            "input": {"query": "Mark TXN-42 as suspicious"},
            "expected_output": "sql",
        },
        {
            "input": {"query": "Hey, how's it going?"},
            "expected_output": "direct",
        },
        {
            "input": {"query": "What is 25% of 4000?"},
            "expected_output": "direct",
        },
    ]
    for case in tricky_cases:
        langfuse.create_dataset_item(
            dataset_name=DATASET_NAME,
            input=case["input"],
            expected_output=case["expected_output"],
        )

def router_task(*, item, **kwargs):
    decision = classify_route(client, item.input["query"])
    return decision.route


def route_accuracy(*, input, output, expected_output, **kwargs):
    match = (output or "").strip().lower() == (expected_output or "").strip().lower()
    return Evaluation(
        name="route_accuracy",
        value=1.0 if match else 0.0,
        comment=f"expected={expected_output}, got={output}",
    )


if __name__ == "__main__":
    # seed_dataset()      # keep commented out
    # add_tricky_cases()    # uncomment ONLY for this run, then comment back out

    dataset = langfuse.get_dataset(DATASET_NAME)
    result = langfuse.run_experiment(
        name="router-tricky-v2",
        description="12-item dataset with tricky policy vs action and ambiguous cases",
        data=dataset.items,
        task=router_task,
        evaluators=[route_accuracy],
    )
    print(result.format())
    langfuse.flush()