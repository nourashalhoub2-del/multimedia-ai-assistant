"""General English history: one actual capture per item, no confidence pooling."""

def summarize_history(frames, *, name, age, item_ago, limit=8):
    # Same .70 boundary as historical object confirmation; detector settings stay
    # unchanged. Repetition across correlated captures never raises confidence.
    objects, texts = {}, {}
    for frame in frames:
        if frame.quality_issues:
            continue
        if frame.detection_status in (None, "ok"):
            for det in frame.detections:
                prior = objects.get(det.label)
                if prior is None or (det.confidence, frame.captured_at) > (prior[1].confidence, prior[0].captured_at):
                    objects[det.label] = (frame, det)
        if frame.ocr_status in (None, "ok"):
            for line in frame.ocr_lines:
                texts.setdefault(line.text, (frame, line))
    entries = []
    for label, (frame, det) in objects.items():
        weak = det.confidence < .70
        entries.append((frame, det, None, weak,
            item_ago.format(item=("possibly " if weak else "") + name(label), age=age(frame))))
    for text, (frame, line) in texts.items():
        entries.append((frame, None, line, False, item_ago.format(item=f'"{text}"', age=age(frame))))
    selected = entries[:limit]
    cited = {}
    for frame, det, line, _, _ in selected:
        key = (frame.frame_id, frame.captured_at)
        if key not in cited:
            cited[key] = frame.model_copy(update={"detections": [], "ocr_lines": []})
        if det is not None:
            cited[key].detections.append(det)
        if line is not None:
            cited[key].ocr_lines.append(line)
    return [entry[4] for entry in selected], list(cited.values()), any(entry[3] for entry in selected)
