"""Validation for environment-driven runtime limits."""
from __future__ import annotations

import math
import os


def parse_env_int(name: str, default: int) -> int:
    """Parse an integer environment setting with a concise startup error."""
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise SystemExit(f"Invalid {name}: expected an integer, got {raw!r}") from exc


def parse_env_float(name: str, default: float) -> float:
    """Parse a numeric environment setting with a concise startup error."""
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise SystemExit(f"Invalid {name}: expected a number, got {raw!r}") from exc



def validate_runtime_config(*, timeout: float, max_redirects: int,
                            max_retries: int, max_concurrent: int,
                            rate_limit: int, rate_window: int) -> None:
    """Fail fast on unsafe or nonsensical deployment configuration."""
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or not 2 <= timeout <= 45):
        raise ValueError("RESOLVE_TIMEOUT must be a finite number from 2 to 45 seconds")
    if type(max_redirects) is not int or not 1 <= max_redirects <= 20:
        raise ValueError("MAX_REDIRECTS must be an integer from 1 to 20")
    if type(max_retries) is not int or not 0 <= max_retries <= 5:
        raise ValueError("MAX_RETRIES must be an integer from 0 to 5")
    if type(max_concurrent) is not int or not 1 <= max_concurrent <= 32:
        raise ValueError("MAX_CONCURRENT_RESOLVES must be an integer from 1 to 32")
    if type(rate_limit) is not int or not 1 <= rate_limit <= 100:
        raise ValueError("BYPASS_RATE_LIMIT must be an integer from 1 to 100")
    if type(rate_window) is not int or not 5 <= rate_window <= 3600:
        raise ValueError("BYPASS_RATE_WINDOW must be an integer from 5 to 3600 seconds")
