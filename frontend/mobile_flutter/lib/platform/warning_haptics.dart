import 'dart:async';

import 'package:flutter/services.dart';

import '../api/session_data_client.dart';
import '../diagnostics/warning_diagnostics.dart';

enum WarningVibrationPattern { doorTwoShort, signOneLong, obstacleThreeShort }

WarningVibrationPattern? warningVibrationPattern(ProactiveAlert alert) =>
    switch (alert.type) {
      'closed_door' => WarningVibrationPattern.doorTwoShort,
      'sign' => WarningVibrationPattern.signOneLong,
      'new_object' => WarningVibrationPattern.obstacleThreeShort,
      'wall' => WarningVibrationPattern.obstacleThreeShort,
      'camera_blocked' => WarningVibrationPattern.obstacleThreeShort,
      'proximity' => WarningVibrationPattern.obstacleThreeShort,
      _ => null,
    };

abstract interface class WarningHaptics {
  Future<void> vibrate(WarningVibrationPattern pattern);
}

class SystemWarningHaptics implements WarningHaptics {
  static const channel = MethodChannel('viewsense/warning_haptics');

  void cancel() => unawaited(channel.invokeMethod<void>('cancel')
      .catchError((Object error) => warningDiagnostic('vibration_cancel_failed ${error.runtimeType}')));

  @override
  Future<void> vibrate(WarningVibrationPattern pattern) async {
    await channel.invokeMethod<void>('vibrate', {'pattern': pattern.name});
  }
}
