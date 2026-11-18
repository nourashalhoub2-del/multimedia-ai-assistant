import 'package:wakelock_plus/wakelock_plus.dart';

/// Keeps the screen on while a live stream is active (B3: the screen timeout
/// locked the phone and ended streaming sessions mid-test).
abstract interface class ScreenWakeLock {
  Future<void> enable();

  Future<void> disable();
}

/// `wakelock_plus` (Android FLAG_KEEP_SCREEN_ON). Failures are ignored: a
/// missing wake lock must never stop or break a session.
class PluginScreenWakeLock implements ScreenWakeLock {
  const PluginScreenWakeLock();

  @override
  Future<void> enable() async {
    try {
      await WakelockPlus.enable();
    } on Object {
      // Best effort.
    }
  }

  @override
  Future<void> disable() async {
    try {
      await WakelockPlus.disable();
    } on Object {
      // Best effort.
    }
  }
}
