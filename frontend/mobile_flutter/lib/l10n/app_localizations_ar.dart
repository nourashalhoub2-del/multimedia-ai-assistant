// ignore: unused_import
import 'package:intl/intl.dart' as intl;

import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for Arabic (`ar`).
class AppLocalizationsAr extends AppLocalizations {
  AppLocalizationsAr([String locale = 'ar']) : super(locale);

  @override
  String get appName => 'ViewSense';

  @override
  String get appSubtitle => 'مساعد صوتي بصري';

  @override
  String get appHeaderSemantics => 'ViewSense. مساعد صوتي بصري.';

  @override
  String get appLogoSemantics => 'شعار ViewSense';

  @override
  String get navHome => 'الرئيسية';

  @override
  String get navAssist => 'المساعدة';

  @override
  String get navCamera => 'الكاميرا';

  @override
  String get navHistory => 'السجل';

  @override
  String get navSettings => 'الإعدادات';

  @override
  String get placeholderBadge => 'غير متاح بعد';

  @override
  String get homeIntro =>
      'هذه نسخة المعاينة التطويرية من ViewSense المبنية بـ Flutter. الشاشات جاهزة بينما يجري نقل ميزات المساعد.';

  @override
  String get homeAssistantTitle => 'المساعد غير متصل بعد';

  @override
  String get homeAssistantBody =>
      'طرح الأسئلة عن محيطك غير متاح في هذه النسخة. لا توجد ميزات نشطة للكاميرا أو الميكروفون أو الكلام أو الشبكة.';

  @override
  String get homeExploreTitle => 'استكشف التطبيق';

  @override
  String get homeOpenCamera => 'فتح الكاميرا';

  @override
  String get homeOpenCameraHint => 'يعرض شاشة الكاميرا';

  @override
  String get homeOpenHistory => 'فتح السجل';

  @override
  String get homeOpenHistoryHint => 'يعرض شاشة السجل';

  @override
  String get homeOpenSettings => 'فتح الإعدادات';

  @override
  String get homeOpenSettingsHint => 'يعرض شاشة الإعدادات، بما في ذلك اللغة';

  @override
  String get assistPermissions => 'أذونات الجلسة';

  @override
  String get assistCameraPermission => 'الكاميرا';

  @override
  String get assistMicrophonePermission => 'الميكروفون';

  @override
  String get assistLiveStreamPermission => 'البث المباشر';

  @override
  String get assistStart => 'بدء';

  @override
  String get cameraStartAgain => 'ابدأ من جديد';

  @override
  String get assistStop => 'إيقاف';

  @override
  String get cameraReadText => 'قراءة النص';

  @override
  String get assistMoreOptions => 'خيارات إضافية';

  @override
  String get cameraDescription =>
      'معاينة محلية فقط. تبقى وسائط الكاميرا على هذا الجهاز.';

  @override
  String get cameraConsentTitle => 'قبل استخدام الكاميرا';

  @override
  String get cameraConsentBody =>
      'اختر كل إذن بشكل منفصل. يؤدي البدء إلى إنشاء جلسة محمية مع الخادم، لكن وسائط الكاميرا تبقى على هذا الجهاز.';

  @override
  String get cameraConsentPolicyDraft =>
      'نص موافقة تطويري — إصدار السياسة 2026-11-draft.';

  @override
  String get cameraConsentCamera => 'السماح بمعاينة الكاميرا المحلية.';

  @override
  String get cameraConsentMicrophone =>
      'السماح باستخدام الميكروفون في هذه الجلسة.';

  @override
  String get cameraConsentMicrophoneUnavailable =>
      'يتم تسجيل اختيارك، لكن هذه النسخة لا تفتح الميكروفون ولا تسجله.';

  @override
  String get cameraConsentStreaming => 'السماح بالبث المباشر في هذه الجلسة.';

  @override
  String get cameraConsentStreamingUnavailable =>
      'يتم تسجيل اختيارك، لكن البث معطل ولا يتم إرسال أي وسائط.';

  @override
  String get cameraNoCapture =>
      'حفظ الصور اختياري ومعطل افتراضياً. بموافقتك، قد تُحفظ صور مختارة مع طمس الوجوه محلياً على حاسوب الخادم لمدة تصل إلى 180 ثانية. قد يفوت الطمس التلقائي بعض الوجوه؛ لا يُجرى التعرف على هويتها.';

