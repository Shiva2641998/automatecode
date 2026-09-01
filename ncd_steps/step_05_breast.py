"""
Step 5 — Breast (female patients only)

Health Infrastructure + toggle shape/size checkbox.
"""

from typing import Any

STEP: dict[str, Any] = {
    "step": 5,
    "name": "Breast",
    "tab_text": "Breast",
    "tab_id": "breast-main",
    "female_only": True,
    "select_health_infrastructure": True,
    "fill_breast_screening": True,
    "save_continue": True,
    "fields": [],
}
