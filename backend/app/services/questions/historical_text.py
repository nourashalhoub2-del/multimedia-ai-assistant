"""Bounded, verbatim historical OCR answers; no camera refresh or model call."""
import re
from collections import Counter
from datetime import datetime, timedelta
from uuid import uuid4

from app.schemas.evidence import EvidenceRef, Uncertainty
from app.schemas.questions import QuestionCreate, QuestionResponse
from app.services.grounding.evidence import SelectionPolicy
from app.services.grounding.intent import is_room_number_question, parse_time_window
from app.services.memory.query import ObservationQuery
from app.services.memory.visual_memory import VisualMemory
from app.services.questions import history_trace
from app.services.questions.historical_text_wording import concise_answer, room_reading


def text_target(question: str) -> str | None:
    quoted = re.search(r'["“«]([^"”»]+)["”»]', question)
    if quoted:
        return quoted.group(1).strip()
    match = re.search(
        r'(?:\b(?:word|phrase)\b|كلمة|عبارة)\s+["\']?(.+?)'
        r'(?=\s+(?:before|earlier|previously|ever|من قبل|قبل|سابق[ااً])\b|[?؟]|$)',
        question, re.IGNORECASE,
    )
    target = match.group(1).strip(' "\'.?!؟') if match else None
    if target and re.match(r'(?:did|do|was|were|have|you|i|we|قرأت|قرات|رأيت|رايت|التي|الذي|اللي|كنت)\b', target, re.IGNORECASE):
        return None
    return target


def history_query(question: str, now: datetime, limit: int = 100) -> ObservationQuery | None:
    window = min(parse_time_window(question) or timedelta(seconds=180), timedelta(seconds=180))
    # Retained captures can precede this question by less than 15 seconds.
    # The object-history/current-scene split must not hide an explicit reading.
    until = now
    since = now - window
    if since >= until:
        return None
    target = text_target(question)
    if target and len(target) > 100:
        return None
    return ObservationQuery(text=target, has_text=True,
                            since=since, until=until, limit=limit)


def answer_historical_text(body: QuestionCreate, memory: VisualMemory | None, now: datetime) -> QuestionResponse:
    ar = body.language == 'ar'
    target = text_target(body.question_text)
    room = is_room_number_question(body.question_text)
    failed = False
    try:
        query = history_query(body.question_text, now)
        frames = memory.query(body.session_id, query).observations if memory and query else []
        failed = memory is None
    except Exception:
        frames, failed = [], True
    refs, readings = [], []
    uncertain = False
    diagnostics = Counter()
    remaining = SelectionPolicy().max_ocr_chars
    for frame in frames:
        age = (now-frame.captured_at).total_seconds()
        if frame.session_id != body.session_id or not 0 < age < 180:
            diagnostics['scope_or_capture_time'] += 1
            continue
        lines = [line for line in frame.ocr_lines if line.text.strip()]
        if target:
            # Literal words/phrases, never fuzzy completion (EXIT != EXITED).
            pattern = r'(?<!\w)' + re.escape(target) + r'(?!\w)'
            lines = [line for line in lines if re.search(pattern, line.text, re.IGNORECASE)]
        if room:
            lines = [line for line in lines if re.search(r'\d', line.text)]
        if not lines:
            continue
        provenance = frame.provenance
        reliable = (provenance is not None and provenance.ocr.status == 'ok'
                    and not provenance.quality_issues)
        diagnostics['ocr_not_observed'] += int(provenance is None or provenance.ocr.status != 'ok')
        diagnostics['quality_flagged'] += int(bool(provenance and provenance.quality_issues))
        snippets = []
        frame_uncertain = False
        for line in lines:
            if len(line.text) > remaining:
                diagnostics['character_budget'] += 1
                continue  # Never truncate a word or room number.
            remaining -= len(line.text)
            ambiguous_room = room and room_reading(line.text) is None
            diagnostics['low_confidence'] += int(line.confidence < SelectionPolicy().min_ocr_confidence)
            diagnostics['ambiguous_room'] += int(bool(ambiguous_room))
            frame_uncertain |= (not reliable or line.confidence < SelectionPolicy().min_ocr_confidence
                                or bool(ambiguous_room) or '\ufffd' in line.text
                                or (room and bool(re.search(r'\d\s*[?؟]', line.text))))
            snippets.append(line.text)
            readings.append((line.text, age, not frame_uncertain))
        if not snippets:
            continue
        uncertain |= frame_uncertain
        refs.append(EvidenceRef(frame_id=frame.frame_id, captured_at=frame.captured_at, ocr_snippets=snippets))
        if len(refs) == 5:
            break
    if readings:
        if room and len({(room_reading(text) or text).casefold() for text, _, _ in readings}) > 1:
            uncertain = True
        answer = concise_answer(readings, target=target, room=room, ar=ar, uncertain=uncertain)
        level, reason = ('high', 'historical_text_uncertain') if uncertain else ('low', 'historical_text_found')
    else:
        answer = ((f'لا أستطيع تأكيد قراءة “{target}” من النص السابق المحتفظ به.' if ar else
                   f'I cannot confirm reading “{target}” from retained earlier text.') if target else
                  ('لا أستطيع تأكيد نص سابق من القراءات المحتفظ بها.' if ar else
                   'I cannot confirm earlier text from the retained readings.'))
        level, reason = 'high', 'historical_text_unavailable' if failed else 'historical_text_not_found'
    history_trace.emit('historical_text_selection', session_id=body.session_id,
        mode='literal' if target else 'general', candidate_count=len(frames),
        cited_count=len(refs), reason=reason, diagnostics=dict(diagnostics))
    return QuestionResponse(answer_id=uuid4(), session_id=body.session_id,
        question_text=body.question_text, answer_text=answer, language=body.language,
        uncertainty=Uncertainty(level=level, reason_code=reason,
            message='نص OCR محتفظ به حرفياً فقط؛ قد تكون القراءة ناقصة أو غير صحيحة.' if ar else
                    'Verbatim retained OCR only; recognition can be incomplete or incorrect.'),
        evidence_refs=refs, created_at=now)
