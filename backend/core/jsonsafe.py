"""Engine output -> values that JSON and JSONB accept."""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping
from pathlib import PurePath
from typing import Any
from uuid import UUID


def json_safe(value: Any) -> Any:
    """Convert numpy scalars and arrays, dates and NaN (which JSON does not have) recursively."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, (UUID, PurePath)):
        return str(value)
    if hasattr(value, "tolist"):  # numpy scalar or array, without importing numpy here
        return json_safe(value.tolist())
    raise TypeError(f"{type(value).__name__} is not JSON-serialisable")
