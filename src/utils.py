import re
import time
import logging

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self, max_calls: int, period: float):
        self.max_calls = max_calls
        self.period = period
        self._calls: list[float] = []

    def wait(self):
        now = time.time()
        self._calls = [t for t in self._calls if now - t < self.period]
        if len(self._calls) >= self.max_calls:
            sleep_time = self.period - (now - self._calls[0])
            if sleep_time > 0:
                logger.debug(f"Rate limiter sleeping {sleep_time:.1f}s")
                time.sleep(sleep_time)
        self._calls.append(time.time())


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"\s+")


def strip_html(text: str) -> str:
    if not text:
        return ""
    text = _HTML_TAG_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    return text.strip()


STOPWORDS = frozenset(
    "a an the and or but in on at to for of is it this that with from by as are was were "
    "be been being have has had do does did will would shall should may might can could "
    "not no nor so if then than too very just about above after again all also am any "
    "because before between both during each few he her here hers herself him himself his "
    "how i its itself let me more most my myself now only our ours ourselves out over own "
    "same she some such them themselves there these they their theirs through under until "
    "up us we what when where which while who whom why you your yours yourself yourselves "
    "get got one two three work working job jobs year years experience required please apply "
    "will able company team role position".split()
)


def extract_keywords(text: str, top_n: int = 50) -> list[str]:
    if not text:
        return []
    text = strip_html(text).lower()
    words = re.findall(r"\b[a-z]{3,}\b", text)
    freq: dict[str, int] = {}
    for w in words:
        if w not in STOPWORDS:
            freq[w] = freq.get(w, 0) + 1
    sorted_words = sorted(freq.items(), key=lambda x: x[1], reverse=True)
    return [w for w, _ in sorted_words[:top_n]]
