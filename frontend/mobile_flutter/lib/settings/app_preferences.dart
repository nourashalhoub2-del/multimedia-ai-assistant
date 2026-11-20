import 'package:flutter/foundation.dart';

class AppPreferences extends ChangeNotifier {
  bool _announceObjects = false;
  bool _speakAnswers = true;

  bool get announceObjects => _announceObjects;
  bool get speakAnswers => _speakAnswers;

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
}
