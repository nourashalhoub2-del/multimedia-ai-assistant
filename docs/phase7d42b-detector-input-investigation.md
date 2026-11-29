# Phase 7D.4.2B — detector input acceptance investigation

> **EXPERIMENTAL — NOT ACCEPTED FOR NORMAL USE.** Reduced-resolution inference
> was rejected. Approximately 49% of sustained-test frames were opaque
> (780/1,587); protected delivery was 4.43 FPS. Live-person coverage and
> same-process recovery remain unvalidated. This source/tests/aggregate-results
> checkpoint is preservation only and does not establish normal-use acceptance.

Branch: feature/live-face-anonymization. No dependency/model/backend changes.

## Acceptance gate and benchmark

`DetectorGeometry.ACCEPTED_MAX_EDGE` remains zero (full detector input). Smaller
input must not become the publication default without physical coverage and
sustained-video acceptance. Published output always uses the original I420
dimensions; the candidate input is separately scaled by WebRTC's existing native
I420 crop/scale implementation, then converted to NV21. Bounding rectangles are
scaled outwards in upright coordinates, inverse-rotated and padded 40% in original
buffer coordinates before masking every detected face. No prior boxes are reused.

The debug-only `privacyBenchmark` Activity intent enables an explicitly opaque
comparison mode. It samples one current I420 frame at a time, runs full input and
800/640/480 long-edge inputs on that same frame, and discards the pixels after use.
No image/recording is saved or logged. The whole benchmark video is opaque; its
output FPS or rejection ratio must not be presented as usable protected video.
Timings compare inference and scale/convert/IPC/detection work, excluding masking;
they do not represent an authorization to publish an old sampled frame.

Coverage uses one-to-one bounding-box IoU >= 0.5 against full-input detections.
Only aggregate faces/matches/missing-frame counts are logged, never coordinates
or tracking IDs. This is relative coverage, not ground truth or an anonymity
guarantee. A zero-face baseline cannot validate a trial expected to contain faces.
The operator controls frontal/profile/moving/distant/multiple-face trial labels.
Cold/warm inference is included in reported means/maxima; sequential input-size
changes and tracking state are limitations of this comparison.

## Worker recovery

ML Kit runs in a private, non-exported `:face_privacy` Android service process.
The service explicitly calls the existing public `MlKit.initialize` API because
the default-process manifest provider does not initialize this secondary process.
Frame bytes pass through anonymous RAM pipes; native rectangles return through
private Binder calls. IPC and pipe-writing executors each have one worker and a
two-item bounded queue, not a new thread per frame/session. Input is reserved
until its exact request completes. The app's total publication freshness deadline
is still 180 ms; late results only release resources and update aggregate timing.

A separate service watchdog kills its process after two seconds of stuck work.
Session closure also kills the verified child PID from the parent process, so
even frozen remote Java/Binder threads cannot keep the old request alive across
sessions. Binder death fails the pending task; the slot retires and subsequent
frames can bind a fresh worker. The watchdog is a cleanup limit, not an increased
publication deadline. No raw fallback, partial result, or stale rectangle is used.

## Host validation

Offline Gradle native tests/build passed: 23 tests. Focused Flutter protection and
publisher tests passed: 14. Geometry tests cover all four rotations, fractional
outward rounding, dimensions, multiple/moving matches and duplicate-match rejection.
Lifecycle/gate tests cover pending input exclusivity, cancellation, session abort,
late callbacks, initialization retry, repeated sessions, and opaque-only benchmark
frames. Host fake-engine tests do not themselves prove Android process recovery.

## Reproduce

Use the offline rebuild/install commands in phase7d4-native-live-face-anonymization.md.
Then enable opaque diagnostics on the existing debug APK:

```powershell
$adb='D:\dev\Android-SDK\platform-tools\adb.exe'
& $adb shell am start -n com.viewsense.flutterdev/.MainActivity --ez privacyBenchmark true --es privacyTrial frontal
& $adb logcat -d -s FacePrivacyBench:I LiveFacePrivacy:I
```

Start a consented session. Supported labels: latency, frontal, profile, moving,
distant, multiple. Change labels only after the operator positions subjects, and
hold each controlled trial long enough for paired samples. To exit diagnostics:

```powershell
& $adb shell am start -n com.viewsense.flutterdev/.MainActivity --ez privacyBenchmark false
```

Stop/Start a new consented session after exiting the benchmark. A full process
restart also clears the debug intent flag when launched without that extra.

## Actual A32 outcome, 2026-11-29: reduced input REJECTED

The operator clarified that the scene contains **six face images at different
angles**, not six live consenting people. Frontal/profile labels describe the
operator's proxy setup; motion was a phone pan and distance was a farther camera
position. These observations do not establish live-person recall or anonymity.
All comparisons used the same sampled frame with a 960x720 original buffer.
No images or individual coordinates were saved. Numeric aggregates are in
`docs/results/phase7d42b-samsung-2026-11-29.json`.

