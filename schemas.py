import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

ProgramCode = Literal[
    "btech-cse",
    "btech-aids",
    "btech-ece",
    "btech-eee",
    "btech-me",
    "mtech",
    "mba",
]

TopicCode = Literal[
    "admissions",
    "academics",
    "placements",
    "campus-tour",
    "other",
]

SubmissionStatus = Literal["new", "contacted", "resolved"]


def _clean_text(value: str) -> str:
    return value.strip() if isinstance(value, str) else ""


class AdmissionCreate(BaseModel):
    full_name: str = Field(..., max_length=120)
    email: str = Field(..., max_length=160)
    phone: str = Field(..., max_length=40)
    program: ProgramCode
    qualifications: str = Field(default="", max_length=250)
    message: str = Field(default="", max_length=2000)

    @field_validator("full_name", mode="before")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if len(cleaned) < 2:
            raise ValueError("Please enter your full name (at least 2 characters).")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        cleaned = _clean_text(value)
        digits = re.sub(r"\D", "", cleaned)
        if not (7 <= len(digits) <= 15):
            raise ValueError("Please enter a valid phone number (7–15 digits).")
        return cleaned

    @field_validator("qualifications", "message", mode="before")
    @classmethod
    def normalize_optional(cls, value: str | None) -> str:
        return _clean_text(value or "")


class ContactCreate(BaseModel):
    name: str = Field(..., max_length=120)
    email: str = Field(..., max_length=160)
    topic: TopicCode = "other"
    message: str = Field(..., max_length=2000)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if len(cleaned) < 2:
            raise ValueError("Please enter your name (at least 2 characters).")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("message", mode="before")
    @classmethod
    def validate_message(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if len(cleaned) < 5:
            raise ValueError("Please enter a message (at least 5 characters).")
        return cleaned


class StatusUpdate(BaseModel):
    status: SubmissionStatus


class AdmissionRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    phone: str
    program: str
    qualifications: str
    message: str
    status: str
    created_at: str


class ContactRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    topic: str
    message: str
    status: str
    created_at: str
