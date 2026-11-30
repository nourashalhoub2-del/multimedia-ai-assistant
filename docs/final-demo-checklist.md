# Final phone demonstration checklist — English + Arabic

All rows are **needs physical test** for this review. Leave results blank until
actually observed; the earlier user-reported 20/20 run is separate evidence.
Run both language variants where applicable. Record device/Android version, app
build, branch/commit, date, tester, launcher flags and observed problems.
Use stationary scenes and an informed consenting tester. Box occupancy is a
visual heuristic and does not measure physical distance or provide directions.

| Check / الفحص | Expected result / النتيجة المتوقعة | ✅ / ❌ |
|---|---|---|
| Live stream / البث المباشر | Consented phone stream reaches laptop; end session disconnects / يظهر بث الهاتف بعد الموافقة وينقطع عند إنهاء الجلسة | — |
| Boxes / مربعات الكشف | Visible objects have current labels; Arabic labels in AR mode / تسميات حديثة للأجسام وبالعربية في الوضع العربي | — |
| Test warning / تنبيه تجريبي | Settings button uses the automatic-warning announcer: door tone, vibration and “Test warning” / “تنبيه تجريبي” while idle; requires no backend session | — |
| Medium / tall narrow door / مربع باب متوسط | Launcher confidence ≥0.2; area ≥8% and <35%: information speech only. Area 15%, height 80% must not trigger warning channels. State comes only from crop scores | — |
| Large door box / مربع باب كبير | Area ≥35% (configurable); 40% fixture warns for closed/unknown. Height alone never triggers. Closed → tone + vibration + “Closed door ahead.” / “باب مغلق أمامك.”; open → “Open door ahead.” / “باب مفتوح أمامك.” without warning channels; unknown → tone + vibration + “Door ahead.” / “باب أمامك.” | — |
| Open/closed state / حالة الباب | Ignore detector state wording. Averaged local OpenCLIP crop scores need margin ≥0.08; otherwise generic door wording. No qualified closure wording. Cache per session/box about 3 s. Calibration unset | — |
| Tiny door box / مربع باب صغير | Below 8% area: no door output, unless a deliberately configured area gate is lower. Detector override defaults: door/closed door 0.2, open door 0.25 | — |
| Red warning banner / شريط التحذير الأحمر | Large white localized text and icon on red, pinned above Assist content for about 3 s or replaced by the next warning; neutral information style; RTL and TalkBack liveRegion; no overlap with Ask/Stop/Read text | — |
| Camera blocked / صورة محجوبة | Large door/wall followed within 3 s by blurry/dark empty capture: tone, vibration and “Something very close to the camera.” / “شيء قريب جداً من الكاميرا.”; random poor frames stay silent. Memory expires; 20 s cooldown | — |
| Wall / الحائط | Confidence ≥0.35 and area ≥40%: tick, vibration, “Wall close ahead.” / “حائط قريب أمامك”; 39% area does not. Same-type cooldown 20 s | — |
| Sign / اللافتة | OCR confidence ≥0.5; FXIT/GEXIT/EXITS/EX1T → EXIT, ST0P → STOP; TEXT and long embedded tokens rejected. WC exact; Arabic exact after diacritics/tatweel removal. Cadence and explicit reads feed events; one keyword per 20 s | — |
| Answer overlap / تداخل الإجابة | Trigger warning during answer: answer continues; warning audio/speech suppressed while busy; vibration can still occur / تستمر الإجابة دون مقاطعة صوتية مع إمكان الاهتزاز | — |
| Proximity cue / تنبيه حجم الجسم | Confident large supported object gives fresh cue; continuous box does not repeat after cooldown / تنبيه حديث لجسم كبير دون تكرار للمربع المستمر | — |
| Laptop vs chair / حاسوب محمول وكرسي | Large laptop/electronics/cup/bottle: no automatic obstacle warning. Large confident chair: warning. Q&A and boxes still describe supported objects | — |
| Blurry answer / إجابة بصورة غير واضحة | Choose sharpest usable capture within about 2 s. Blurry detections still support an answer plus “The image is a bit blurry.” / “الصورة غير واضحة قليلاً.” All recent captures blurry and empty: blur refusal | — |
| Scene question variants / صيغ وصف المشهد | “what is in the front of me”, “what's in front”, “what do you see”, “describe what you'll see”, “what is around me”, “شو قدامي”, “ماذا أمامي”, “ماذا ترى”, “صف ما تراه” route to scene descriptions without an unknown-intent prefix | — |
| Enhancement / تحسين الصورة | Restart with VIEWSENSE_DEMO_ENHANCEMENT=1; dark/blurry frame exposes `enhanced: ...` dashboard tag; original preview retained; quality limitations remain / تظهر علامة التحسين وتبقى قيود الجودة | — |
| English voice / سؤال صوتي إنجليزي | English question gets transcript and evidence-grounded answer / نص السؤال وإجابة مبنية على الأدلة | — |
| Arabic voice / سؤال صوتي عربي | Arabic-selected question gets Arabic transcript/answer and installed Google Arabic TTS / سؤال وإجابة ونطق عربي | — |
| Wrong language / لغة مختلفة | Language mismatch message appears; no unintended question submission / تظهر رسالة اختلاف اللغة دون إرسال سؤال غير مقصود | — |
| Read text EN / قراءة نص إنجليزي | Consecutive English lines read as phrases in order / قراءة السطور الإنجليزية كعبارات بالترتيب | — |
| Read text AR / قراءة نص عربي | Consecutive Arabic lines read as phrases, not isolated words / قراءة السطور العربية كعبارات | — |
| Colour / اللون | “What colour is the cup?” / “ما لون الكوب؟” describes supported evidence or abstains / وصف مدعوم أو امتناع عند غياب الدليل | — |
| Counting / العد | Separated visible objects get supported count; uncertainty retained / عدد مدعوم للأجسام المنفصلة مع بيان عدم اليقين | — |
| Object history / تاريخ الأجسام | Show then remove an object; “Did you see X?” / “هل رأيت …؟” uses recent retained evidence / استرجاع دليل سابق ضمن مدة الاحتفاظ | — |
| Room-number history / رقم الغرفة سابقاً | Show readable room number, change scene, ask EN/AR; report actual captured digits or abstain / استرجاع الأرقام المقروءة فعلاً أو الامتناع | — |
| Semantic search / البحث الدلالي | Dashboard text search returns relevant retained observations with authenticated thumbnails / نتائج ذات صلة وصور مصغرة للمصرح لهم | — |
| QR pairing / الاقتران بالرمز | Laptop browser pairs with phone session; verify intended LAN endpoints / اقتران جلسة الهاتف بمتصفح الحاسوب | — |
| Image consent + blurring / موافقة الصور والتمويه | No image without storage consent; consenting face fixture blurred in stored image; revocation removes access / تخزين بالموافقة وتمويه الوجه في الصورة المخزنة وإلغاء الوصول بعد السحب | — |
| 180 s retention / الاحتفاظ ١٨٠ ثانية | Separate consented capture expires from evidence/image retrieval after TTL and cleanup; do not equate with Q&A metadata deletion / انتهاء إتاحة الدليل والصورة بعد المدة والتنظيف | — |
| Help / المساعدة | Help opens from app navigation and content is readable in EN/AR / فتح المساعدة وقراءة المحتوى باللغتين | — |
| History tab / تبويب السجل | Current-session history loads and stays isolated from other sessions / عرض سجل الجلسة فقط | — |

