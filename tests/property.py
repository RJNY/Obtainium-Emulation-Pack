"""Seeded random-input checks, a stdlib stand-in for Hypothesis.

Set PROPERTY_SEED to explore other inputs; a failure names the seed and the input that broke.
"""

import os
import random
import string
import unittest
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

DEFAULT_SEED = 20261227
RUNS = 300
NAME_CHARS = string.ascii_letters + string.digits + " -_.()&'+éÉōüñ²"


def seed() -> int:
    return int(os.environ.get("PROPERTY_SEED", DEFAULT_SEED))


def for_all(
    case: unittest.TestCase,
    generate: Callable[[random.Random], T],
    check: Callable[[T], None],
    runs: int = RUNS,
) -> None:
    rng = random.Random(seed())
    for _ in range(runs):
        value = generate(rng)
        try:
            check(value)
        except Exception as error:
            raise AssertionError(f"PROPERTY_SEED={seed()} failed on {value!r}: {error!r}") from error


def text(rng: random.Random, alphabet: str = NAME_CHARS, min_size: int = 0, max_size: int = 12) -> str:
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(min_size, max_size)))


def sample(rng: random.Random, items: list[T], max_size: int | None = None) -> list[T]:
    return rng.sample(items, rng.randint(0, len(items) if max_size is None else min(max_size, len(items))))
