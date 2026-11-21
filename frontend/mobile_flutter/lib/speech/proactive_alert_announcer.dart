import '../api/session_data_client.dart';
import '../platform/warning_haptics.dart';
import 'answer_playback_port.dart';

class ProactiveAlertAnnouncer {
  const ProactiveAlertAnnouncer(this._playback, {this.haptics});

  final AnswerPlaybackPort _playback;
  final WarningHaptics? haptics;

  Future<void> announce(
    List<ProactiveAlert> alerts, {
    required bool enabled,
    required String languageCode,
    bool vibrate = true,
  }) async {
    if (!enabled || alerts.isEmpty) return;
    if (vibrate && haptics != null) {
      for (final alert in alerts) {
        final pattern = warningVibrationPattern(alert);
        if (pattern != null) await haptics!.vibrate(pattern);
      }
    }
    await _playback.speakText(
      alerts.map((alert) => alert.message).join('. '),
      languageCode: languageCode,
    );
  }
}
