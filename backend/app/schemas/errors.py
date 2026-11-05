"""Shared API error response shapes."""

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    loc: list[str | int] | None = None
    msg: str
    type: str | None = None


class ErrorResponse(BaseModel):
    error: str = Field(description="Short error code or category")
    message: str = Field(description="Human-readable message")
    details: list[ErrorDetail] | None = None
