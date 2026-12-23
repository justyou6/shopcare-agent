#!/usr/bin/env python3
"""Create/seed the local mock OMS database (data/shopcare.db)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import DB_PATH  # noqa: E402
from app.db import ShopStore  # noqa: E402


def main() -> int:
    store = ShopStore(DB_PATH)
    store.initialize()
    print(f"DB: {DB_PATH}")
    print("stats:", store.stats())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
