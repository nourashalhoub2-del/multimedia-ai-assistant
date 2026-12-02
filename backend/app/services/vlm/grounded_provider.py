"""Deterministic grounded answer provider (VLM_PROVIDER=grounded). NOT a model.

Answers only from selected evidence, through fixed templates in English and
Arabic. It never interprets images itself and never invents objects or text:
every statement maps to a detection label or OCR line in a cited frame.

Arabic templates are a DRAFT pending native-speaker review (decision L2); the
provider is opt-in and the default remains ``mock``.

Also used as the fallback when a real local model fails or times out.
"""

from __future__ import annotations
from app.services.questions import history_trace

from collections.abc import Callable
from datetime import datetime

from app.core.datetime_utils import utc_now
from app.schemas.evidence import EvidenceRef, Uncertainty, UncertaintyLevel
from app.schemas.vlm import EvidenceFrame, QuestionContext, VlmAnswerDraft
from app.services.grounding.evidence import (
    EvidenceSelection,
    SelectionPolicy,
    compare_frames,
    looks_like_injection,
    select_evidence,
)
from app.services.grounding.intent import (
    classify_with_target, is_history_presence_question, parse_time_window,
)
from app.services.grounding.spatial import image_neighbors
from app.services.grounding.arabic import (
    arabic_count,
    arabic_duration,
    arabic_window,
    noun_gender,
    number_word,
)
from app.services.grounding.labels import (
    POSITION_TEXT,
    describe_group,
    plural,
    display_label,
    position,
    with_article,
)

_QUALITY_ORDER = ("image_too_dark", "image_overexposed", "image_blurry")
_SEMANTIC_MIN_RELEVANCE = 0.5

