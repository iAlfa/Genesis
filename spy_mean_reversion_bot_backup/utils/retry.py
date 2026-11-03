"""Exponential backoff retry decorator for network and API resilience."""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, Tuple, Type

logger = logging.getLogger("spy_bot.retry")


def retry_with_backoff(
    max_retries: int = 3,
    initial_delay: float = 1.0,
    backoff_factor: float = 2.0,
    exceptions: Tuple[Type[BaseException], ...] = (Exception,),
) -> Callable:
    """Decorator to retry functions with exponential backoff upon specified exceptions.

    Args:
        max_retries: Maximum retry attempts before bubbling the exception.
        initial_delay: Initial sleep duration in seconds.
        backoff_factor: Multiplier applied to delay after each retry.
        exceptions: Tuple of exception classes to catch and retry.

    Returns:
        Callable: Wrapped function with retry logic.
    """

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            delay = initial_delay
            last_exception: BaseException | None = None

            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_exception = exc
                    if attempt == max_retries:
                        logger.error(
                            "Function %s failed after %d attempts. Final error: %s",
                            func.__name__,
                            attempt,
                            exc,
                        )
                        raise

                    logger.warning(
                        "Function %s failed attempt %d/%d with error: %s. Retrying in %.2fs...",
                        func.__name__,
                        attempt,
                        max_retries,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
                    delay *= backoff_factor

            if last_exception:
                raise last_exception

        return wrapper

    return decorator