  @override
  String get cameraNoTransfer =>
      'يُرسل فيديو الكاميرا إلى غرفة الجلسة الخاصة فقط بموافقتك على البث المباشر.';

  @override
  String get cameraNoAudio => 'لا يتم استخدام الميكروفون.';

  @override
  String get cameraConsentAcknowledge =>
      'أفهم ذلك وأريد استخدام معاينة الكاميرا المحلية.';

  @override
  String get cameraAgreeAndStart => 'الموافقة وبدء المعاينة المحلية';

  @override
  String get cameraStartingPreview => 'جارٍ بدء المعاينة المحلية…';

  @override
  String get cameraStopPreview => 'إيقاف المعاينة وسحب الموافقة';

  @override
  String get cameraStopLiveStream => 'إيقاف البث المباشر وسحب الموافقة';

  @override
  String get cameraPreviewSemantics =>
      'معاينة كاميرا محلية مباشرة. لا يتم تسجيلها أو حفظها أو إرسالها.';

  @override
  String get cameraPreviewActiveTitle => 'المعاينة المحلية نشطة';

  @override
  String get cameraPreviewActiveBody =>
      'تبقى الكاميرا على هذا الجهاز. تتوقف عندما تضغط إيقاف أو تغادر التطبيق.';

  @override
  String get cameraLiveStreamActive => 'بث مباشر';

  @override
  String get cameraLiveStreamActiveTitle => 'البث المباشر نشط';

  @override
  String get cameraLiveStreamActiveBody =>
      'يُنشر الفيديو في غرفة الجلسة المحمية حتى تضغط إيقاف أو تغادر التطبيق أو تنتهي الجلسة.';

  @override
  String get cameraCouldNotStart => 'تعذر تشغيل الكاميرا';

  @override
  String get cameraPermissionDenied =>
      'تم رفض الوصول إلى الكاميرا. يمكنك مراجعة الموافقة والمحاولة مجددًا.';

  @override
  String get cameraPermissionRestricted =>
      'الوصول إلى الكاميرا مقيّد على هذا الجهاز.';

  @override
  String get cameraUnavailable =>
      'لم يتم العثور على كاميرا متاحة على هذا الجهاز.';

  @override
  String get cameraStartError => 'تعذر فتح الكاميرا. أوقفها وحاول مجددًا.';

  @override
  String get sessionNotConfigured =>
      'عنوان الخادم غير مهيأ. شغّل نسخة التطوير مع VIEWSENSE_API_BASE_URL.';

  @override
  String get sessionExpired =>
      'لم تعد هذه الجلسة مصرحًا بها. راجع الموافقة وابدأ جلسة جديدة.';

  @override
  String get sessionForbidden =>
      'لا تسمح بيانات الاعتماد هذه بتنفيذ الإجراء. راجع الموافقة وابدأ مجددًا.';

  @override
  String get sessionRateLimited =>
      'عدد محاولات الجلسة كبير جدًا. انتظر قبل المحاولة مجددًا.';

  @override
  String sessionRateLimitedSeconds(int seconds) {
    return 'عدد محاولات الجلسة كبير جدًا. حاول مجددًا بعد نحو $seconds ثانية.';
  }

  @override
  String get sessionCapacityReached =>
      'الخدمة مشغولة ولا يمكنها بدء جلسة أخرى. حاول لاحقًا.';

  @override
  String get sessionUnavailable =>
      'خدمة الجلسة المحمية غير متاحة. تحقق من الاتصال وحاول مجددًا.';

  @override
  String get sessionInvalidResponse =>
      'أعادت خدمة الجلسة استجابة غير متوقعة. لا تبدأ الكاميرا.';

  @override
  String get historyTitle => 'السجل';

  @override
  String get historyPlaceholderTitle => 'السجل غير متصل بعد';

  @override
  String get historyPlaceholderBody =>
      'لا توجد جلسات أو أسئلة أو إجابات متاحة في هذه الشاشة.';

  @override
  String get historyNoActiveSessionBody =>
      'ابدأ جلسة من المساعدة لعرض النشاط الأخير.';

  @override
  String historyActiveSessionLabel(String sessionId) {
    return 'الجلسة النشطة $sessionId';
  }

  @override
  String get historyRefresh => 'تحديث من الخادم';

  @override
  String get historyAskTitle => 'اطرح سؤالًا نصيًا';

  @override
  String get historyAskFieldLabel => 'السؤال';

  @override
  String get historyAskSubmit => 'إرسال السؤال';

