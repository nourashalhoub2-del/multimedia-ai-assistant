"""Shared Task 68 demo steps (no process env side effects).

Import this from tests and from ``viewsense_mock_e2e_demo.py`` so pytest never
``exec_module`` a file that calls ``os.environ.setdefault``.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Protocol
from uuid import UUID


class DemoHttp(Protocol):
    def get(self, path: str, **kwargs: Any) -> Any: ...
    def post(self, path: str, **kwargs: Any) -> Any: ...
    def delete(self, path: str, **kwargs: Any) -> Any: ...


def _step(title: str) -> None:
    print(f"\n--- {title} ---")


def _ok(label: str, detail: str = "") -> None:
    suffix = f" ({detail})" if detail else ""
    print(f"  [OK] {label}{suffix}")


def _fail(message: str) -> int:
    print(f"  [FAIL] {message}", file=sys.stderr)
    return 1


def run_steps(client: DemoHttp, *, memory_store: Any | None, http_mode: bool) -> int:
    _step("1. Capabilities (fail-closed certification)")
    caps = client.get("/capabilities").json()
    if "answer_language_certification" not in caps:
        return _fail("capabilities missing certification map")
    if caps.get("answer_languages") != ["en"]:
        return _fail(f"unexpected answer_languages: {caps.get('answer_languages')}")
    _ok("capabilities", f"provider={caps.get('answer_provider')}")

    _step("2. Session + consent (owner credential)")
    created = client.post(
        "/sessions",
        json={"consent": {"policy_version": "v1", "camera": True, "microphone": False}},
    )
    if created.status_code not in (200, 201):
        return _fail(f"POST /sessions -> {created.status_code}")
    body = created.json()
    sid = body["session"]["session_id"]
    token = body["credential"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    _ok("session", f"id={sid[:8]}...")

    _step("3. English question without evidence (honest uncertainty)")
    q1 = client.post(
        "/questions",
        json={"session_id": sid, "question_text": "What is in front of me?", "language": "en"},
        headers=headers,
    )
    if q1.status_code != 200:
        return _fail(f"EN question -> {q1.status_code}")
    ans1 = q1.json()
    if ans1.get("uncertainty", {}).get("level") != "high":
        return _fail("expected high uncertainty with no frames")
    if ans1.get("evidence_refs"):
        return _fail("expected empty evidence_refs")
    _ok("uncertainty", ans1["uncertainty"].get("reason_code") or "high")

    _step("4. Arabic answer blocked until certified (Task 54)")
    ar = client.post(
        "/questions",
        json={"session_id": sid, "question_text": "?", "language": "ar"},
        headers=headers,
    )
    if ar.status_code != 422 or ar.json().get("error") != "unsupported_language":
        return _fail("Arabic answer should be 422 unsupported_language")
    _ok("Arabic answer gate", "422 unsupported_language")

    if http_mode or memory_store is None:
        _step("5–6. Evidence injection (skipped in HTTP mode)")
        _ok("evidence", "skipped — use inprocess mode for synthetic refs")
    else:
        from tests.fixtures.evidence import sample_pipeline_evidence

        _step("5. Inject synthetic frame evidence (MOCK pipeline fixture)")
        memory_store.add_frame(sample_pipeline_evidence(session_id=UUID(sid), ocr_text="EXIT"))
        _ok("frame stored", "ocr=EXIT (synthetic)")
        _step("6. Grounded-style question with evidence refs (still mock VLM)")
        q2 = client.post(
            "/questions",
            json={"session_id": sid, "question_text": "What does the sign say?", "language": "en"},
            headers=headers,
        )
        if q2.status_code != 200:
            return _fail(f"question with evidence -> {q2.status_code}")
        refs = q2.json().get("evidence_refs") or []
        if not refs:
            return _fail("expected non-empty evidence_refs after store injection")
        frames = client.get("/frames", params={"session_id": sid}, headers=headers).json()
        stored_ids = {f["frame_id"] for f in frames.get("frames", [])}
        for ref in refs:
            if ref["frame_id"] not in stored_ids:
                return _fail("evidence_ref does not resolve to GET /frames")
        _ok("evidence_refs", f"count={len(refs)}")

    _step("7. Session deletion + evidence purge (Task 66 mock path)")
    ended = client.delete(f"/sessions/{sid}", headers=headers)
    if ended.status_code != 200:
        return _fail(f"DELETE session -> {ended.status_code}")
    purge = ended.json().get("session", {}).get("evidence_purge") or ended.json().get("evidence_purge")
    after = client.get("/frames", params={"session_id": sid}, headers=headers)
    if after.status_code not in (200, 401, 403, 404):
        return _fail(f"GET frames after delete -> {after.status_code}")
    if after.status_code == 200 and after.json().get("frames"):
        return _fail("frames remain after session delete")
    _ok("purge", json.dumps(purge) if purge else "no frames listed")

    _step("8. Cross-session isolation smoke")
    other = client.post(
        "/sessions",
        json={"consent": {"policy_version": "v1", "camera": True}},
    ).json()
    tok_b = other["credential"]["access_token"]
    leak = client.get("/frames", params={"session_id": sid}, headers={"Authorization": f"Bearer {tok_b}"})
    if leak.status_code == 200 and leak.json().get("frames"):
        return _fail("cross-session frame read")
    _ok("isolation", "other session cannot read deleted session frames")
    return 0
