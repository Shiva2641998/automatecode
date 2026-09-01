"""
Step 1 — Personal History

Add field keys below as you receive them. Example:

    {"key": "mobile", "selector": "#mobileNumber", "type": "text", "csv_column": "mobile"},
"""

from typing import Any

STEP: dict[str, Any] = {
    "step": 1,
    "name": "Personal History",
    "tab_text": "Personal History",
    "tab_id": "patient-history-main",
    "select_health_infrastructure": True,
    "select_all_no": True,
    "fill_height_weight_by_gender": True,
    "save_continue": True,
    "fields": [
        # Add more Personal History field keys here when provided
    ],
}