  @override
  String get historyLatestAnswer => 'أحدث إجابة';

  @override
  String historyUncertaintyLabel(String level) {
    return 'عدم اليقين: $level';
  }

  @override
  String historyFramesSection(int count) {
    return 'أدلة الإطارات ($count)';
  }

  @override
  String get historyFramesEmpty => 'لا توجد بيانات إطارات بعد.';

  @override
  String get historyObjectsNone => 'لا أشياء مدرجة';

  @override
  String get historyTextNone => 'لا نص مدرج';

  @override
  String historyAnswersSection(int count) {
    return 'إجابات سابقة ($count)';
  }

  @override
  String get historyAnswersEmpty => 'لم تُجب أي أسئلة بعد.';

  @override
  String get historyErrorUnauthorized =>
      'رُفضت بيانات اعتماد الجلسة. أوقف جلسة الكاميرا وابدأ من جديد.';

  @override
  String get historyErrorForbidden =>
      'لا يمكن لهذه البيانات الوصول إلى بيانات تلك الجلسة.';

  @override
  String get historyErrorMismatch => 'أعاد الخادم بيانات لجلسة مختلفة.';

  @override
  String get historyErrorNotFound => 'لم يتم العثور على تلك الجلسة أو المورد.';

  @override
  String get historyErrorValidation =>
      'رُفض السؤال أو الطلب. تحقق من النص واللغة.';

  @override
  String get voiceAskTitle => 'اسأل بصوتك';

  @override
  String get voicePlaybackConsent => 'تشغيل الصوت للإجابة عند إرجاعه من الخادم';

  @override
  String get voiceRecordStart => 'بدء التسجيل';

  @override
  String get voiceRecordStop => 'إيقاف وإرسال';

  @override
  String get voiceRecordCancel => 'إلغاء التسجيل';

  @override
  String get voiceStatusIdle => 'جاهز للتسجيل عند تفعيل موافقة الميكروفون.';

  @override
  String get voiceStatusRecording => 'جارٍ الاستماع…';

  @override
  String get voiceStatusUploading => 'جارٍ التفكير…';

  @override
  String get voiceStatusSuccess => 'اكتمل السؤال الصوتي.';

  @override
  String get voiceStatusConsentRequired =>
      'فعّل موافقة الميكروفون من تبويب الكاميرا قبل التسجيل.';

  @override
  String get voiceStatusPermissionDenied =>
      'رُفض إذن الميكروفون على هذا الجهاز.';

  @override
  String get voiceStatusUnavailable =>
      'الأسئلة الصوتية غير متاحة. تحقق من إعداد الخادم والشبكة.';

  @override
  String voiceStatusError(String detail) {
    return 'فشل السؤال الصوتي ($detail).';
  }

  @override
  String get voiceTranscriptLabel => 'سألت:';

  @override
  String get voiceSpeechRecognitionNotConfigured =>
      'التعرّف على الكلام غير مُعدّ في الخادم.';

  @override
  String voiceSpeechRecognitionUnavailable(String reason) {
    return 'التعرّف على الكلام غير متاح: $reason.';
  }

  @override
  String get voiceHoldToAsk => 'اضغط مطولاً للسؤال';

  @override
  String get voiceHoldToAskHint =>
      'اضغط مطولاً أثناء الكلام ثم ارفع إصبعك للإرسال. انقر مرتين للبدء أو الإيقاف باستخدام TalkBack.';

  @override
  String get voiceAnswerModelNotConfigured =>
      'نموذج الإجابة غير مُعدّ. اختر local_smol لهذا الاختبار.';

  @override
  String get voiceQuestionsNotEnabled =>
      'الأسئلة الصوتية غير مفعّلة في الخادم.';

  @override
  String voiceSpeechUnavailable(String reason) {
    return 'الصوت غير متاح ($reason). يظل نص الإجابة ظاهرًا.';
  }

  @override
  String get voiceDeviceTtsUnavailable =>
      'صوت الهاتف غير متاح. يظل نص الإجابة ظاهرًا.';

  @override
  String get voiceArabicVoiceMissing =>
      'لا يوجد صوت عربي مثبت على الهاتف. ثبّت صوتًا عربيًا من إعدادات تحويل النص إلى كلام في أندرويد. يظل نص الإجابة ظاهرًا.';

  @override
  String get settingsTitle => 'الإعدادات';

  @override
  String get settingsLanguageTitle => 'اللغة';

