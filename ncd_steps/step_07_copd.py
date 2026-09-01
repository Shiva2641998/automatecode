"""
Step 7 — COPD

Health Infrastructure + cough = No + dyspnoea severity dropdown.
"""

from typing import Any

STEP: dict[str, Any] = {
    "step": 7,
    "name": "COPD",
    "tab_text": "COPD",
    "tab_id": "copd-main",
    "select_health_infrastructure": True,
    "fill_copd_screening": True,
    "save_continue": True,
    "is_final_step": True,
    "fields": [],
}
