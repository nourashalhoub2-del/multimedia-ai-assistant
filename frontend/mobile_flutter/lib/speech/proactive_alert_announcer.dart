import '../api/session_data_client.dart';
import '../api/warning_policy.dart';
import '../platform/warning_haptics.dart';
import 'answer_playback_port.dart';
import 'warning_sounds.dart';
import '../diagnostics/warning_diagnostics.dart';
import '../localization/alert_message_localizer.dart';

bool freshProactiveAlert(ProactiveAlert alert, DateTime now) {
  if (alert.type != 'proximity') return true;
  if (alert.validUntil != null) return now.toUtc().isBefore(alert.validUntil!);
  final age = now.toUtc().difference((alert.capturedAt ?? alert.timestamp).toUtc());
  return !age.isNegative && age <= const Duration(seconds: 5);
}

class _QueuedAlert {
  _QueuedAlert(this.alert, this.languageCode, this.playSounds, this.shouldContinue, this.queuedAt);

  final ProactiveAlert alert;
  final String languageCode;
  final bool playSounds;
  final bool Function()? shouldContinue;
  final DateTime queuedAt;
}

/// Delivers warnings: vibration at once, then the sound and the spoken message.
///
/// Vibration never waits: not for an answer being spoken, not for a recording,
/// not for an earlier warning. The sound and speech never cut an answer or a
/// recording: they are queued and played when the audio is free ([resume]),
/// and dropped when they become stale ([maxQueuedAge]).
class ProactiveAlertAnnouncer {
  ProactiveAlertAnnouncer(
    this._playback, {
    this.haptics,
    this.sounds,
    this.translateLabel,
    DateTime Function()? clock,
    this.audioBusy,
    this.speechTimeout = const Duration(seconds: 95),
    this.maxQueuedAge = const Duration(seconds: 20),
  }) : _clock = clock ?? DateTime.now;

  final AnswerPlaybackPort _playback;
  final WarningHaptics? haptics;
  final WarningSoundOutput? sounds;
  final String Function(String label, String languageCode)? translateLabel;
  final DateTime Function() _clock;
  final bool Function()? audioBusy;
  final Duration speechTimeout;
  final Duration maxQueuedAge;
  final Set<String> _seen = {};
  final List<_QueuedAlert> _queue = [];
  int _generation = 0;
  bool _announcing = false;

  /// True while a warning sound or message is being played.
  bool get isAnnouncing => _announcing;

  /// True while warnings wait for the answer or recording to finish.
  bool get hasQueued {
    _dropStale();
    return _queue.isNotEmpty;
  }

  bool _busy() => _playback.isPlaying || (audioBusy?.call() ?? false);

  Future<void> testWarning(String languageCode) => announce([
    ProactiveAlert(sequence: 0, type: 'closed_door', value: 'test_warning',
      message: 'Test warning', spokenMessage: 'Test warning', timestamp: _clock(), announce: true),
  ], enabled: true, languageCode: languageCode);

  void cancel() {
    _generation++;
    _announcing = false;
    _seen.clear();
    _queue.clear();
  }

  Future<void> announce(
    List<ProactiveAlert> alerts, {
    required bool enabled,
    required String languageCode,
    bool vibrate = true,
    bool playSounds = true,
    bool Function()? shouldContinue,
  }) async {
    if (!enabled) {
      warningDiagnostic('suppressed disabled');
      return;
    }
    final generation = _generation;
    bool active() =>
        generation == _generation && (shouldContinue?.call() ?? true);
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
    // 1. Vibration at once, independently of any audio (answer, recording or an
    // earlier warning). A failed/hung audio player can never block it.
    if (vibrate && haptics != null) {
      for (final alert in announced) {
        if (!active()) return;
        if (!isRedWarning(alert)) continue;
        final pattern = warningVibrationPattern(alert);
        if (pattern == null) continue;
        try {
          await haptics!.vibrate(pattern).timeout(const Duration(seconds: 1));
          warningDiagnostic('vibration_started');
        } catch (error) { warningDiagnostic('vibration_failed ${error.runtimeType}'); }
      }
    } else { warningDiagnostic('vibration_disabled'); }
    // 2. Sound and speech wait their turn: never over an answer or recording.
    final now = _clock();
    // A newer copy replaces an older queued one (same type and value) left from
    // an earlier batch; alerts within this batch are all kept.
    final earlier = List.of(_queue);
    for (final alert in announced) {
      _queue.removeWhere((q) => earlier.contains(q) &&
          q.alert.type == alert.type && q.alert.value == alert.value);
    }
    for (final alert in announced) {
      _queue.add(_QueuedAlert(alert, languageCode, playSounds, shouldContinue, now));
    }
    while (_queue.length > 4) {
      _queue.removeAt(0);
    }
    if (_busy() || _announcing) {
      warningDiagnostic('queued audio_busy count=${_queue.length}');
      return;
    }
    await _drain(generation);
  }