Stored-image blurring does not anonymize the live video stream. No face identity
recognition is used. Do not attach private captures or recordings to this report.

## Door questions, blur and OCR follow-up — needs physical test

Stable launcher: `VISION_BLUR_MIN_SHARPNESS=0.04` is **provisional**, used only
when the caller has not defined it. Code default remains 0.08. No SM A515F
DEBUG min/median/max/sample lines were available; the user will physically test
0.04 and supply results. `ALERT_DEBUG=1` now enables those numeric statistics.

| Door question case | English expected prefix | Arabic expected prefix | Physical result |
|---|---|---|---|
| Closed crop above margin | The door looks closed. | يبدو أن الباب مغلق. | needs physical test |
| Open crop above margin | The door looks open. | يبدو أن الباب مفتوح. | needs physical test |
| Below margin or classifier unavailable | I can see a door, but I can't tell if it is open or closed. | أرى باباً، لكن لا أستطيع معرفة إن كان مفتوحاً أم مغلقاً. | needs physical test |
| No door detection within 3 s | I don't see a door right now. | لا أرى باباً الآن. | needs physical test |
| Blurry candidate at confidence 0.31–0.41 | State/uncertainty answer plus The image is a bit blurry. | إجابة الحالة ثم الصورة غير واضحة قليلاً. | needs physical test |
| Box disappears for up to 3 s | Reuse candidate's original image position and crop result; no additional door warning | استخدام دليل الباب الحديث وموقعه في الصورة دون تحذير باب إضافي | needs physical test |
| Candidate expires after 3 s | I don't see a door right now. | لا أرى باباً الآن. | needs physical test |
| OCR single digit/symbol | Hidden from overlay, new_text and sign checks; retained by Read text and explicit read_text | إخفاء الرمز المفرد من العرض والتنبيهات مع إبقائه عند طلب القراءة | needs physical test |

Ask all supported EN phrases: “is the door open”, “is the door closed”,
“is the door open or closed”, “is the door shut”, “is there a door”.
Ask all supported AR phrases: “هل الباب مفتوح”, “هل الباب مغلق”, “هل الباب مسكر”,
“الباب مفتوح أو مسكر”, “في باب”, “هل يوجد باب”.
For detections, check image-relative left/centre/right wording. State uses the
same local crop classifier and configured margin as warnings, never the detector's
open/closed label. Model accuracy and phone outputs remain needs physical test.

Retest procedure and automated results: [door question follow-up report](door-question-followup-report.md).

Automated follow-up validation: backend **2535 passed, 201 skipped**; Flutter
**274 passed**; dashboard **141 passed (21 files)**. Flutter analysis: **0 errors,
0 warnings, 38 existing infos** (exit 1). These results do not establish physical
phone behavior; all follow-up phone rows above remain needs physical test.
