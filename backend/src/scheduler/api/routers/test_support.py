"""Database and clock controls mounted exclusively in APP_ENV=test (BE-26)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from scheduler.api.deps import get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.clock import set_fixed
from scheduler.constants import API_PREFIX
from scheduler.schemas.test_support import TestClockIn, TestClockOut, TestSeedOut
from scheduler.services import test_support
from scheduler.services.test_support import SCENARIOS

router = APIRouter(prefix=f"{API_PREFIX}/__test", tags=["test support"])


@router.post(
    "/seed/{scenario}",
    response_model=TestSeedOut,
    summary="Reset the test database and load a named scenario",
    description=(
        "Truncates every table but the owner row and loads one named fixture scenario. "
        "Mounted only when `APP_ENV=test`, for the Playwright seed helper."
    ),
    responses={404: {"model": ErrorEnvelope, "description": "Unknown test scenario."}},
)
def seed_scenario(
    scenario: str,
    session: Annotated[Session, Depends(get_session)],
) -> TestSeedOut:
    if scenario not in SCENARIOS:
        raise DomainError("UNKNOWN_TEST_SCENARIO", "Unknown test seed scenario.", 404)
    test_support.load(session, scenario)
    return TestSeedOut(scenario=scenario, seeded=True)


@router.post(
    "/clock",
    response_model=TestClockOut,
    summary="Freeze the test clock",
    description="Pins the process clock to an explicit timezone-aware instant for E2E runs.",
)
def freeze_clock(payload: TestClockIn) -> TestClockOut:
    set_fixed(payload.now)
    return TestClockOut(now=payload.now)
