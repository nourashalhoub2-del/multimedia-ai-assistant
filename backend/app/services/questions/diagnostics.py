"""Request-local, content-free timing fields. Never include questions or pixels."""
from contextvars import ContextVar
from contextlib import contextmanager
import hashlib
import secrets
import logging
import json
import time
from uuid import uuid4
from app.core.datetime_utils import utc_now

trace: ContextVar[dict | None] = ContextVar("question_trace", default=None)
_salt = secrets.token_bytes(32)
diagnostic_logger = logging.getLogger("viewsense.question_diagnostics")
diagnostic_logger.setLevel(logging.INFO)
diagnostic_logger.propagate = False
if not diagnostic_logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    diagnostic_logger.addHandler(handler)


@contextmanager
def request_trace(session_id, *, received_at=None, started_at=None):
    if trace.get() is not None:
        yield trace.get()
        return
    started = started_at if started_at is not None else time.perf_counter()
    values = {"request_id": str(uuid4()),
              "session_ref": hashlib.sha256(_salt + str(session_id).encode()).hexdigest()[:16],
              "received_at": (received_at or utc_now()).isoformat(),
              "selected_frame_id": None, "selected_capture_age_seconds": None,
              "latest_preview_age_seconds": None, "latest_detection_age_seconds": None,
              "latest_ocr_age_seconds": None, "overlay_frame_id": None,
              "transcription_ms": 0.0, "evidence_selection_ms": 0.0,
              "queue_wait_ms": None, "inference_gate_wait_ms": 0.0,
              "model_generation_ms": 0.0, "smolvlm_status": "not_called", "fallback_reason": None}
    values.update(generation_outcome="not_requested", generation_rejection=None, answer_source="template")
    values.update({"detection_ready": None, "ocr_ready": None, "selected_detection_status": None,
                   "selected_ocr_status": None, "selected_image_available": None, "smolvlm_detail": None})
    token = trace.set(values)
    try:
        yield values
    except BaseException as exc:
        values["request_error_type"] = type(exc).__name__
        raise
    finally:
        values["total_question_ms"] = (time.perf_counter() - started) * 1000
        diagnostic_logger.info("question_diagnostics %s", json.dumps(values, sort_keys=True))
        trace.reset(token)


def record(**values) -> None:
    current = trace.get()
    if current is not None:
        current.update(values)


def add_time(key: str, seconds: float) -> None:
    current = trace.get()
    if current is not None:
        current[key] = current.get(key, 0.0) + seconds * 1000
