"""Fixtures shared by the API tests.

Every API test starts with ``scheduler.clock`` frozen at the instant the test begins.
Nothing about the wall clock changes — the date and hour are the real ones — but they
stay put for the whole test, so a suite that crosses local midnight cannot judge
"today" against yesterday halfway through. A test that wants a different instant still
calls ``clock.set_fixed`` itself, which wins over this fixture.
"""

from __future__ import annotations

from collections.abc import Iterator
from zoneinfo import ZoneInfo

import pytest

from scheduler import clock
from scheduler.seed.defaults import DEFAULT_TIMEZONE


@pytest.fixture(autouse=True)
def settled_clock() -> Iterator[None]:
    """Hold ``scheduler.clock`` at the instant the test started until it tears down."""
    clock.set_fixed(clock.now().astimezone(ZoneInfo(DEFAULT_TIMEZONE)))
    try:
        yield
    finally:
        clock.reset()
