"""
Exponential backoff with jitter, for reconnecting to the backend.

Exponential: wait min_s, then 2x, 4x, 8x... up to max_s, so a backend that is
down is not hammered with connection attempts.

Jitter: each delay is randomised between 50 % and 100 % of its value. Without
it, hundreds of bridges that lost the backend at the same moment would all
retry at exactly the same moments ("thundering herd") and could knock the
backend over again as soon as it comes back.
"""
import random
from typing import Callable

MAX_EXPONENT = 30  # 2**30 is far beyond any max_s; avoids huge numbers


class Backoff:
    def __init__(self, min_s: float, max_s: float,
                 rng: Callable[[], float] = random.random):
        self._min_s = min_s
        self._max_s = max_s
        self._rng = rng  # injectable for deterministic tests
        self._attempt = 0

    def next_delay(self) -> float:
        base = min(self._max_s, self._min_s * 2 ** min(self._attempt, MAX_EXPONENT))
        self._attempt += 1
        return base * (0.5 + 0.5 * self._rng())

    def reset(self) -> None:
        self._attempt = 0