  @override
  String get settingsLanguageDescription => 'اختر لغة واجهة ViewSense.';

  @override
  String get settingsLanguageEnglish => 'English';

  @override
  String get settingsLanguageArabic => 'العربية';

  @override
  String get settingsLanguageEnglishSemantics => 'اللغة الإنجليزية';

  @override
  String get settingsLanguageArabicSemantics => 'اللغة العربية';

  @override
  String get settingsSpeakAnswers => 'نطق الإجابات';

  @override
  String get settingsAutomaticWarnings => 'تحذيرات تلقائية';

  @override
  String get settingsVibrateWarnings => 'الاهتزاز عند التحذيرات';

  @override
  String get settingsWarningSounds => 'أصوات التحذير';

  @override
  String get automaticWarningTitle => 'تحذير';

  @override
  String get automaticInformationTitle => 'معلومة';

  @override
  String get settingsAdvancedTitle => 'متقدم / حالة الخادم';

  @override
  String get settingsPrivacyTitle => 'الخصوصية والموافقة';

  @override
  String get settingsConnectionTitle => 'ميزات الخادم';

  @override
  String get settingsConnectionBody =>
      'تحقق من ميزات المساعد التي يستطيع الخادم تقديمها الآن.';

  @override
  String get settingsConnectionCheck => 'فحص الاتصال';

  @override
  String get settingsConnectionChecking => 'جارٍ فحص الخادم…';

  @override
  String get settingsConnectionReachable => 'الخادم متاح.';

  @override
  String get settingsConnectionNotConfigured =>
      'لم يُضبط عنوان الخادم في هذه النسخة.';

  @override
  String get settingsConnectionUnavailable =>
      'تعذر الوصول إلى الخادم. تأكد من أن الهاتف والحاسوب على الشبكة نفسها.';

  @override
  String get settingsConnectionInvalid => 'أرسل الخادم استجابة غير متوقعة.';

  @override
  String get capabilityObjectDetection => 'التعرف على الأشياء';

  @override
  String get capabilityTextReading => 'قراءة النصوص';

  @override
  String get capabilityVoice => 'الأسئلة الصوتية';

  @override
  String get capabilityLiveStream => 'البث المباشر';

  @override
  String get capabilityReady => 'جاهز';

  @override
  String get capabilityNotLoaded => 'مُعَدّ، لم يُحمَّل بعد';

  @override
  String get capabilityNotConfigured => 'غير مُعَدّ';

  @override
  String get capabilityUnavailable => 'غير متاح';

  @override
  String get capabilityOn => 'مفعّل';

  @override
  String get capabilityOff => 'متوقف';

  @override
  String get capabilityNote =>
      '«جاهز» يعني أن الميزة مثبتة، ولا يعني أنه تم التحقق من دقتها.';

  @override
  String get capabilityAnswerLanguagesTitle => 'لغات الإجابة';

  @override
  String get capabilityAnswerLanguagesBody =>
      'لغات إجابة الخادم وما إذا كان مسار كل لغة معتمدًا.';

  @override
  String capabilityAnswerLanguageRow(String language, String status) {
    return '$language: $status';
  }

  @override
  String get capabilityAnswerCertified => 'معتمد للإجابات المبنية على الأدلة';

  @override
  String get capabilityAnswerNotCertified => 'غير معتمد للإجابات';

  @override
  String get capabilityAnswerDraftNotBenchmarked =>
      'مسار تجريبي فقط — دون معايير قياس';

  @override
  String get capabilityAnswerCertificationUnknown => 'حالة الاعتماد غير معروفة';

  @override
  String get capabilityUiLanguageNote =>
      'لغة واجهة التطبيق منفصلة عن اعتماد لغة الإجابة.';

  @override
  String get capabilityPiperArabicTitle => 'الإخراج الصوتي بالعربية (Piper)';

  @override
  String get capabilityPiperArabicBody => 'منفصل عن اعتماد الإجابات بالعربية.';

  @override
  String get historyAnswerLanguageNotCertified =>
      'الإجابات بالعربية غير معتمدة على هذا الخادم. غيّر لغة التطبيق إلى الإنجليزية للأسئلة، أو راجع ميزات الخادم في الإعدادات.';

  @override
  String get historyErrorUnsupportedLanguage =>
      'لغة الإجابة هذه غير معتمدة أو غير مدعومة من الخادم.';

  @override
  String get settingsAboutTitle => 'عن هذه النسخة';

