import re
import time
import logging

logger = logging.getLogger(__name__)


class RateLimiter:
    """Simple rate limiter to avoid exceeding API quotas."""

    def __init__(self, calls_per_minute: int = 10):
        self.min_interval = 60.0 / calls_per_minute
        self.last_call = 0.0

    def wait(self):
        """Block until enough time has passed since last call."""
        elapsed = time.time() - self.last_call
        if elapsed < self.min_interval:
            sleep_time = self.min_interval - elapsed
            logger.debug("Rate limiter sleeping for %.2fs", sleep_time)
            time.sleep(sleep_time)
        self.last_call = time.time()


def strip_html(text: str | None) -> str | None:
    """Remove HTML tags from text."""
    if text is None:
        return None
    return re.sub(r"<[^>]+>", "", text).strip()