| Proxy | Samples | Full-input boxes | Matched at 800 / 640 / 480 long edge |
|---|---:|---:|---|
| Frontal-labelled | 76 | 67 | 43 / 19 / 10 |
| Profile-labelled | 49 | 226 | 211 / 199 / 123 |
| Motion | 43 | 242 | 234 / 233 / 211 |
| Distant | 40 | 238 | 202 / 147 / 104 |

Frontal/profile/distant baselines had 20/7/2 empty frames respectively. Motion
had no empty baseline frames. Counts are paired detector-box agreement at IoU
0.5, not verified true-face recall; six-image composition, changing detector
input/tracking state and an uncontrolled physical setup limit interpretation.
Conservative coverage acceptance failed for every candidate, so no reduced input
was enabled, even where it was faster.

The distant proxy mean inference / work times (ms) were:

| Input | Inference | Scale/convert/IPC/inference work | Work >180ms |
|---|---:|---:|---:|
| 960x720 | 251.23 | 290.52 | 37/40 |
| 800x600 | 224.83 | 251.73 | 38/40 |
| 640x480 | 139.31 | 159.57 | 7/40 |
| 480x360 | 84.99 | 97.33 | 0/40 |

Work excludes masking and does not represent delivered protected frames. All
comparison-mode output was intentionally opaque. The faster 480 input lost
agreement with 134 of 238 full-input boxes in the distant proxy. The 800 input
remained too slow in this scene. Accepting either trade-off would not meet the
task's coverage/usability gate.

### Full-input validation and geometry retirement correction

The first isolated-worker build incorrectly treated all RuntimeExceptions as
engine failures, including per-frame masking geometry errors. This caused worker
churn/initialization drops. Final code retires on detector/transport failures;
invalid geometry remains opaque and has its own GEOMETRY counter without retiring
a healthy detector. Explicit secondary-process ML Kit initialization was also
required and verified before recording the accepted benchmark samples.

Final normal-mode sample at 13:08:52.362 (main PID 22632, before deliberate freeze):
656 frames, 274 protected (41.77%), 382 opaque; 143 TIMEOUT, 193 PENDING,
3 STALE_FRAME, 15 INITIALIZATION, 28 GEOMETRY, zero PROCESSING/CONVERSION/
STALE_TIMESTAMP. MeanProcessingMs 112.1784, meanInferenceMs 107.6981 across completed
requests, output 8.1571 FPS, protected output 3.4071 FPS. Whole-session aggregates
include startup and existing WebRTC adaptation; final input/source were both
960x720. Existing automatic encoder adaptation was unchanged. Sender reports at
720x960 before the freeze ranged from 3 to 9 encode FPS (13:08:06–13:08:49).
Normal-mode output is still not continuously usable; no 12-FPS/privacy acceptance
claim is made. Sender statistics do not independently measure remote rendering.

### Frozen worker test and qualification

Private PID 23753 was verified as the detector process and deliberately SIGSTOPed;
`/proc/23753/status` showed `T (stopped)`. Video stayed opaque with pending drops.
On in-app Stop, parent PID 22632 sent SIGKILL to 23753 at 13:09:18.913; system events
record its death at 13:09:18.972. Thus parent-side abort worked even with the remote
watchdog frozen. Android then recorded **main task removal** at 13:09:20.807.
The next stream used main PID 24863 / worker 25184 and completed protected frames.
Because the main task was removed, same-main-process restart was not physically
validated and must not be reported as passed. Native lifecycle tests separately
cover releasing the failed lease, fresh sessions, and rejecting late callbacks.
Both deliberately frozen worker PIDs (19212 and 23753) were confirmed gone.

Final post-restart sustained endpoint, 13:12:44.305: main 24863 / worker 25184,
approximately 182.35 seconds, 1587 frames = 807 protected + 780 opaque (359 TIMEOUT,
383 PENDING, 1 STALE_FRAME, 6 INITIALIZATION, 31 GEOMETRY; zero PROCESSING,
CONVERSION, STALE_TIMESTAMP and BENCHMARK). Output was 8.7028 FPS; protected output
4.4254 FPS; meanProcessingMs 107.2145 and meanInferenceMs 87.0385. Final original
source and detector input were both 960x720. Worker 25184 remained present and was
in normal sleeping state S, not stopped T. The scene was not independently
verified throughout this interval. This demonstrates continued full-input work,
not usable-video or coverage acceptance: approximately half the frames remained
opaque, and no reduced size was accepted.

Final offline native build/tests: 23 passed; focused Flutter tests: 14 passed.
The final APK was installed with benchmark mode disabled and full detector input
remaining the default. Backend AI, published-frame dimensions, stream targets,
bitrate, model/options and the 180ms publication guard were not changed. No new
dependencies, downloads, paid APIs, commits or pushes were used.

Changed source: detector geometry/input helpers, private detector service/client,
opaque benchmark runner, processor/slot/gate/channel wiring, MainActivity intent
handling, and the private service manifest entry. Tests cover geometry, worker
abort/late callbacks and benchmark fail-closed output; this note and aggregate JSON
record the experimental outcome. Live-person coverage, sustained usable protected
video and same-process restart acceptance remain blockers.