  @override
  String get settingsBuildLabel => 'النسخة';

  @override
  String get settingsBuildValue => 'معاينة تطويرية بـ Flutter';

  @override
  String get settingsAppIdLabel => 'معرّف التطبيق';

  @override
  String get connectionLiveStreamActive =>
      'البث المباشر متصل. يُرسل الفيديو حتى تضغط إيقاف أو تغادر التطبيق.';

  @override
  String get connectionLiveStreamReconnecting => 'إعادة اتصال البث المباشر…';

  @override
  String get connectionLiveStreamError =>
      'البث المباشر غير متصل. لا يتم إرسال وسائط.';

  @override
  String connectionApiDegraded(int count) {
    return 'مشكلة في الشبكة. $count سؤال(اً) بانتظار الإرسال.';
  }

  @override
  String get historyQuestionQueued =>
      'تم حفظ السؤال. سيُرسل عند استعادة الاتصال (لم يُسلَّم بعد).';

  @override
  String get shareDashboardButton => 'مشاركة مع لوحة المتابعة';

  @override
  String get shareDashboardButtonHint =>
      'ينشئ بيانات اعتماد للعرض فقط ليتمكن المساعد من متابعة هذه الجلسة على لوحة المتابعة.';

  @override
  String get shareDashboardCreating => 'جارٍ إنشاء صلاحية العرض…';

  @override
  String get shareDialogTitle => 'صلاحية العرض على لوحة المتابعة';

  @override
  String get shareDialogWarning =>
      'يمكن لأي شخص يملك بيانات الاعتماد هذه مشاهدة الجلسة المباشرة حتى انتهاء صلاحيتها. شاركها فقط مع شخص تثق به.';

  @override
  String get shareScanQr => 'امسح رمز QR في لوحة المتابعة لملء الحقلين.';

  @override
  String get shareSessionIdLabel => 'معرّف الجلسة';

  @override
  String get shareCredentialLabel => 'بيانات اعتماد العرض';

  @override
  String shareExpiresAt(String dateTime) {
    return 'تنتهي في $dateTime';
  }

  @override
  String get shareCopy => 'نسخ';

  @override
  String get shareCopied => 'تم النسخ';

  @override
  String get shareCopySessionId => 'نسخ معرّف الجلسة';

  @override
  String get shareCopyCredential => 'نسخ بيانات اعتماد العرض';

  @override
  String get shareClose => 'إغلاق';

  @override
  String get shareErrorTitle => 'تعذّرت المشاركة مع لوحة المتابعة';

  @override
  String get shareErrorLimit =>
      'وصلت هذه الجلسة إلى الحد الأقصى لعدد مشاهدي لوحة المتابعة.';

  @override
  String get shareErrorExpired =>
      'انتهت صلاحية هذه الجلسة. أوقف الكاميرا وابدأ من جديد.';

  @override
  String get shareErrorForbidden =>
      'لا تسمح هذه الجلسة بإنشاء مشاهدين للوحة المتابعة.';

  @override
  String get shareErrorRateLimited =>
      'طلبات كثيرة جدًا. حاول مرة أخرى بعد قليل.';

  @override
  String get shareErrorUnavailable =>
      'تعذّر الوصول إلى الخادم. تحقّق من الاتصال وحاول مرة أخرى.';

  @override
  String get cameraDescriptionStreaming =>
      'معاينة محلية، أو بث مباشر لشخص تشاركه معه عندما تسمح بذلك.';

  @override
  String get cameraConsentBodyStreaming =>
      'اختر كل إذن على حدة. يؤدي البدء إلى إنشاء جلسة محمية على الخادم. عند تفعيل البث المباشر، يُرسل فيديو الكاميرا إلى الغرفة الخاصة بهذه الجلسة.';

  @override
  String get cameraConsentStreamingAvailable =>
      'يُرسل الفيديو مباشرة إلى الغرفة الخاصة بهذه الجلسة حتى تضغط إيقاف أو تغادر التطبيق.';

  @override
  String get cameraConsentMicrophoneStreaming =>
      'يُستخدم فقط عند تفعيل البث المباشر: يُرسل صوت الميكروفون حينها إلى غرفة الجلسة.';

  @override
  String get cameraStreamingTransfer =>
      'يُرسل الفيديو المباشر إلى غرفة الجلسة المحمية. لا تُحفظ صور ثابتة مختارة إلا بموافقة منفصلة على حفظ الصور.';

