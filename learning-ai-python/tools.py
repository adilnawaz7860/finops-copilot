from datetime import datetime, timezone
from db import get_conn
from rag import search_compliance_policies


def get_merchant_balance(merchant_id: str) -> dict:
    """Returns the current balance, name, and account status for a merchant.

    Args:
        merchant_id: The merchant ID, e.g. M-101 or M-102.
    """
    mid = merchant_id.upper()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT merchant_id, name, balance::float, status FROM merchants WHERE merchant_id = %s",
            (mid,),
        ).fetchone()
    if not row:
        return {"error": f"Merchant {mid} not found"}
    return dict(row)


def list_merchant_transactions(merchant_id: str) -> dict:
    """Lists recent transactions for a specific merchant.

    Args:
        merchant_id: The merchant ID, e.g. M-101 or M-102.
    """
    mid = merchant_id.upper()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT transaction_id, merchant_id, amount::float, type, flagged, note,
                   flagged_at::text
            FROM transactions
            WHERE merchant_id = %s
            ORDER BY transaction_id
            """,
            (mid,),
        ).fetchall()
    if not rows:
        return {"error": f"No transactions found for {mid}"}
    return {"merchant_id": mid, "transactions": [dict(r) for r in rows]}


def flag_entry(transaction_id: str, reason: str) -> dict:
    """Flags a transaction entry for manual compliance review.

    Args:
        transaction_id: The transaction ID to flag, e.g. TXN-3.
        reason: Short explanation for why this transaction is being flagged.
    """
    tid = transaction_id.upper()
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        row = conn.execute(
            """
            UPDATE transactions
            SET flagged = TRUE, note = %s, flagged_at = %s
            WHERE transaction_id = %s
            RETURNING transaction_id, flagged, note, flagged_at::text
            """,
            (reason, now, tid),
        ).fetchone()
    if not row:
        return {"error": f"Transaction {tid} not found"}
    return {"status": "flagged", **dict(row)}


COPILOT_TOOLS = [
    get_merchant_balance,
    list_merchant_transactions,
    flag_entry,
  
  
]       