import 'dart:async';

import 'package:flutter/services.dart';

import '../api/session_data_client.dart';

enum WarningVibrationPattern { doorTwoShort, signOneLong, obstacleThreeShort }

WarningVibrationPattern? warningVibrationPattern(ProactiveAlert alert) =>
    switch (alert.type) {
      'closed_door' => WarningVibrationPattern.doorTwoShort,
      'sign' => WarningVibrationPattern.signOneLong,
      'new_object' => WarningVibrationPattern.obstacleThreeShort,
      _ => null,
    };

abstract interface class WarningHaptics {
  Future<void> vibrate(WarningVibrationPattern pattern);
}

class SystemWarningHaptics implements WarningHaptics {
  const SystemWarningHaptics();

  @override
  Future<void> vibrate(WarningVibrationPattern pattern) async {
    switch (pattern) {
      case WarningVibrationPattern.doorTwoShort:
        await _shortPulses(2);
      case WarningVibrationPattern.signOneLong:
        await HapticFeedback.heavyImpact();
      case WarningVibrationPattern.obstacleThreeShort:
        await _shortPulses(3);
    }
  }

  Future<void> _shortPulses(int count) async {
    for (var index = 0; index < count; index++) {
      await HapticFeedback.lightImpact();
      if (index + 1 < count) {
        await Future<void>.delayed(const Duration(milliseconds: 120));
      }
    }
  }
}
