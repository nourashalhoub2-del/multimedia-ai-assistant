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
| Large closed-door box / مربع باب مغلق كبير | Door area ≥25% OR height ≥70% triggers ding-dong, vibration and spoken door description / صوت واهتزاز ووصف لباب مغلق عند تحقق حجم المربع | — |
| Small closed-door box / مربع باب مغلق صغير | Below both thresholds: no closed-door announcement or repeating door tone / لا إعلان عن الباب ولا نغمة متكررة تحت العتبتين | — |
| Wall / الحائط | Large wall produces tick; backend wall event requires ≥60% area; repeating phone tone starts at 40% / نقرة للحائط الكبير وفق عتبات المساحة | — |
| Sign / اللافتة | EXIT/STOP or خروج/توقف produces sign event, sound, vibration and speech; recognized text retained / تنبيه ونطق النص المقروء | — |
| Answer overlap / تداخل الإجابة | Trigger warning during answer: answer continues; warning audio/speech suppressed while busy; vibration can still occur / تستمر الإجابة دون مقاطعة صوتية مع إمكان الاهتزاز | — |
| Proximity cue / تنبيه حجم الجسم | Confident large supported object gives fresh cue; continuous box does not repeat after cooldown / تنبيه حديث لجسم كبير دون تكرار للمربع المستمر | — |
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
