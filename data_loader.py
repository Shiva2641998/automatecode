"""Load form submission data from CSV or Excel files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xls"}


def load_data(filepath: str | Path) -> list[dict[str, Any]]:
    """
    Load rows from a CSV or Excel file as a list of dictionaries.

    Args:
        filepath: Path to the input data file.

    Returns:
        List of row dictionaries with string keys.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file format is unsupported or the file is empty.
    """
    path = Path(filepath)

    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format '{suffix}'. "
            f"Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    if suffix == ".csv":
        dataframe = pd.read_csv(path, dtype=str, keep_default_na=False)
    else:
        dataframe = pd.read_excel(path, dtype=str, engine="openpyxl")
        dataframe = dataframe.fillna("")

    if dataframe.empty:
        raise ValueError(f"Input file is empty: {path}")

    normalized: list[dict[str, Any]] = []
    for record in dataframe.to_dict(orient="records"):
        row = {
            str(key).strip(): str(value).strip() if value is not None else ""
            for key, value in record.items()
        }
        normalized.append(row)

    return normalized
