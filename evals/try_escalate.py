"""Quick check: does escalate_to_human strip contact details for an unverified customer?"""
from seed import seed
from models import Session
from tools import run_tool
from db import pool

seed()                                  # fresh demo data
session = Session()                     # a new chat, so not verified

print(run_tool("escalate_to_human", {
    "category": "other",
    "priority": "normal",
    "summary": "Call me at 555 0142, (416) 555-0142, 555.0142 or maria@example.com. Fee $48.00 on 2026-11-25, txn #5013.",
    "still_needed": "Call her back at 555-0142.",
    "customer_sentiment": "calm",
    "requested_by_customer": True,
}, session))

with pool.connection() as conn:         # what actually got saved
    print(conn.execute("SELECT summary, still_needed FROM escalations").fetchall())