"""Validation error format tests."""

from fastapi import FastAPI
from pydantic import BaseModel, Field
from fastapi.testclient import TestClient

from app.core.handlers import register_exception_handlers


class _SampleBody(BaseModel):
    required_field: str = Field(min_length=1)


def test_validation_error_uses_error_response_shape() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/_test/validate")
    def _validate(body: _SampleBody) -> dict[str, str]:
        return {"ok": "true"}

    client = TestClient(app)
    response = client.post("/_test/validate", json={})
    assert response.status_code == 422
    data = response.json()
    assert data["error"] == "validation_error"
    assert data["message"] == "Request validation failed"
    assert data["details"] is not None
    assert len(data["details"]) >= 1
