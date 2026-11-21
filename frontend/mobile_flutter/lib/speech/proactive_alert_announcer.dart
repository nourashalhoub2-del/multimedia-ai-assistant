import '../api/session_data_client.dart';
import '../platform/warning_haptics.dart';
import 'answer_playback_port.dart';
import 'warning_sounds.dart';

class ProactiveAlertAnnouncer {
  const ProactiveAlertAnnouncer(this._playback, {this.haptics, this.sounds});

  final AnswerPlaybackPort _playback;
  final WarningHaptics? haptics;
  final WarningSoundOutput? sounds;

  Future<void> announce(
    List<ProactiveAlert> alerts, {
    required bool enabled,
    required String languageCode,
    bool vibrate = true,
    bool playSounds = true,
  }) async {
    if (!enabled || alerts.isEmpty) return;
    if (playSounds && sounds != null) {
      for (final alert in alerts) {
        final tone = warningToneForAlert(alert);
        if (tone != null) await sounds!.play(tone);
      }
    }
    if (vibrate && haptics != null) {
      for (final alert in alerts) {
        final pattern = warningVibrationPattern(alert);
        if (pattern != null) await haptics!.vibrate(pattern);
      }
    }
    final spoken = alerts
        .map((alert) => _spokenMessage(alert, languageCode))
        .whereType<String>()
        .join(' ');
    if (spoken.isNotEmpty) {
      await _playback.speakText(spoken, languageCode: languageCode);
    }
  }

  String? _spokenMessage(ProactiveAlert alert, String languageCode) {
    if (alert.type == 'wall' && languageCode.toLowerCase().startsWith('ar')) {
      return 'حائط قريب أمامك';
    }
    return alert.spokenMessage;
  }
}