  @override
  String get cameraStreamingAudio => 'صوت الميكروفون مُضمَّن في البث المباشر.';

  @override
  String get cameraAgreeAndStartStream => 'أوافق وابدأ البث المباشر';

  @override
  String get cameraStreamConnectErrorTitle => 'تعذّر بدء البث المباشر';

  @override
  String get cameraStreamConnectError =>
      'تعذّر الاتصال بخادم البث المباشر. تأكّد من أن الهاتف والخادم على شبكة Wi-Fi نفسها، ثم حاول مرة أخرى.';

  @override
  String get cameraOperatorMessageTitle => 'رسالة من المساعد';

  @override
  String cameraDetectedObjects(String objects) {
    return 'العناصر المكتشفة: $objects';
  }

  @override
  String get cameraAnnounceObjects => 'الإعلان عن العناصر';

  @override
  String get cameraAnnounceObjectsHint => 'نطق أسماء العناصر المكتشفة حديثاً.';

  @override
  String cameraAnnounceObjectsMessage(String objects) {
    return 'يمكنني رؤية: $objects';
  }

  @override
  String cameraAnnounceTextMessage(String text) {
    return 'النص: $text';
  }

  @override
  String get helpTitle => 'كيفية استخدام ViewSense';

  @override
  String get helpButton => 'كيفية الاستخدام';

  @override
  String get helpButtonHint =>
      'يفتح إرشادات مرحلية للمساعدة والتحذيرات والسجل والمشاركة.';

  @override
  String get helpStepConnect =>
      'في الإعدادات، تحقق من الاتصال بالخادم قبل البدء.';

  @override
  String get helpStepCamera =>
      'في المساعدة، اسمح باستخدام الكاميرا ثم اضغط بدء.';

  @override
  String get helpStepVoice =>
      'اضغط مطولاً على زر الميكروفون أثناء السؤال، ثم ارفع إصبعك.';

  @override
  String get helpStepRead => 'اضغط قراءة النص لسماع النص الذي تكتشفه الكاميرا.';

  @override
  String get helpStepWarnings =>
      'التنبيه الأحمر (صوت واهتزاز) هو فقط للحائط أو الباب المغلق أو لشيء يلامس الكاميرا. إذا وصل تنبيه أثناء الإجابة، يهتز الهاتف فوراً ويُنطق التنبيه بعد الإجابة.';

  @override
  String get helpStepLanguage =>
      'بدّل بين العربية والإنجليزية في الإعدادات؛ يتبع التخطيط اللغة المختارة.';

  @override
  String get helpStepHistory =>
      'افتح السجل لمراجعة أسئلة الجلسة وإجاباتها وتحذيراتها.';

  @override
  String get helpStepShare =>
      'استخدم المشاركة مع لوحة المتابعة لعرض رمز QR وبيانات المشاهد لشخص تثق به.';

  @override
  String helpStepSemantics(int number, String text) {
    return 'الخطوة $number: $text';
  }

  @override
  String get assistStartHint =>
      'يشغّل الكاميرا. في المرة الأولى تختار الأذونات.';

  @override
  String get assistStopHint => 'يوقف الكاميرا وينهي هذه الجلسة.';

  @override
  String get cameraReadTextHint =>
      'يقرأ كل النص الذي تراه الكاميرا بصوت مسموع.';

  @override
  String get settingsSpeakAnswersHint =>
      'يقرأ الإجابات بصوت مسموع بعد الأسئلة الصوتية.';

  @override
  String get settingsAutomaticWarningsHint =>
      'يعلن عن التحذيرات المهمة الجديدة أثناء الجلسة.';

  @override
  String get settingsVibrateWarningsHint =>
      'يهتز بنمط مختلف لكل نوع من التحذيرات.';

  @override
  String get settingsWarningSoundsHint =>
      'يشغل صوتاً قصيراً لتحذيرات الباب والحائط وغيرها.';

  @override
  String get settingsConnectionCheckHint =>
      'يتحقق من ميزات الخادم المتاحة الآن.';

  @override
  String get settingsLanguageEnglishHint =>
      'يغير الواجهة والأسئلة إلى الإنجليزية.';

  @override
  String get settingsLanguageArabicHint => 'يغير الواجهة والأسئلة إلى العربية.';

  @override
  String get historyEmptyTitle => 'لا يوجد نشاط بعد';

