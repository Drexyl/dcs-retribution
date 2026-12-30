"""Slows down password guessing."""

from __future__ import annotations

import ipaddress
import time
from collections import deque
from collections.abc import Callable
from threading import Lock

WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_ADDRESS = 10
#: Across all addresses, so spreading guesses over many machines doesn't help much.
#: High enough that a stranger can't casually lock a player out.
MAX_FAILURES_PER_ACCOUNT = 100
MAX_TRACKED_KEYS = 10_000


def address_key(address: str) -> str:
    """Groups an IPv6 home network (/64) together, since it has endless addresses."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class LoginLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._failures: dict[str, deque[float]] = {}
        #: Addresses each account has signed in from, which nobody else can lock out.
        self._known: set[tuple[str, str]] = set()

    def _recent(self, key: str) -> deque[float]:
        times = self._failures.get(key, deque())
        cutoff = self._clock() - WINDOW_SECONDS
        while times and times[0] <= cutoff:
            times.popleft()
        if not times:
            self._failures.pop(key, None)
        return times

    def begin_attempt(self, address: str, account: str) -> tuple[str, str] | int:
        """Counts an attempt before the password is checked.

        Counting first means parallel guesses can't all slip under the limit. Returns
        a ticket for succeeded(), or the number of seconds to wait.
        """
        limits = {
            f"ip:{address_key(address)}": MAX_FAILURES_PER_ADDRESS,
            f"account:{account}": MAX_FAILURES_PER_ACCOUNT,
        }
        ip_key, account_key = limits
        now = self._clock()
        with self._lock:
            known = (ip_key, account_key) in self._known
            for key, limit in limits.items():
                times = self._recent(key)
                if key.startswith("account:") and known:
                    continue
                if len(times) >= limit:
                    return max(1, int(times[0] + WINDOW_SECONDS - now) + 1)
            if len(self._failures) > MAX_TRACKED_KEYS:
                for key in list(self._failures):
                    self._recent(key)
            for key in limits:
                self._failures.setdefault(key, deque()).append(now)
        return ip_key, account_key

    def succeeded(self, ticket: tuple[str, str]) -> None:
        """Takes this attempt back. Earlier failures still count.

        Otherwise someone could keep guessing at one account by signing in to their own
        now and then.
        """
        with self._lock:
            self._known.add(ticket)
            for key in ticket:
                times = self._failures.get(key)
                if times:
                    times.pop()