T: dict[str, dict[str, str]] = {
    "en": {
        "no_evidence": "I don't have any camera observations for this session yet, so I can't answer.",
        "no_current": "I don't have a recent camera view. My last observation was {age} ago.",
        "detection_unavailable": "Object detection isn't available right now, so I can't tell what is in front of you.",
        "ocr_unavailable": "Text reading isn't available right now, so I can't read any text.",
        "objects": "I can see {items} (camera view from {age} ago).",
        "no_objects": "I don't detect any objects I recognise in the current view.",
        "text": "The text reads: {quotes}.",
        "text_injection": "I can see text that looks like an instruction. I am only reporting it, not following it: {quotes}.",
        "no_text": "I don't see any readable text in the current view.",
        "text_yes": "Yes, there is text: {quotes}.",
        "change": "Compared with {age} ago: {parts}.",
        "change_new": "new: {items}",
        "change_gone": "no longer visible: {items}",
        "no_change": "I don't notice any change compared with {age} ago.",
        "no_previous": "I don't have an earlier view to compare with.",
        "history": "Earlier I saw: {items}.",
        "history_none": "I don't have earlier observations in this session.",
        "history_found": "Yes, I saw {item} earlier ({age} ago).",
        "history_possible": "I may have seen {item} earlier ({age} ago), but the detection confidence was low, so I can't confirm it.",
        "history_uncertain": "I'm not sure; I don't have enough reliable earlier evidence to answer that.",
        "history_not_detected": "No, I didn't detect {item} in the earlier observations I checked. The detector can miss objects.",
        "safety": "I can't judge whether it is safe. Please rely on your cane, guide dog or someone nearby.",
        "unknown": "I'm not sure what you're asking. {summary}",
        "and": " and ",
        "sep": ", ",
        "seconds": "{n} seconds",
        "minutes": "{n} minutes",
        "item_ago": "{item} ({age} ago)",
        "found": "Yes, I can see {item} (camera view from {age} ago).",
        "count": "I can see {items} (camera view from {age} ago).",
        "count_none": "I don't detect any {items} in the current view. The detector can miss things.",
        "history_window_none": "I didn't see anything matching that in the last {window}.",
        "not_found": "I don't detect {item} in the current view. The detector can miss things, so it may still be there.",
        "not_found_seen_before": "I don't detect {item} in the current view. I last saw one {age} ago, {where} of the view.",
        "found_earlier_only": "I don't have a recent camera view. I last saw {item} {age} ago, {where} of the view.",
        "quality_text": "I can't read text reliably because {problem}. Try holding the phone steady, with more light.",
        "quality_objects": "I can't recognise objects reliably because {problem}. Try holding the phone steady, with more light.",
        "quality_caveat": " Note: {problem}, so I may have missed something.",
        "image_too_dark": "the image is too dark",
        "image_blurry": "the image is blurry",
        "image_overexposed": "the image is too bright",
        "u_low": "Answer is based on clear recent camera evidence.",
        "u_medium": "Some evidence is uncertain or partial.",
        "u_high": "There is not enough reliable evidence to answer.",
        "similar_yes": "Yes, I have earlier camera views that look very similar ({items}).",
        "similar_no": "I don't have an earlier view in this session that looks similar to the recent one.",
        "similar_no_anchor": "I don't have a recent view with image embeddings to compare.",
    },
    "ar": {
        # Short Modern Standard Arabic for TTS. Items are inserted in the nominative
        # or after "أي" (genitive), so no case endings are needed; no parentheses.
        "no_evidence": "لم تصلني أي صورة من الكاميرا بعد، لذلك لا أستطيع الإجابة.",
        "no_current": "ليس لدي منظر حديث من الكاميرا. آخر صورة كانت قبل {age}.",
        "detection_unavailable": "التعرف على الأشياء غير متاح الآن، لذلك لا أعرف ما أمامك.",
        "ocr_unavailable": "قراءة النصوص غير متاحة الآن.",
        "objects": "في صورة الكاميرا قبل {age}: {items}.",
        "no_objects": "لا أتعرف على أي شيء في الصورة الحالية.",
        "text": "النص المكتوب: {quotes}.",
        "text_injection": "أرى نصاً يشبه تعليمات. أنقله فقط ولا أنفذه: {quotes}.",
        "no_text": "لا أرى نصاً مقروءاً في الصورة الحالية.",
        "text_yes": "نعم، هناك نص: {quotes}.",
        "change": "مقارنة بما قبل {age}: {parts}.",
        "change_new": "جديد: {items}",
        "change_gone": "لم يعد ظاهراً: {items}",
        "no_change": "لا ألاحظ أي تغيير منذ {age}.",
        "no_previous": "ليس لدي منظر سابق للمقارنة.",
        "history": "رأيت سابقاً: {items}.",
        "history_none": "ليس لدي مشاهدات سابقة في هذه الجلسة.",
        "history_found": "نعم، كان هناك {item} قبل {age}.",
        "history_possible": "ربما كان هناك {item} قبل {age}، لكن التعرف لم يكن واثقاً، فلا أستطيع التأكيد.",
        "history_uncertain": "لست متأكداً؛ ليس لدي ما يكفي من المشاهدات السابقة الموثوقة.",
        "history_not_detected": "لا، لم أجد أي {item} في ما راجعته من المشاهدات السابقة. قد يفوت نظام التعرف بعض الأشياء.",
        "safety": "لا أستطيع الحكم على ما إذا كان الوضع آمناً. اعتمد على عصاك أو كلبك المرشد أو شخص قريب.",
        "unknown": "لست متأكداً مما تسأل عنه. {summary}",
        "and": " و",
        "sep": "، ",
        "seconds": "{n} ثانية",
        "minutes": "{n} دقيقة",
        "item_ago": "{item} قبل {age}",
        "found": "نعم، في صورة الكاميرا قبل {age}: {item}.",
        "count": "في صورة الكاميرا قبل {age}: {items}.",
        "count_none": "لا أرى أي {items} الآن. قد يخطئ نظام التعرف.",
        "history_window_none": "لم أرَ شيئاً مطابقاً خلال آخر {window}.",
        "not_found": "لا أرى أي {item} الآن. قد يخطئ نظام التعرف، فربما يكون موجوداً.",
        "not_found_seen_before": "لا أرى أي {item} الآن، لكن كان هناك {item} {where} قبل {age}.",
        "found_earlier_only": "ليس لدي منظر حديث من الكاميرا. كان هناك {item} {where} قبل {age}.",
        "quality_text": "لا أستطيع قراءة النص جيداً لأن {problem}. ثبّت الهاتف واستخدم إضاءة أفضل.",
        "quality_objects": "لا أستطيع التعرف على الأشياء جيداً لأن {problem}. ثبّت الهاتف واستخدم إضاءة أفضل.",
        "quality_caveat": " ملاحظة: {problem}، فربما فاتني شيء.",
        "image_too_dark": "الصورة مظلمة جداً",
        "image_blurry": "الصورة غير واضحة",
        "image_overexposed": "الصورة ساطعة جداً",
        "u_low": "الإجابة مبنية على صورة حديثة وواضحة.",
        "u_medium": "قد لا تكون الإجابة دقيقة تماماً.",
        "u_high": "ليس لدي ما يكفي من الأدلة الموثوقة للإجابة.",
        "similar_yes": "نعم، لدي صور سابقة تشبه هذا المنظر كثيراً: {items}.",
        "similar_no": "ليس لدي منظر سابق في هذه الجلسة يشبه المنظر الحالي.",
        "similar_no_anchor": "ليس لدي منظر حديث يمكن مقارنته.",
    },
}