  @override
  String get historyEmptyBody =>
      'ابدأ الكاميرا في المساعدة. ستظهر أسئلتك وإجاباتك وتحذيراتك هنا.';

  @override
  String get historyOpenAssist => 'الذهاب إلى المساعدة';

  @override
  String get historyOpenAssistHint => 'يفتح المساعدة لبدء الكاميرا.';

  @override
  String get historyClear => 'مسح';

  @override
  String get historyClearHint => 'يزيل نشاط آخر جلسة من هذا الجهاز.';

  @override
  String historyWarningsSection(int count) {
    return 'التحذيرات ($count)';
  }

  @override
  String get historyWarningsEmpty => 'لا توجد تحذيرات في هذه الجلسة.';

  @override
  String get historyRefreshHint => 'يحمل أحدث الأسئلة والإجابات والتحذيرات.';

  @override
  String get historyLastSessionLabel => 'نشاط آخر جلسة';

  @override
  String historyQuestionLabel(String text) {
    return 'السؤال: $text';
  }

  @override
  String historyAnswerLabel(String text) {
    return 'الإجابة: $text';
  }

  @override
  String get imageStorageConsent => 'حفظ صور مختارة (اختياري)';

  @override
  String get imageStorageExplanation =>
      'تُحفظ صور مختارة محلياً على حاسوب الخادم لمدة تصل إلى 180 ثانية. تُطمس الوجوه المكتشفة. لا يُجرى التعرف على هوية الوجوه. قد يفوت الطمس التلقائي بعض الوجوه. أوقف هذا الخيار أثناء الجلسة لحذف الصور المحفوظة.';

  @override
  String get imageStorageUnavailable =>
      'حفظ الصور غير متاح أو معطل على هذا الخادم. يمكنك متابعة استخدام الكاميرا.';

  @override
  String get imageStorageUpdateFailed =>
      'تعذر تحديث الموافقة على حفظ الصور. يبقى خيارك السابق سارياً. حاول مجدداً.';

  @override
  String get imageStorageRevoked =>
      'سُحبت الموافقة على حفظ الصور وحُذفت الصور المحفوظة.';

  @override
  String get settingsTestWarning => 'تنبيه تجريبي';

  @override
  String get settingsTestWarningFailed => 'تعذر تشغيل التنبيه التجريبي.';

  @override
  String get startLine => 'وجّه الكاميرا واسأل عمّا أمامك.';

  @override
  String get startEasyModeHint =>
      'زر سؤال كبير جداً، وأزرار كبيرة، وكل شيء يُقرأ بصوت عالٍ.';

  @override
  String get consentSheetIntro =>
      'اختر ما يمكن لـ ViewSense استخدامه. يمكنك تغيير ذلك لاحقاً من الإعدادات، الخصوصية.';

  @override
  String get consentSheetStart => 'السماح والبدء';

  @override
  String get consentSheetStartHint => 'يحفظ هذه الخيارات ويشغّل الكاميرا.';

  @override
  String get consentSheetCancel => 'ليس الآن';

  @override
  String get statusConnecting => 'جارٍ الاتصال…';

  @override
  String get statusNotConnected => 'غير متصل';

  @override
  String get describeButton => 'وصف';

  @override
  String get describeHint =>
      'يصف المشهد في إجابة واحدة: الأشياء والنص والألوان.';

  @override
  String get describeQuestion => 'صف ما أمامي.';

  @override
  String get describeTitle => 'وصف المشهد';

  @override
  String get describeWorking => 'جارٍ الوصف…';

  @override
  String get describeFailed => 'لا أستطيع وصف المشهد الآن. حاول مرة أخرى.';

  @override
  String get readTextPending =>
      'لم أتمكن من قراءة النص هذه المرة. ثبّت الكاميرا وحاول مرة أخرى.';

  @override
  String get readTextNone => 'لا أرى أي نص.';

  @override
  String get describeNeedsStream =>
      'يحتاج الوصف إلى البث المباشر. فعّل البث المباشر من الإعدادات، الخصوصية، ثم اضغط ابدأ مرة أخرى.';

  @override
  String describeOneColour(String colour) {
    return 'اللون الرئيسي: $colour.';
  }

  @override
  String describeTwoColours(String primary, String secondary) {
    return 'الألوان الرئيسية: $primary و$secondary.';
  }

  @override
  String get colourBlack => 'أسود';

  @override
  String get colourWhite => 'أبيض';

  @override
  String get colourGrey => 'رمادي';

