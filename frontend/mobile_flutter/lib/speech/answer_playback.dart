import 'dart:async';
import 'dart:typed_data';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter_tts/flutter_tts.dart';

import 'answer_playback_port.dart';

/// Plays server WAV when present; otherwise optional on-device TTS fallback.
class AnswerPlayback implements AnswerPlaybackPort {
  AnswerPlayback({
    this._player,
    this._tts,
    this.playbackTimeout = const Duration(seconds: 90),
  });

  AudioPlayer? _player;
  FlutterTts? _tts;
  bool _playing = false;
  final Duration playbackTimeout;
  int _generation = 0;
  Completer<void>? _cancelled;

  @override
  bool get isPlaying => _playing;

  @override
  Future<void> playWav(Uint8List wav) async {
    final player = _player ??= AudioPlayer();
    final completed = Completer<void>();
    // Subscribe before play: short WAVs can complete during the platform call.
    final subscription = player.onPlayerComplete.listen(
      (_) {
        if (!completed.isCompleted) completed.complete();
      },
      onError: (Object error, StackTrace stack) {
        if (!completed.isCompleted) completed.completeError(error, stack);
      },
    );
    // Attach an error listener immediately, even if play itself is pending.
    final completion = completed.future;
    unawaited(completion.catchError((Object _) {}));
    try {
      await _runPlayback((current) async {
        await player.play(BytesSource(wav));
        if (!current()) return;
        await completion;
      });
    } finally {
      await subscription.cancel();
    }
  }

  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    if (text.trim().isEmpty) return;
    await _runPlayback((current) async {
      final tts = _tts ??= FlutterTts();
      await tts.awaitSpeakCompletion(true);
      final arabic =
          languageCode.toLowerCase().split(RegExp('[-_]')).first == 'ar';
      await _selectEngineFor(tts, arabic: arabic);
      var locale = 'en-US';
      if (arabic) {
        var installed = await _installedArabicLocale(tts);
        if (installed == null &&
            _defaultEngine != null &&
            _activeEngine != _defaultEngine) {
          await tts.setEngine(_defaultEngine!);
          _activeEngine = _defaultEngine;
          installed = await _installedArabicLocale(tts);
        }
        if (installed == null) throw ArabicVoiceUnavailable();
        locale = installed;
      }
      if (await tts.setLanguage(locale) != 1) {
        throw StateError('tts_locale_unavailable');
      }
      if (!current()) return;
      if (await tts.speak(text) != 1) throw StateError('tts_playback_failed');
    });
  }

  Future<void> _runPlayback(
    Future<void> Function(bool Function()) operation,
  ) async {
    final generation = _generation + 1;
    await stop();
    if (generation != _generation) return;
    final cancelled = Completer<void>();
    _cancelled = cancelled;
    _playing = true;
    bool current() => generation == _generation;
    try {
      await Future.any([operation(current), cancelled.future])
          .timeout(playbackTimeout);
    } catch (_) {
      if (current()) {
        try {
          await stop();
        } on Object {
          /* State resets even if platform stop fails. */
        }
      }
      rethrow;
    } finally {
      if (current()) _playing = false;
      if (identical(_cancelled, cancelled)) _cancelled = null;
    }
  }

  Future<String?> _installedArabicLocale(FlutterTts tts) async {
    final voices = await tts.getVoices;
    if (voices is! List) return null;
    for (final voice in voices) {
      if (voice is! Map || voice['locale'] is! String) continue;
      final locale = (voice['locale'] as String).replaceAll('_', '-');
      if (locale.toLowerCase().split('-').first == 'ar' &&
          await tts.isLanguageInstalled(locale) == true) {
        return locale;
      }
    }
    return null;
  }

  /// Some phones (e.g. Samsung) default to an engine with no Arabic voice. For Arabic,
  /// switch to Google's engine when it is installed; for other languages, keep the
  /// phone's default engine. Best-effort: any failure keeps the current engine.
  static const _googleEngine = 'com.google.android.tts';
  String? _defaultEngine;
  String? _activeEngine;

  Future<void> _selectEngineFor(FlutterTts tts, {required bool arabic}) async {
    try {
      _defaultEngine ??= (await tts.getDefaultEngine) as String?;
      String? wanted = _defaultEngine;
      if (arabic) {
        final engines = await tts.getEngines;
        if (engines is List && engines.contains(_googleEngine)) {
          wanted = _googleEngine;
        }
      }
      if (wanted != null && wanted != _activeEngine) {
        await tts.setEngine(wanted);
        _activeEngine = wanted;
      }
    } on Object {
      // Keep whatever engine is active.
    }
  }

  @override
  Future<void> stop() async {
    _generation++;
    _playing = false;
    final cancelled = _cancelled;
    if (cancelled != null && !cancelled.isCompleted) cancelled.complete();
    await Future.wait([
      if (_player != null) _player!.stop(),
      if (_tts != null) _tts!.stop(),
    ]).timeout(const Duration(seconds: 1));
  }

  Future<void> dispose() async {
    await stop();
    await _player?.dispose();
  }
}
