import 'package:flutter/foundation.dart';

/// Theme chosen in Settings (mapped to Material's ThemeMode in app.dart).
enum AppThemeMode { system, light, dark }

/// Text size chosen in Settings. It multiplies the phone's own text scale,
/// so the Android font size is always respected:
/// Normal = phone scale, Large = ×1.25, Extra large = ×1.5.
enum AppTextSize {
  normal(1.0),
  large(1.25),
  extraLarge(1.5);

  const AppTextSize(this.factor);

  final double factor;
}

/// The app never enlarges text past this total scale, so layouts stay usable.
/// (A phone setting above it is left as it is.)
const double kMaxAppTextScale = 2.0;

/// Total text scale for [size] on a phone whose own text scale is [system].
double effectiveTextScale(double system, AppTextSize size) {
  if (size == AppTextSize.normal) return system;
  final scaled = system * size.factor;
  if (scaled <= kMaxAppTextScale) return scaled;
  return system > kMaxAppTextScale ? system : kMaxAppTextScale;
}

/// In-memory app preferences.
///
/// Not persisted across app restarts: `shared_preferences` is not a
/// dependency of this app (and disk persistence is guarded by
/// test/privacy_static_test.dart). Settings live for the app's lifetime.
class AppPreferences extends ChangeNotifier {
  bool _announceObjects = false;
  bool _speakAnswers = true;
  bool _automaticWarnings = true;
  bool _vibrateOnWarnings = true;
  bool _warningSounds = true;
  AppThemeMode _themeMode = AppThemeMode.system;
  bool _highContrast = false;
  AppTextSize _textSize = AppTextSize.normal;
  bool _easyMode = false;
  bool _showBoxes = true;
  final Map<String, String> _voices = {};

  bool get announceObjects => _announceObjects;
  bool get speakAnswers => _speakAnswers;
  bool get automaticWarnings => _automaticWarnings;
  bool get vibrateOnWarnings => _vibrateOnWarnings;
  bool get warningSounds => _warningSounds;
  AppThemeMode get themeMode => _themeMode;
  bool get highContrast => _highContrast;
  AppTextSize get textSize => _textSize;

  /// Easy mode: one huge Ask button, large labelled controls, everything
  /// spoken and a haptic tick on each press.
  bool get easyMode => _easyMode;

  /// Whether detection boxes are drawn over the camera image.
  bool get showBoxes => _showBoxes;

  /// Multiplier on the system text scale. Easy mode does not change it: the
  /// chosen text size always applies exactly as selected.
  double get textScaleFactor => _textSize.factor;

  void _set<T>(T current, T next, void Function() assign) {
    if (current == next) return;
    assign();
    notifyListeners();
  }

  void setAnnounceObjects(bool value) =>
      _set(_announceObjects, value, () => _announceObjects = value);

  void setSpeakAnswers(bool value) =>
      _set(_speakAnswers, value, () => _speakAnswers = value);

  void setAutomaticWarnings(bool value) =>
      _set(_automaticWarnings, value, () => _automaticWarnings = value);

  void setVibrateOnWarnings(bool value) =>
      _set(_vibrateOnWarnings, value, () => _vibrateOnWarnings = value);

  void setWarningSounds(bool value) =>
      _set(_warningSounds, value, () => _warningSounds = value);

  void setThemeMode(AppThemeMode value) =>
      _set(_themeMode, value, () => _themeMode = value);

  void setHighContrast(bool value) =>
      _set(_highContrast, value, () => _highContrast = value);

  void setTextSize(AppTextSize value) =>
      _set(_textSize, value, () => _textSize = value);

  void setEasyMode(bool value) =>
      _set(_easyMode, value, () => _easyMode = value);

  /// The TTS voice chosen for 'en' or 'ar'; null = automatic (most natural).
  String? voiceFor(String languageCode) =>
      _voices[languageCode.toLowerCase().startsWith('ar') ? 'ar' : 'en'];

  void setVoice(String languageCode, String? name) {
    final key = languageCode.toLowerCase().startsWith('ar') ? 'ar' : 'en';
    if (_voices[key] == name) return;
    if (name == null) {
      _voices.remove(key);
    } else {
      _voices[key] = name;
    }
    notifyListeners();
  }

  void setShowBoxes(bool value) =>
      _set(_showBoxes, value, () => _showBoxes = value);
}
