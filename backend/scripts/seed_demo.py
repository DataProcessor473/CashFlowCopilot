"""Synthetic demo data loader.

Phase 2: skeleton only.
Phase 4: fills in the demo workspace described in design.md §12.
"""
from __future__ import annotations

from app.core.database import SessionLocal, init_db


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        print("seed_demo: nothing to seed yet (Phase 4 will add sample data).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
