"""Validation for environment-driven runtime limits."""
from __future__ import annotations

import math


def validate_runtime_config(*, timeout: float, max_redirects: int,
                            max_retries: int, max_concurrent: int,
                            rate_limit: int, rate_window: int) -> None:
    """Fail fast on unsafe or nonsensical deployment configuration."""
    if not math.isfinite(timeout) or not 2 <= timeout <= 45:
        raise ValueError("RESOLVE_TIMEOUT must be a finite number from 2 to 45 seconds")
    if isinstance(max_redirects, bool) or not 1 <= max_redirects <= 20:
        raise ValueError("MAX_REDIRECTS must be an integer from 1 to 20")
    if isinstance(max_retries, bool) or not 0 <= max_retries <= 5:
        raise ValueError("MAX_RETRIES must be an integer from 0 to 5")
    if isinstance(max_concurrent, bool) or not 1 <= max_concurrent <= 32:
        raise ValueError("MAX_CONCURRENT_RESOLVES must be an integer from 1 to 32")
    if isinstance(rate_limit, bool) or not 1 <= rate_limit <= 100:
        raise ValueError("BYPASS_RATE_LIMIT must be an integer from 1 to 100")
    if isinstance(rate_window, bool) or not 5 <= rate_window <= 3600:
        raise ValueError("BYPASS_RATE_WINDOW must be an integer from 5 to 3600 seconds")
