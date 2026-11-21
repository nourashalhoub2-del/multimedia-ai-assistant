import '../api/session_data_client.dart';
import '../platform/warning_haptics.dart';
import 'answer_playback_port.dart';
import 'warning_sounds.dart';

class ProactiveAlertAnnouncer {
  const ProactiveAlertAnnouncer(
    this._playback, {
    this.haptics,
    this.sounds,
    this.translateLabel,
  });

  final AnswerPlaybackPort _playback;
  final WarningHaptics? haptics;
  final WarningSoundOutput? sounds;
  final String Function(String label, String languageCode)? translateLabel;

  Future<void> announce(
    List<ProactiveAlert> alerts, {
    required bool enabled,
    required String languageCode,
    bool vibrate = true,
    bool playSounds = true,
  }) async {
    final announced = alerts.where((alert) => alert.announce).toList();
    if (!enabled || announced.isEmpty) return;
    if (playSounds && sounds != null) {
      for (final alert in announced) {
        final tone = warningToneForAlert(alert);
        if (tone != null) await sounds!.play(tone);
      }
    }
    if (vibrate && haptics != null) {
      for (final alert in announced) {
        final pattern = warningVibrationPattern(alert);
        if (pattern != null) await haptics!.vibrate(pattern);
      }
    }
    final spoken = announced
        .map((alert) => _spokenMessage(alert, languageCode))
        .whereType<String>()
        .join(' ');
    // Never cut off an answer or a text reading: the sound and vibration
    // above already warned the user, so skip the spoken words while busy.
    if (spoken.isNotEmpty && !_playback.isPlaying) {
      await _playback.speakText(spoken, languageCode: languageCode);
    }
  }

  String? _spokenMessage(ProactiveAlert alert, String languageCode) {
    if (alert.type == 'wall' && languageCode.toLowerCase().startsWith('ar')) {
      return 'حائط قريب أمامك';
    }
    if (languageCode.toLowerCase().startsWith('ar')) {
      if (alert.type == 'closed_door') {
        final uncertain =
            alert.spokenMessage?.toLowerCase().startsWith('maybe') == true;
        return uncertain ? 'ربما باب مغلق أمامك.' : 'باب مغلق أمامك.';
      }
      if (alert.type == 'new_object' && alert.value != null) {
        final label =
            translateLabel?.call(alert.value!, languageCode) ?? alert.value!;
        final uncertain =
            alert.spokenMessage?.toLowerCase().startsWith('maybe') == true;
        return uncertain ? 'ربما $label.' : '$label.';
      }
    }
    return alert.spokenMessage ?? alert.message;
  }
}
