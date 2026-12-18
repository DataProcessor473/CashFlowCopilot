"""Remove stray test-noise audit events (ids 9-21) from live cashflow.db.

These are leftovers from Milestone B test runs that wrote to the live DB
before the _write_audit_isolated fix. They reference allocation IDs that
never existed in the live DB.
"""
import sqlite3

conn = sqlite3.connect(r"D:\CashFlowCopilot\data\cashflow.db")
try:
    # Delete exactly ids 9..21 inclusive
    cur = conn.execute(
        "DELETE FROM audit_events WHERE id BETWEEN 9 AND 21"
    )
    conn.commit()
    print(f"Deleted {cur.rowcount} stray audit events (ids 9-21).")
finally:
    conn.close()
