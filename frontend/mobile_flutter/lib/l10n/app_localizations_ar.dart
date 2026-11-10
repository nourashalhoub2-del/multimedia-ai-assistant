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
  String get navHome => 'الرئيسية';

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
  String get cameraTitle => 'الكاميرا';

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
  String get cameraNoCapture => 'لا يتم التقاط الصور أو الفيديو أو حفظها.';

  @override
  String get cameraNoTransfer =>
      'لا يتم رفع أي شيء أو بثه أو إرساله إلى الخادم.';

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
  String get cameraPreviewSemantics =>
      'معاينة كاميرا محلية مباشرة. لا يتم تسجيلها أو حفظها أو إرسالها.';

  @override
  String get cameraPreviewActiveTitle => 'المعاينة المحلية نشطة';

  @override
  String get cameraPreviewActiveBody =>
      'تظهر الكاميرا على هذه الشاشة فقط. مغادرة الشاشة توقفها.';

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
  String get settingsTitle => 'الإعدادات';

  @override
  String get settingsDescription => 'اللغة ومعلومات عن هذه النسخة.';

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
  String get settingsLanguageSessionOnly =>
      'يُطبّق اختيار اللغة حتى إغلاق التطبيق.';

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
  String get settingsAboutTitle => 'عن هذه النسخة';

  @override
  String get settingsBuildLabel => 'النسخة';

  @override
  String get settingsBuildValue => 'معاينة تطويرية بـ Flutter';

  @override
  String get settingsAppIdLabel => 'معرّف التطبيق';
}
