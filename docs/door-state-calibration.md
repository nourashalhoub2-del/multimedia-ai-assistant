# Optional door-state calibration

The default works without calibration photos. Leave `ALERT_DOOR_CALIBRATION_DIR`
unset: the local OpenCLIP provider compares averaged closed/open text-prompt scores
on each detected door crop. Detector label wording is ignored. A score difference
below `ALERT_DOOR_STATE_MIN_MARGIN` (provisional default 0.03) produces the generic door description.
The crop vote must also agree with a coarse visual vote. A large connected region
with contrasting colour/texture inside the crop or beside it votes open; a crop
with at least 85% in its dominant RGB bin votes closed. Ambiguous or conflicting
votes produce uncertainty. These heuristics require physical evaluation.
The exact state prompts are `a closed door`, `a shut wooden door`, `a door that is
closed`; and `an open door`, `an open doorway showing another room`, `a door
standing open`.

With `ALERT_DEBUG=1`, the stable launcher enables `app.services.alerts.door`.
`door_votes` contains only six numbers: closed similarity, open similarity,
signed margin, embedding vote, visual vote, connected contrast area fraction.
Votes are +1 closed, -1 open, 0 uncertain. No pixels, OCR, or identifiers enter
these lines. The existing 3-second crop cache can reuse a vote; question evidence
now lasts 5 seconds and gives uncertainty after the crop vote expires.
SmolVLM is not involved. Results still need physical test on each phone/demo scene.

For a later prototype experiment, take five photos with the door closed and five
with it open. Include the door frame and opening, vary ordinary lighting and camera
framing, and omit people, reflections of people, readable private text and personal
items. Keep images outside the repository, for example:

```text
C:\viewsense-calibration\doors\closed\  (5 photos)
C:\viewsense-calibration\doors\open\    (5 photos)
```

Only when intentionally enabling that experiment, set `ALERT_DOOR_CALIBRATION_DIR`
in the calling shell, then restart the launcher. Do not edit the real `.env` for
this task. JPEG, PNG and WebP images are read locally; normalized image vectors are
averaged per state in memory. Repository-local directories are rejected. No image,
crop, prototype file or model is written or downloaded by this hook. Unset the
variable and restart to return to text-prompt scoring.

Never add these photos, crops or model weights to Git. The stated existing photo
directory was not accessed in this implementation, following the task's explicit
no-photo path. Real-photo leave-one-out metrics are **not available**: zero photos
were evaluated. Synthetic regression counts are not calibration accuracy.

Before adopting prototypes, evaluate each of the ten images against prototypes
averaged from the other nine (exclude the held-out sample from its own class),
then report closed/open/unknown counts, class totals and errors. This evaluation
has not been performed on real photos here; it must not be reported as a result.
