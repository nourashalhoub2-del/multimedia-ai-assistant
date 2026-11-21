import 'package:flutter/foundation.dart';

class AppPreferences extends ChangeNotifier {
  bool _announceObjects = false;
  bool _speakAnswers = true;
  bool _automaticWarnings = true;

  bool get announceObjects => _announceObjects;
  bool get speakAnswers => _speakAnswers;
  bool get automaticWarnings => _automaticWarnings;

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
}
