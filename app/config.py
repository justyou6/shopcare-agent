"""ShopCare configuration loaded from F:\\客服-agent\\.env."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-flash")

DB_PATH = Path(os.getenv("SHOPCARE_DB_PATH", str(ROOT / "data" / "shopcare.db")))
EVAL_RESULTS = ROOT / "data" / "eval_results.json"

# Demo data is anchored to this date so eligibility results stay reproducible.
TODAY = date.fromisoformat(os.getenv("SHOPCARE_TODAY", "2026-12-23"))

MAX_TURNS = 8
REQUEST_TIMEOUT_SECONDS = 120
