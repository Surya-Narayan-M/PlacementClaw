import functools
import time
from shared.logger import get_logger


def with_retry(max_attempts: int = 3, wait_seconds: int = 5, exceptions=(Exception,)):
    """
    Decorator to retry a function on exceptions.
    Returns a wrapped function; raises the last exception on failure.
    """

    def decorator(func):
        """Wrap a function with retry behavior. Returns wrapper; never raises here."""

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            """
            Execute the function with retries.
            Returns the function result; raises the last exception on failure.
            """
            log = get_logger("retry")
            attempt = 0
            while True:
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    attempt += 1
                    log.warn(
                        "RETRY",
                        f"Attempt {attempt} failed: {type(exc).__name__}",
                        error=str(exc),
                        attempt=attempt,
                    )
                    if attempt >= max_attempts:
                        raise
                    sleep_for = wait_seconds * (2 ** (attempt - 1))
                    time.sleep(sleep_for)

        return wrapper

    return decorator
