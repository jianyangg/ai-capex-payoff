"""What every request to the SEC's EDGAR site needs: who we are and how fast.

Both SEC scripts (the filing index and the filing download) use this module,
so the SEC's two rules for automated clients are written down once:

1. Every request carries a User-Agent header that names the downloader and
   gives a contact email. Without it EDGAR answers 403 (forbidden).
2. A client sends at most 10 requests per second. A faster client is blocked
   for about ten minutes.
"""

import os
import threading
import time
from collections.abc import Callable

from src.common.config import Config

# Every path in an EDGAR index file is relative to this folder.
ARCHIVES_URL = "https://www.sec.gov/Archives/"

# Give up on a request if the server sends nothing for this long, so one
# stuck connection cannot hang a thread for ever.
REQUEST_TIMEOUT_SECONDS = 60


# The contact email is personal, so it is not in the settings files. Each
# person who downloads from the SEC sets their own in this variable.
CONTACT_EMAIL_VARIABLE = "SEC_CONTACT_EMAIL"


def request_headers(cfg: Config) -> dict[str, str]:
    """Return the HTTP headers the SEC requires on every request.

    The User-Agent is the project name from the settings plus the contact
    email from SEC_CONTACT_EMAIL. With no email the SEC refuses every request,
    so a missing or malformed one stops the run here with a clear message
    instead of failing later with a 403.
    """
    email = os.environ.get(CONTACT_EMAIL_VARIABLE, "").strip()
    if "@" not in email:
        raise SystemExit(
            f"Set {CONTACT_EMAIL_VARIABLE} to your own email before downloading from the SEC, "
            f"e.g. export {CONTACT_EMAIL_VARIABLE}=you@example.edu. The SEC requires a contact "
            "email in every request's User-Agent."
        )
    return {"User-Agent": f"{cfg.sec.user_agent} {email}"}


class RateLimiter:
    """Let callers start at most `max_per_second` requests a second, in total.

    How it works: time is cut into slots that are 1 / max_per_second apart
    (0.1 s for 10 requests a second). Each call to wait() books the next free
    slot and sleeps until that slot starts. Because two slots are never
    closer than one interval, no one-second stretch holds more than
    `max_per_second` of them.

    Why a lock: several download threads share one limiter. Booking a slot is
    "read the next free slot, then move it forward". Without the lock two
    threads could read the same slot before either moved it, and both would
    send at the same moment. The lock makes those two steps happen as one.

    Why the sleep is outside the lock: a sleeping thread that still held the
    lock would stop the other threads from booking their own, later slots.

    `clock` and `sleep` can be replaced, so a test can use a fake clock
    instead of really waiting.
    """

    def __init__(
        self,
        max_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 1 / max_per_second
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_free_slot = clock()

    def wait(self) -> None:
        """Block until this caller may send one request."""
        with self._lock:
            now = self._clock()
            # After a quiet spell the next free slot lies in the past. max()
            # moves it up to now, so unused slots are not saved up and then
            # spent in one burst.
            slot = max(now, self._next_free_slot)
            self._next_free_slot = slot + self._interval
        self._sleep(slot - now)
