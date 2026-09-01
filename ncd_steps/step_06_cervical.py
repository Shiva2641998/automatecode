"""
Step 6 — Cervical (female patients only)

Health Infrastructure + all Yes/No questions set to No.
"""

from typing import Any

STEP: dict[str, Any] = {
    "step": 6,
    "name": "Cervical",
    "tab_text": "Cervical",
    "tab_id": "cervical-main",
    "female_only": True,
    "select_health_infrastructure": True,
    "select_all_no": True,
    "save_continue": True,
    "fields": [],
}
