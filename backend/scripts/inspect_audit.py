"""Ad-hoc audit inspector for local development."""
from __future__ import annotations

from app.core.database import SessionLocal
from app.models.audit_event import AuditEvent


def main() -> None:
    db = SessionLocal()
    try:
        rows = (
            db.query(AuditEvent)
            .filter(AuditEvent.action == "payments.csv_imported")
            .order_by(AuditEvent.id.desc())
            .all()
        )
        print(f"Found {len(rows)} payments.csv_imported event(s):")
        for r in rows:
            print(f"  id={r.id}  details={r.details_json}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
