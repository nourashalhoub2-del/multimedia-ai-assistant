import '../api/session_data_client.dart';
import '../platform/warning_haptics.dart';
import 'answer_playback_port.dart';
import 'warning_sounds.dart';
import '../diagnostics/warning_diagnostics.dart';

bool freshProactiveAlert(ProactiveAlert alert, DateTime now) {
  if (alert.type != 'proximity') return true;
  if (alert.validUntil != null) return now.toUtc().isBefore(alert.validUntil!);
  final age = now.toUtc().difference((alert.capturedAt ?? alert.timestamp).toUtc());
  return !age.isNegative && age <= const Duration(seconds: 5);
}

class ProactiveAlertAnnouncer {
  ProactiveAlertAnnouncer(
    this._playback, {
    this.haptics,
    this.sounds,
    this.translateLabel,
    DateTime Function()? clock,
    this.audioBusy,
    this.speechTimeout = const Duration(seconds: 95),
  }) : _clock = clock ?? DateTime.now;

  final AnswerPlaybackPort _playback;
  final WarningHaptics? haptics;
  final WarningSoundOutput? sounds;
  final String Function(String label, String languageCode)? translateLabel;
  final DateTime Function() _clock;
  final bool Function()? audioBusy;
  final Duration speechTimeout;
  final Set<String> _seen = {};
  int _generation = 0;
  bool _announcing = false;

  bool get isAnnouncing => _announcing;

  Future<void> testWarning(String languageCode) => announce([
    ProactiveAlert(sequence: 0, type: 'closed_door', value: 'test_warning',
      message: 'Test warning', spokenMessage: 'Test warning', timestamp: _clock(), announce: true),
  ], enabled: true, languageCode: languageCode);

  void cancel() {
    _generation++;
    _announcing = false;
    _seen.clear();
  }

  Future<void> announce(
    List<ProactiveAlert> alerts, {
    required bool enabled,
    required String languageCode,
    bool vibrate = true,
    bool playSounds = true,
    bool Function()? shouldContinue,
  }) async {
    if (!enabled || _announcing) {
      warningDiagnostic('suppressed ${!enabled ? 'disabled' : 'dispatch_busy'}');
      return;
    }
    final generation = _generation;
    bool active() =>
        generation == _generation && (shouldContinue?.call() ?? true);
    bool busy() => _playback.isPlaying || (audioBusy?.call() ?? false);
    final announced = alerts.where((alert) {
      if (!alert.announce) {
        warningDiagnostic('dispatch suppressed not_announceable type=${alert.type}');
        return false;
      }
      if (alert.type == 'proximity') {
        if (!freshProactiveAlert(alert, _clock())) {
          warningDiagnostic('suppressed stale_or_future'); return false;
        }
        if (!_seen.add('${alert.type}:${alert.sequence}')) {
          warningDiagnostic('suppressed duplicate'); return false;
        }
        if (_seen.length > 128) _seen.remove(_seen.first);
      }
      return true;
    }).toList();
    if (announced.isEmpty || !active()) {
      warningDiagnostic('dispatch suppressed empty_or_cancelled');
      return;
    }
    _announcing = true;
    try {
      // Deliver vibration independently: a failed/hung audio player must never
      // prevent the other warning channel from running.
      if (vibrate && haptics != null) {
        for (final alert in announced) {
          if (!active()) return;
          if (alert.severity == 'information') continue;
          final pattern = warningVibrationPattern(alert);
          if (pattern != null) {
            try {
              await haptics!.vibrate(pattern).timeout(const Duration(seconds: 1));
              warningDiagnostic('vibration_started');
            } catch (error) { warningDiagnostic('vibration_failed ${error.runtimeType}'); }
          }
        }
      } else { warningDiagnostic('vibration_disabled'); }
      if (busy()) warningDiagnostic('suppressed audio_answer_busy');
      // Do not layer warning audio over an answer/recording. Haptics remain
      // available while busy; stale/busy events are not queued for later replay.
      if (playSounds && sounds != null && !busy()) {
        for (final alert in announced) {
          if (!active() || busy()) break;
          if (alert.severity == 'information') continue;
          if (!freshProactiveAlert(alert, _clock())) continue;
          final tone = warningToneForAlert(alert);
          if (tone != null) {
            try {
              warningDiagnostic('sound_start');
              await sounds!.play(tone).timeout(const Duration(seconds: 2));
              warningDiagnostic('sound_complete');
            } catch (error) {
              warningDiagnostic('sound_failed ${error.runtimeType}');
              await _stopSounds();
            }
          }
        }
        // Release the beep player's Android audio focus before starting TTS.
        await _stopSounds();
      }
      final spoken = announced
          .where((alert) => freshProactiveAlert(alert, _clock()))
          .map((alert) => _spokenMessage(alert, languageCode))
          .whereType<String>()
          .join(' ');
      if (spoken.isNotEmpty && active() && !busy()) {
        warningDiagnostic('speech_start');
        try {
          await _playback.speakText(spoken, languageCode: languageCode).timeout(speechTimeout);
          warningDiagnostic('speech_complete');
          warningDiagnostic('dispatch played');
        } catch (error) {
          warningDiagnostic('speech_failed ${error.runtimeType}');
          try { await _playback.stop().timeout(const Duration(seconds: 1)); }
          on Object { /* Keep future warning dispatch available. */ }
          rethrow;
        }
      }
    } finally {
      if (generation == _generation) _announcing = false;
    }
  }

  Future<void> _stopSounds() async {
    try { await sounds?.stop().timeout(const Duration(seconds: 1)); }
    on Object catch (error) { warningDiagnostic('sound_stop_failed ${error.runtimeType}'); }
  }

  String? _spokenMessage(ProactiveAlert alert, String languageCode) {
    if (alert.value == 'test_warning') {
      return languageCode.toLowerCase().startsWith('ar') ? 'تنبيه تجريبي' : 'Test warning';
    }
    if (alert.type == 'proximity' &&
        languageCode.toLowerCase().startsWith('ar')) {
      final label =
          translateLabel?.call(alert.value ?? '', languageCode) ??
          alert.value ??
          '';
      return '$label يشغل مساحة كبيرة في صورة الكاميرا. المسافة غير معروفة.';
    }
    if (alert.type == 'wall' && languageCode.toLowerCase().startsWith('ar')) {
      return 'حائط قريب أمامك';
    }
    if (alert.type == 'camera_blocked' && languageCode.toLowerCase().startsWith('ar')) {
      return 'شيء قريب جداً من الكاميرا.';
    }
    if (languageCode.toLowerCase().startsWith('ar')) {
      if (alert.type == 'closed_door') {
        if (alert.value == 'door') return 'باب أمامك.';
        final uncertain =
            alert.uncertain || alert.spokenMessage?.toLowerCase().startsWith('maybe') == true ||
            alert.spokenMessage?.toLowerCase().startsWith('possibly') == true;
        final phrase = alert.value == 'open door' ? 'باب مفتوح أمامك.' : 'باب مغلق أمامك.';
        return uncertain ? 'ربما $phrase' : phrase;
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
