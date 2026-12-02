import 'dart:async';

import 'package:flutter/foundation.dart';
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
  static DateTime? _lastWarningAt;

  @visibleForTesting
  static void resetTickGuard() => _lastWarningAt = null;

  /// A ~20 ms pulse for Easy mode button presses. The system click alone is
  /// often muted on Samsung phones; this uses the same vibrator as warnings.
  /// It never interrupts a warning pattern that started less than 1 s ago.
  static Future<void> tick() async {
    final last = _lastWarningAt;
    if (last != null && DateTime.now().difference(last) < const Duration(seconds: 1)) return;
    try {
      await channel.invokeMethod<void>('vibrate', {'pattern': 'tick'});
    } on Object {
      // No vibrator or plugin (tests): the system click remains.
    }
  }

  void cancel() => unawaited(channel.invokeMethod<void>('cancel')
      .catchError((Object error) => warningDiagnostic('vibration_cancel_failed ${error.runtimeType}')));

  @override
  Future<void> vibrate(WarningVibrationPattern pattern) async {
    _lastWarningAt = DateTime.now();
    await channel.invokeMethod<void>('vibrate', {'pattern': pattern.name});
  }
}
