import '../api/session_data_client.dart';
import 'answer_playback_port.dart';

class ProactiveAlertAnnouncer {
  const ProactiveAlertAnnouncer(this._playback);

  final AnswerPlaybackPort _playback;

  Future<void> announce(
    List<ProactiveAlert> alerts, {
    required bool enabled,
    required String languageCode,
  }) async {
    final spoken = alerts.where((alert) => alert.announce).toList();
    if (!enabled || spoken.isEmpty) return;
    await _playback.speakText(
      spoken.map((alert) => alert.message).join('. '),
      languageCode: languageCode,
    );
  }
}