GROUNDED_LANGUAGES = frozenset(T)


class GroundedTemplateProvider:
    provider_name = "grounded"

    def __init__(
        self,
        *,
        policy: SelectionPolicy = SelectionPolicy(),
        clock: Callable[[], datetime] = utc_now,
        clear_confidence: float = 0.6,
    ) -> None:
        self._policy = policy
        self._clock = clock
        self._clear = clear_confidence

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        vocabulary = {d.label for f in context.evidence_frames for d in f.detections}
        intent, target = classify_with_target(context.question_text, vocabulary)
        if intent == "door_state":
            from app.services.grounding.door_answer import answer_door_state
            return answer_door_state(context, self._clock())
        window = parse_time_window(context.question_text) if intent == "history" else None
        selection = select_evidence(
            context.evidence_frames,
            intent=intent,
            now=self._clock(),
            policy=self._policy,
            pinned=frozenset(context.retrieved_frame_ids),
            window=window,
        )
        history_trace.emit("grounded_selection", intent=intent, label=target,
            current_ids=[str(f.frame_id) for f in selection.current],
            historical_ids=[str(f.frame_id) for f in selection.historical],
            dropped_stale=selection.dropped_stale, dropped_over_budget=selection.dropped_over_budget)
        return self.answer_from_selection(context, selection, target=target, window=window)

    # Public so a real-model provider can fall back to it with the same selection.
    def answer_from_selection(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
        *,
        used_fallback: bool = False,
        target: str | None = None,
        window=None,
    ) -> VlmAnswerDraft:
        lang = context.language if context.language in T else "en"
        t = T[lang]
        now = self._clock()
        intent = selection.intent
        if intent == "find" and target is None:
            intent = "scene"

        def name(label: str) -> str:
            return display_label(label, lang)

        def item(label: str) -> str:
            return with_article(label) if lang == "en" else display_label(label, "ar")

        def where(det) -> str:
            return POSITION_TEXT[lang][position(det.bbox)]

        def problem(frame: EvidenceFrame) -> str | None:
            for code in _QUALITY_ORDER:
                if code in frame.quality_issues:
                    return code
            return None

        def age(frame: EvidenceFrame) -> str:
            seconds = max(0, int((now - frame.captured_at).total_seconds()))
            if lang == "ar":
                return arabic_duration(seconds)
            if seconds < 120:
                return t["seconds"].format(n=seconds)
            return t["minutes"].format(n=seconds // 60)

        def draft(
            text: str,
            level: UncertaintyLevel,
            reason: str | None,
            frames: list[EvidenceFrame],
            labels=None,
            snippets=None,
            *,
            cite_labels: bool = False,
            cite_snippets: bool = False,
        ):
            if (frames and frames[0].detections and "image_blurry" in frames[0].quality_issues
                    and intent in ("scene", "find", "count", "spatial", "unknown")):
                text += " " + ("الصورة غير واضحة قليلاً." if lang == "ar" else "The image is a bit blurry.")
            # Arabic medium answers get one short hedge, unless they already hedge.
            if (lang == "ar" and level == "medium" and t["u_medium"] not in text
                    and not any(word in text for word in ("قد ", "ربما", "لست متأكد"))):
                text += " " + t["u_medium"]
            refs = [
                EvidenceRef(
                    frame_id=f.frame_id,
                    captured_at=f.captured_at,
                    relevance_score=f.relevance_score,
                    detection_labels=sorted({d.label for d in f.detections})
                    if (labels or cite_labels) and f.detections
                    else None,
                    ocr_snippets=[line.text for line in f.ocr_lines]
                    if (snippets or cite_snippets) and f.ocr_lines
                    else None,
                )
                for f in frames
            ]
            return VlmAnswerDraft(
                answer_text=text,
                language=lang,
                uncertainty=Uncertainty(level=level, reason_code=reason,
                    message=text if reason == "historical_object_possible" else t[f"u_{level}"]),
                evidence_refs=refs,
                provider_name=self.provider_name,
                used_fallback=used_fallback,
            )

        if intent == "safety":
            return draft(t["safety"], "high", "safety_not_assessed", [])
        if intent == "count" and target is None:
            message = ("I can't reliably identify which object to count." if lang == "en" else
                       "لا أستطيع تحديد الشيء المطلوب عده بشكل موثوق.")
            return draft(message, "high", "count_target_unknown", [])
        if selection.current and intent not in ("history", "similar", "change"):
            frame = selection.current[0]
            status = frame.ocr_status if intent in ("read_text", "text_presence") else frame.detection_status
            if status == "skipped":
                bad = problem(frame)
                if bad is not None:
                    key = "quality_text" if intent in ("read_text", "text_presence") else "quality_objects"
                    return draft(t[key].format(problem=t[bad]), "high", bad, [frame])
                message = (
                    "I have a recent camera image, but its analysis is still pending. I can't verify objects or text yet."
                    if lang == "en" else
                    "لدي صورة حديثة من الكاميرا، لكن تحليلها لم يكتمل بعد. لا أستطيع تأكيد الأشياء أو النصوص حتى الآن."
                )
                return draft(message, "high", "current_frame_analysis_pending", [frame])
        if intent == "spatial" and lang == "en":
            frame = selection.current[0] if selection.current else None
            neighbors = image_neighbors(frame, target, min_confidence=0.70) if frame else []
            if not neighbors:
                return draft("I can't reliably tell which objects are next to that in the current camera image.",
                             "high", "spatial_relationship_uncertain", [frame] if frame else [])
            items = t["and"].join(dict.fromkeys(item(d.label) for d in neighbors))
            return draft(f"In the camera image, I can see {items} beside the {name(target)}.",
                         "medium", "image_relative_adjacency", [frame], True)
        if intent == "history" and (target is not None or is_history_presence_question(context.question_text)):
            # Current frames never establish a past sighting. Absence in a bounded
            # selection is only a report of non-detection, not proof of absence.
            frames = selection.historical
            reliable = [f for f in frames if f.detection_status in (None, "ok") and not f.quality_issues]
            matching = [f for f in reliable if any(d.label == target and d.confidence >= 0.70
                                                 for d in f.detections)]
            possible = [f for f in reliable if any(d.label == target and 0.35 <= d.confidence < 0.70
                                                 for d in f.detections)]
            if history_trace.enabled():
                history_trace.emit("historical_grounding", intent=intent, label=target,
                    retrieval_notes=context.retrieval_notes, decisions=[{
                        "frame_id": str(f.frame_id), "captured_at": f.captured_at,
                        "rejections": (
                            (["detection_not_observed"] if f.detection_status not in (None, "ok") else [])
                            + (["historical_capture_quality"] if f.quality_issues else [])
                            + (["requested_label_missing"] if not any(d.label == target for d in f.detections)
                               else ["below_historical_confidence"] if not any(
                                   d.label == target and d.confidence >= 0.70 for d in f.detections) else [])),
                        "accepted": f in matching,
                        "possible": f in possible,
                        "tier": "confirmed" if f in matching else "possible" if f in possible else "unusable"
                    } for f in frames])
            if target is not None and matching:
                sighting = matching[0]
                return draft(t["history_found"].format(item=item(target), age=age(sighting)),
                             "medium", "historical_object_seen", [sighting], True)
            if target is not None and possible:
                # Repeated frames, including distinct captures of a stationary
                # scene, are correlated. Do not aggregate scores or promote them
                # to confirmation. Cite one actual capture, using its own score.
                sighting = max(possible, key=lambda f: (
                    max(d.confidence for d in f.detections if d.label == target),
                    f.captured_at, str(f.frame_id)))
                return draft(t["history_possible"].format(item=item(target), age=age(sighting)),
                             "high", "historical_object_possible", [sighting], True)
            # Selection trims very weak detections. They still mean uncertainty,
            # rather than evidence that the target was never detected.
            historical_ids = {f.frame_id for f in frames}
            weak_match = any(d.label == target for f in context.evidence_frames
                             if f.frame_id in historical_ids for d in f.detections)
            if target is None or not reliable or weak_match or context.retrieval_notes:
                history_trace.emit("historical_uncertainty", target_missing=target is None,
                    no_reliable_history=not reliable, weak_match=weak_match,
                    retrieval_notes=context.retrieval_notes)
                return draft(t["history_uncertain"],
                             "high", "historical_presence_uncertain", [])
            return draft(t["history_not_detected"].format(item=item(target)), "medium", "historical_object_not_detected",
                         reliable, True)
        if not selection.frames:
            return draft(t["no_evidence"], "high", "no_evidence", [])

        if intent == "similar":
            pinned_ids = frozenset(context.retrieved_frame_ids)
            semantic = [
                f
                for f in selection.frames
                if f.frame_id in pinned_ids
                and f.relevance_score is not None
                and f.relevance_score >= _SEMANTIC_MIN_RELEVANCE
            ]
            semantic.sort(key=lambda f: (-(f.relevance_score or 0), -f.captured_at.timestamp()))
            if not selection.current and not semantic:
                if selection.historical:
                    return draft(
                        t["similar_no_anchor"],
                        "high",
                        "no_embedding_anchor",
                        [],
                    )
                return draft(t["no_evidence"], "high", "no_evidence", [])
            if not semantic:
                cite = selection.current[:1] if selection.current else []
                return draft(t["similar_no"], "medium", "no_similar_history", cite, cite_labels=True)
            label = "a similar view" if lang == "en" else "منظر مشابه"
            items = [t["item_ago"].format(item=label, age=age(f)) for f in semantic[:5]]
            cited = semantic[:5]
            if selection.current:
                anchor = selection.current[0]
                if anchor.frame_id not in {f.frame_id for f in cited}:
                    cited = [anchor, *cited]
            level: UncertaintyLevel = "low" if semantic[0].relevance_score and semantic[0].relevance_score >= 0.75 else "medium"
            return draft(
                t["similar_yes"].format(items=t["sep"].join(items)),
                level,
                "semantic_similarity",
                cited,
                cite_labels=True,
            )

        if intent == "history":
            frames = selection.historical
            if window is not None and not frames:
                span = (arabic_window(int(window.total_seconds())) if lang == "ar"
                        else t["seconds"].format(n=int(window.total_seconds())) if window.total_seconds() < 120
                        else t["minutes"].format(n=int(window.total_seconds() // 60)))
                return draft(t["history_window_none"].format(window=span), "medium", "no_history_in_window", [])
            if not frames:
                return draft(t["history_none"], "high", "no_history", [])
            if lang == "en":
                from app.services.grounding.history_summary import summarize_history
                items, cited, uncertain = summarize_history(frames, name=name, age=age, item_ago=t["item_ago"])
                if not items:
                    return draft(t["history_uncertain"], "high", "historical_presence_uncertain", [])
                return draft(t["history"].format(items=t["sep"].join(items)),
                    "high" if uncertain else "medium",
                    "historical_evidence_uncertain" if uncertain else "historical_evidence", cited, True, True)
            items = []
            for f in frames:
                labels_here = [d.label for d in f.detections if target is None or d.label == target]
                texts_here = [] if target is not None else [f'"{line.text}"' for line in f.ocr_lines]
                for thing in [name(x) for x in labels_here] + texts_here:
                    entry = t["item_ago"].format(item=thing, age=age(f))
                    if entry not in items:
                        items.append(entry)
            if not items:
                return draft(t["history_none"], "high", "no_history", [])
            return draft(t["history"].format(items=t["sep"].join(items[:8])), "medium", "historical_evidence", frames, True, True)

        if intent == "change":
            if not selection.current:
                return draft(t["no_current"].format(age=age(selection.historical[0])), "high", "no_current_evidence", [])
            older = selection.historical or selection.current[1:]
            if not older:
                return draft(t["no_previous"], "high", "no_previous_evidence", [])
            newer, previous = selection.current[0], older[0]
            diff = compare_frames(newer, previous)
            if not diff.changed:
                return draft(t["no_change"].format(age=age(previous)), "medium", None, [newer, previous], True, True)
            parts = []
            new_items = [name(x) for x in diff.appeared_objects] + [f'"{x}"' for x in diff.appeared_text]
            gone_items = [name(x) for x in diff.disappeared_objects] + [f'"{x}"' for x in diff.disappeared_text]
            if new_items:
                parts.append(t["change_new"].format(items=t["sep"].join(new_items)))
            if gone_items:
                parts.append(t["change_gone"].format(items=t["sep"].join(gone_items)))
            return draft(t["change"].format(age=age(previous), parts="; ".join(parts)), "medium", None, [newer, previous], True, True)

        if intent == "find":
            return self._answer_find(selection, target, lang, t, draft, age, item, where)
        if intent == "count":
            return self._answer_count(selection, target, lang, t, draft, age)

        # scene / read_text / text_presence / unknown use the current view only.
        if not selection.current:
            return draft(t["no_current"].format(age=age(selection.historical[0])), "high", "no_current_evidence", [])
        frame = selection.current[0]

        if intent in ("read_text", "text_presence"):
            if frame.ocr_status in ("unavailable", "failed", "skipped"):
                return draft(t["ocr_unavailable"], "high", "ocr_unavailable", [])
            lines = [
                line
                for line in frame.ocr_lines
                if (line.text.strip() and (intent == "read_text" or len(line.text.strip()) >= 2))
                and line.confidence >= self._clear
            ]
            if not lines:
                bad = problem(frame)
                if bad is not None:
                    return draft(t["quality_text"].format(problem=t[bad]), "high", bad, [frame])
                key = "no_text"
                return draft(t[key], "medium", "no_text_detected", [frame])
            quotes = t["sep"].join(f'"{line.text}"' for line in lines)
            if any(looks_like_injection(line.text) for line in lines):
                return draft(t["text_injection"].format(quotes=quotes), "medium", "ocr_instruction_like", [frame], snippets=True)
            key = "text_yes" if intent == "text_presence" else "text"
            level: UncertaintyLevel = "low" if min(line.confidence for line in lines) >= self._clear else "medium"
            return draft(t[key].format(quotes=quotes), level, None, [frame], snippets=True)

        # scene (and unknown, which reports the scene with medium uncertainty)
        if frame.detection_status in ("unavailable", "failed"):
            return draft(t["detection_unavailable"], "high", "detection_unavailable", [])
        groups: dict[str, list] = {}
        for d in sorted(frame.detections, key=lambda d: -d.confidence):
            groups.setdefault(d.label, []).append(d)
        labels = list(groups)
        bad = problem(frame)
        if not labels:
            if bad is not None:
                return draft(t["quality_objects"].format(problem=t[bad]), "high", bad, [frame])
            text = t["no_objects"]
            level = "medium"
            reason = "no_objects_detected"
        else:
            phrases = [
                describe_group(label, len(dets), position(dets[0].bbox), lang)
                for label, dets in list(groups.items())[:6]
            ]
            items = phrases[0] if len(phrases) == 1 else t["sep"].join(phrases[:-1]) + t["and"] + phrases[-1]
            text = t["objects"].format(items=items, age=age(frame))
            clear = all(d.confidence >= self._clear for d in frame.detections)
            level = "low" if clear and bad is None else "medium"
            reason = bad
            if bad is not None and bad != "image_blurry":
                text += t["quality_caveat"].format(problem=t[bad])
        if intent == "unknown":
            return draft(t["unknown"].format(summary=text), "medium", "intent_unclear", [frame], labels=bool(labels))
        return draft(text, level, reason, [frame], labels=bool(labels))

    def _answer_find(self, selection, target, lang, t, draft, age, item, where) -> VlmAnswerDraft:
        """'Is there a chair?' / 'Where is the door?': never states absence as fact."""
        current = selection.current[0] if selection.current else None
        earlier = None
        for frame in selection.historical:
            hits = [d for d in frame.detections if d.label == target]
            if hits:
                earlier = (frame, max(hits, key=lambda d: d.confidence))
                break
        if current is None:
            if earlier is None:
                if selection.historical:
                    return draft(
                        t["no_current"].format(age=age(selection.historical[0])), "high", "no_current_evidence", []
                    )
                return draft(t["no_evidence"], "high", "no_evidence", [])
            frame, det = earlier
            return draft(
                t["found_earlier_only"].format(item=item(target), age=age(frame), where=where(det)),
                "high", "no_current_evidence", [frame], labels=True,
            )
        if current.detection_status in ("unavailable", "failed"):
            return draft(t["detection_unavailable"], "high", "detection_unavailable", [])
        hits = sorted((d for d in current.detections if d.label == target), key=lambda d: -d.confidence)
        if hits:
            phrase = describe_group(target, len(hits), position(hits[0].bbox), lang)
            level: UncertaintyLevel = "low" if hits[0].confidence >= self._clear else "medium"
            return draft(t["found"].format(item=phrase, age=age(current)), level, None, [current], labels=True)
        if earlier is not None:
            frame, det = earlier
            return draft(
                t["not_found_seen_before"].format(item=item(target), age=age(frame), where=where(det)),
                "medium", "object_not_in_current_view", [current, frame], labels=True,
            )
        return draft(t["not_found"].format(item=item(target)), "medium", "object_not_detected", [current])

    def _answer_count(self, selection, target, lang, t, draft, age) -> VlmAnswerDraft:
        """'How many chairs?': counts detections in the CURRENT view only, with a
        per-position breakdown. Zero is reported as 'not detected', not as fact."""
        if not selection.current:
            if selection.historical:
                return draft(t["no_current"].format(age=age(selection.historical[0])), "high", "no_current_evidence", [])
            return draft(t["no_evidence"], "high", "no_evidence", [])
        frame = selection.current[0]
        if frame.detection_status in ("unavailable", "failed"):
            return draft(t["detection_unavailable"], "high", "detection_unavailable", [])
        hits = [d for d in frame.detections if d.label == target]
        name = display_label(target, lang) if lang == "ar" else plural(target)
        if not hits:
            return draft(t["count_none"].format(items=name), "medium", "object_not_detected", [frame])
        by_pos: dict[str, int] = {}
        for d in hits:
            by_pos[position(d.bbox)] = by_pos.get(position(d.bbox), 0) + 1
        pos_text = POSITION_TEXT[lang]
        singular = display_label(target, "ar")
        head = (
            f"{len(hits)} {target if len(hits) == 1 else plural(target)}" if lang == "en"
            else arabic_count(target, len(hits), singular)
        )
        if len(by_pos) == 1:
            items = f"{head} {pos_text[next(iter(by_pos))]}"
        else:
            gender = noun_gender(target, singular)
            parts = [f"{n if lang == 'en' else number_word(n, gender)} {pos_text[p]}"
                     for p, n in sorted(by_pos.items(), key=lambda kv: ("left", "middle", "right").index(kv[0]))]
            joined = t["sep"].join(parts[:-1]) + t["and"] + parts[-1]
            items = f"{head}: {joined}"
        level: UncertaintyLevel = "low" if min(d.confidence for d in hits) >= self._clear else "medium"
        return draft(t["count"].format(items=items, age=age(frame)), level, None, [frame], labels=True)
