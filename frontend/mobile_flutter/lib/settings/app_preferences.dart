import 'package:flutter/foundation.dart';

class AppPreferences extends ChangeNotifier {
  bool _announceObjects = false;
  bool _speakAnswers = true;
  bool _automaticWarnings = true;
  bool _vibrateOnWarnings = true;

  bool get announceObjects => _announceObjects;
  bool get speakAnswers => _speakAnswers;
  bool get automaticWarnings => _automaticWarnings;
  bool get vibrateOnWarnings => _vibrateOnWarnings;

  void setAnnounceObjects(bool value) {
    if (_announceObjects == value) return;
    _announceObjects = value;
    notifyListeners();
  }

  void setSpeakAnswers(bool value) {
    if (_speakAnswers == value) return;
    _speakAnswers = value;
    notifyListeners();
  }

  void setAutomaticWarnings(bool value) {
    if (_automaticWarnings == value) return;
    _automaticWarnings = value;
    notifyListeners();
  }

  void setVibrateOnWarnings(bool value) {
    if (_vibrateOnWarnings == value) return;
    _vibrateOnWarnings = value;
    notifyListeners();
  }
}
