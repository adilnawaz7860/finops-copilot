import os
from dotenv import load_dotenv
import psycopg
from psycopg.rows import dict_row

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgrespassword@localhost:5433/copilot",
)


def get_conn():
    return psycopg.connect(DB_URL, row_factory=dict_row, autocommit=True)


def init_and_seed_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS merchants (
                merchant_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                balance NUMERIC(12, 2) NOT NULL,
                status TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id),
                amount NUMERIC(12, 2) NOT NULL,
                type TEXT NOT NULL,
                flagged BOOLEAN NOT NULL DEFAULT FALSE,
                note TEXT NOT NULL DEFAULT '',
                flagged_at TIMESTAMPTZ
            )
        """)

        merchants = [
            ("M-101", "Sharma Traders", 45200.0, "active"),
            ("M-102", "Verma Electronics", 82000.0, "active"),
            ("M-103", "Gupta Wholesale", 12500.0, "on_hold"),
        ]
        for m in merchants:
            conn.execute(
                """
                INSERT INTO merchants (merchant_id, name, balance, status)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (merchant_id) DO NOTHING
                """,
                m,
            )

        txns = [
            ("TXN-1", "M-101", 15000.0, "payout"),
            ("TXN-2", "M-102", 22000.0, "settlement"),
            ("TXN-3", "M-102", 65000.0, "payout"),
        ]
        for t in txns:
            conn.execute(
                """
                INSERT INTO transactions (transaction_id, merchant_id, amount, type)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (transaction_id) DO NOTHING
                """,
                t,
            )

    print("Database tables ready and seeded.")


if __name__ == "__main__":
    init_and_seed_db()