  /// Plays queued warnings if the audio is free. Safe to call often.
  Future<void> resume() async {
    if (_announcing || _busy() || !hasQueued) return;
    await _drain(_generation);
  }

  void _dropStale() {
    final now = _clock();
    _queue.removeWhere((q) =>
        now.difference(q.queuedAt) > maxQueuedAge ||
        !freshProactiveAlert(q.alert, now) ||
        !(q.shouldContinue?.call() ?? true));
  }

  Future<void> _drain(int generation) async {
    _announcing = true;
    try {
      while (generation == _generation) {
        _dropStale();
        if (_queue.isEmpty || _busy()) return;
        final batch = List.of(_queue);
        _queue.clear();
        bool active() => generation == _generation;
        if (sounds != null) {
          for (final queued in batch) {
            if (!active() || _busy()) break;
            if (!queued.playSounds || !isRedWarning(queued.alert)) continue;
            final tone = warningToneForAlert(queued.alert);
            if (tone == null) continue;
            try {
              warningDiagnostic('sound_start');
              await sounds!.play(tone).timeout(const Duration(seconds: 2));
              warningDiagnostic('sound_complete');
            } catch (error) {
              warningDiagnostic('sound_failed ${error.runtimeType}');
              await _stopSounds();
            }
          }
          // Release the beep player's Android audio focus before starting TTS.
          await _stopSounds();
        }
        final now = _clock();
        // A warning that went stale during the beep is not spoken. Each run of
        // items in the same language is spoken with that language's voice.
        final groups = <MapEntry<String, List<String>>>[];
        for (final queued in batch) {
          if (!freshProactiveAlert(queued.alert, now) ||
              now.difference(queued.queuedAt) > maxQueuedAge) {
            continue;
          }
          final text = _spokenMessage(queued.alert, queued.languageCode);
          if (text == null) continue;
          if (groups.isNotEmpty && groups.last.key == queued.languageCode) {
            groups.last.value.add(text);
          } else {
            groups.add(MapEntry(queued.languageCode, [text]));
          }
        }
        for (final group in groups) {
          if (!active()) return;
          if (_busy()) {
            warningDiagnostic('suppressed audio_answer_busy');
            return;
          }
          warningDiagnostic('speech_start');
          try {
            await _playback.speakText(group.value.join(' '), languageCode: group.key).timeout(speechTimeout);
            warningDiagnostic('speech_complete');
            warningDiagnostic('dispatch played');
          } catch (error) {
            warningDiagnostic('speech_failed ${error.runtimeType}');
            try { await _playback.stop().timeout(const Duration(seconds: 1)); }
            on Object { /* Keep future warning dispatch available. */ }
            rethrow;
          }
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
    final arabic = languageCode.toLowerCase().startsWith('ar');
    if (alert.type == 'closed_door' || alert.type == 'wall' ||
        alert.type == 'camera_blocked' || alert.type == 'sign') {
      return localizedAlertMessage(alert, languageCode);
    }
    if (alert.type == 'proximity' && arabic) {
      final label =
          translateLabel?.call(alert.value ?? '', languageCode) ??
          alert.value ??
          '';
      return '$label يشغل مساحة كبيرة في صورة الكاميرا. المسافة غير معروفة.';
    }
    if (arabic && alert.type == 'new_object' && alert.value != null) {
      final label = translateLabel?.call(alert.value!, languageCode) ?? alert.value!;
      final uncertain =
          alert.spokenMessage?.toLowerCase().startsWith('maybe') == true;
      return uncertain ? 'ربما $label.' : '$label.';
    }
    return alert.spokenMessage ?? alert.message;
  }
}
