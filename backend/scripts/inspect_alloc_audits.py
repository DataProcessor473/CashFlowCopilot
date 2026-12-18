"""Inspect audit events from the live database."""
from app.core.database import SessionLocal
from app.models.audit_event import AuditEvent


def main() -> None:
    db = SessionLocal()
    try:
        print("=== Recent allocation audit events ===")
        rows = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.action.in_([
                    "allocation.confirmed",
                    "allocation.confirm_blocked_invalid_state",
                    "allocation.confirm_blocked_overpayment",
                    "allocation.confirm_blocked_payment_capacity",
                    "allocation.confirm_blocked_currency_mismatch",
                ])
            )
            .order_by(AuditEvent.id.desc())
            .all()
        )
        print(f"Found {len(rows)} allocation audit event(s):")
        for r in rows:
            print(f"  id={r.id} action={r.action} entity={r.entity_type}#{r.entity_id}")
            print(f"    details={r.details_json}")
            print(f"    created_at={r.created_at}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
