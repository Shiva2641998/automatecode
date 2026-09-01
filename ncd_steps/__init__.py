"""
NCD Member Detail form steps (run in order).

Edit each step file to add field keys as they are provided:
  step_01_personal_history.py
  step_02_hypertension.py
  step_03_diabetes.py
  step_04_oral.py
  step_05_breast.py      (female only)
  step_06_cervical.py    (female only)
  step_07_copd.py
"""

from ncd_steps.step_01_personal_history import STEP as STEP_01_PERSONAL_HISTORY
from ncd_steps.step_02_hypertension import STEP as STEP_02_HYPERTENSION
from ncd_steps.step_03_diabetes import STEP as STEP_03_DIABETES
from ncd_steps.step_04_oral import STEP as STEP_04_ORAL
from ncd_steps.step_05_breast import STEP as STEP_05_BREAST
from ncd_steps.step_06_cervical import STEP as STEP_06_CERVICAL
from ncd_steps.step_07_copd import STEP as STEP_07_COPD

NCD_MEMBER_DETAIL_STEPS = [
    STEP_01_PERSONAL_HISTORY,
    STEP_02_HYPERTENSION,
    STEP_03_DIABETES,
    STEP_04_ORAL,
    STEP_05_BREAST,
    STEP_06_CERVICAL,
    STEP_07_COPD,
]

__all__ = ["NCD_MEMBER_DETAIL_STEPS"]
