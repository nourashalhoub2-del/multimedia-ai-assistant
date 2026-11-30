import 'package:flutter/foundation.dart';

/// Theme chosen in Settings (mapped to Material's ThemeMode in app.dart).
enum AppThemeMode { system, light, dark }

/// Text size chosen in Settings. It multiplies the system text scale, so a
/// user's Android font size is always respected.
enum AppTextSize {
  normal(1.0),
  large(1.2),
  extraLarge(1.4);

  const AppTextSize(this.factor);

  final double factor;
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

  /// Effective multiplier on the system text scale (easy mode is at least Large).
  double get textScaleFactor =>
      _easyMode && _textSize == AppTextSize.normal
          ? AppTextSize.large.factor
          : _textSize.factor;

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

  void setShowBoxes(bool value) =>
      _set(_showBoxes, value, () => _showBoxes = value);
}
