"""Validated, versioned trial settings. A running worker pins one revision."""

import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1, max_length=1200)]
Seconds = Annotated[float, Field(gt=0, le=180)]
Pace = Annotated[float, Field(ge=0.5, le=2)]


class Settings(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, str_strip_whitespace=True, allow_inf_nan=False, strict=True
    )


class Voice(Settings):
    speaker: Text
    pace: Pace
    calm: Pace
    brisk: Pace
    precise: Pace
    temperature: float = Field(ge=0.01, le=1)
    # The pinned LiveKit adapter omits pitch for Bulbul v3.
    pitch: Literal[0]


class Timing(Settings):
    quick: Seconds
    normal: Seconds
    details: Seconds
    hesitation: Seconds
    incomplete: Seconds
    interrupt: Seconds
    resume: Seconds
    check: Seconds
    again: Seconds
    goodbye: Seconds
    hold: Seconds
    processing: Seconds
    progress: Seconds

    @model_validator(mode="after")
    def ordered(self):
        if not (
            self.quick <= self.normal <= self.details <= self.hesitation <= self.incomplete <= 3
            and self.interrupt < self.resume <= 5
            and self.check < self.again < self.goodbye < self.hold
            and self.hold + self.goodbye < 300
            and self.processing < self.progress < self.again
        ):
            raise ValueError("Invalid timing sequence")
        return self


class Words(Settings):
    en: Text
    kn: Text
    hi: Text
    mr: Text

    def get(self, lang: str):
        return getattr(self, lang)


class Profile(Settings):
    version: Literal[1]
    fallback_language: Literal["en", "hi", "kn", "mr"]
    greeting: Text
    personality: Text
    rules: Text
    voice: Voice
    timing: Timing
    check: Words
    again: Words
    goodbye: Words
    processing: Words
    progress: Words
    pronunciations: dict[Text, Words] = Field(min_length=1)


def load_profile(path: Path) -> Profile:
    return Profile.model_validate_json(path.read_bytes())


DEFAULT = Path(__file__).with_name("ananya.json")
PROFILE = load_profile(Path(os.getenv("MYMANE_AGENT_PROFILE") or DEFAULT))

if __name__ == "__main__":
    print(f"Valid agent profile v{PROFILE.version}, {len(PROFILE.pronunciations)} pronunciations")