  @override
  String get colourBrown => 'بني';

  @override
  String get colourPink => 'وردي';

  @override
  String get colourRed => 'أحمر';

  @override
  String get colourOrange => 'برتقالي';

  @override
  String get colourYellow => 'أصفر';

  @override
  String get colourGreen => 'أخضر';

  @override
  String get colourBlue => 'أزرق';

  @override
  String get colourPurple => 'بنفسجي';

  @override
  String get answerRepeat => 'إعادة';

  @override
  String get answerRepeatHint => 'يقرأ الإجابة مرة أخرى.';

  @override
  String get answerClose => 'إغلاق';

  @override
  String get answerCloseHint => 'يخفي الإجابة. يمكنك أيضاً سحبها للأسفل.';

  @override
  String get easyModeTitle => 'الوضع السهل';

  @override
  String get settingsDisplayTitle => 'العرض وسهولة الاستخدام';

  @override
  String get settingsThemeTitle => 'المظهر';

  @override
  String get themeSystem => 'حسب النظام';

  @override
  String get themeLight => 'فاتح';

  @override
  String get themeDark => 'داكن';

  @override
  String get settingsHighContrast => 'تباين عالٍ';

  @override
  String get settingsHighContrastHint => 'ألوان وحدود أقوى.';

  @override
  String get settingsTextSize => 'حجم النص';

  @override
  String get textSizeNormal => 'عادي (إعداد الهاتف)';

  @override
  String get textSizeLarge => 'كبير (125%)';

  @override
  String get textSizeExtraLarge => 'كبير جداً (150%)';

  @override
  String get settingsShowBoxes => 'إظهار المربعات';

  @override
  String get settingsShowBoxesHint =>
      'يرسم مربعات رفيعة حول الأشياء المكتشفة على صورة الكاميرا.';

  @override
  String get settingsSpeechTitle => 'الكلام';

  @override
  String get settingsWarningsTitle => 'التنبيهات';

  @override
  String get settingsPrivacyApplyNext =>
      'تُطبَّق تغييرات الميكروفون والبث المباشر عند الضغط على ابدأ في المرة القادمة.';

  @override
  String get settingsReviewPermissions => 'اسألني مرة أخرى عند البدء القادم';

  @override
  String get settingsReviewPermissionsHint =>
      'يعرض نافذة الأذونات عند الضغط على ابدأ في المرة القادمة.';

  @override
  String get settingsSessionLabel => 'أذونات الجلسة';

  @override
  String get settingsConnectionSection => 'الاتصال';

  @override
  String get settingsHelpTitle => 'الإرشادات';

  @override
  String get settingsKeptInMemory => 'تُحفظ هذه الإعدادات حتى إغلاق التطبيق.';

  @override
  String get shareNeedsSession =>
      'ابدأ جلسة في المساعدة لمشاركتها مع لوحة المتابعة.';

  @override
  String get helpStepDescribe =>
      'اضغط وصف لتسمع وصفاً كاملاً لما تراه الكاميرا: الأشياء والنص والألوان.';

  @override
  String get helpStepEasyMode =>
      'فعّل الوضع السهل من شاشة البدء أو من الإعدادات لزر سؤال كبير جداً وأزرار أكبر.';

  @override
  String get textSizePreview => 'معاينة: هكذا يظهر النص في ViewSense.';

  @override
  String get textSizePreviewLabel => 'معاينة حجم النص';

  @override
  String get settingsMoreTitle => 'إعدادات إضافية';

  @override
  String get settingsMoreDisplayTitle => 'الشاشة والكلام';

  @override
  String get settingsWarningOptionsTitle => 'خيارات التنبيهات';

  @override
  String get settingsVoiceTitle => 'الصوت';

  @override
  String get settingsVoiceHint => 'اختر الصوت الأوضح لك.';

  @override
  String get settingsVoiceAutomatic => 'تلقائي (الأكثر طبيعية)';

  @override
  String get settingsVoiceTest => 'تجربة الصوت';

  @override
  String get settingsVoiceNone => 'لم يُعثر على أصوات في هذا الهاتف.';

  @override
  String get helpEasyTitle => 'الوضع السهل';

  @override
  String get helpEasyText =>
      'اضغط مطولاً على الزر الكبير واسأل. ارفع إصبعك لتسمع الإجابة. اضغط قراءة النص لقراءة اللافتات. اضغط إيقاف للإنهاء.';
}
