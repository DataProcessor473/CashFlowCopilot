"""Full audit_events timeline — shows ALL events in live DB with timestamps."""
from app.core.database import SessionLocal
from app.models.audit_event import AuditEvent


def main() -> None:
    db = SessionLocal()
    try:
        rows = db.query(AuditEvent).order_by(AuditEvent.id.asc()).all()
        print(f"Total audit events: {len(rows)}")
        print("=" * 80)
        for r in rows:
            print(f"id={r.id:3d}  {r.created_at}  {r.action:50s}  {r.entity_type}#{r.entity_id}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
