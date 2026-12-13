"""Request and response bodies for first-run onboarding (BE-25, wireframe 05)."""

from __future__ import annotations

from datetime import time
from typing import Literal

from pydantic import BaseModel, Field

#: The first-run steps, in the order the wireframe shows them.
OnboardingStep = Literal["google", "location", "office_hours", "calendars_habits"]


class OnboardingStateOut(BaseModel):
    """Which first-run steps are done; `done` is true only when all four are."""

    steps: dict[str, bool]
    done: bool


class OnboardingStepIn(BaseModel):
    """Mark one step done (or undone, if the owner goes back)."""

    step: OnboardingStep
    done: bool = Field(default=True, description="`false` clears a step the owner re-opened.")


class HabitSuggestionOut(BaseModel):
    """A recurring series the owner already keeps, proposed as a habit (read-only)."""

    name: str
    weekdays: list[int] = Field(description="ISO weekday numbers (1 = Monday).")
    ideal_min: int = Field(description="Median occurrence length inside the window, in minutes.")
    min_min: int = Field(description="`habit_defaults.min_min`, capped at `ideal_min`.")
    not_before: time
    not_after: time
    ideal_time: time


class HabitSuggestionsOut(BaseModel):
    """Suggestions from the planning window; nothing is stored until the owner accepts."""

    window_days: int
    suggestions: list[HabitSuggestionOut]
