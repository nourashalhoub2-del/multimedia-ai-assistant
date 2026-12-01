import 'dart:async';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter_tts/flutter_tts.dart';

import 'package:flutter/foundation.dart';

import 'answer_playback_port.dart';
import 'voice_selection.dart';
import '../diagnostics/warning_diagnostics.dart';

/// Lists the phone's voices and previews one (Settings > Voice).
abstract interface class VoiceCatalog {
  Future<List<TtsVoiceOption>> availableVoices(String languageCode);

  /// Speaks a short sample with [voiceName] (null = automatic choice).
  Future<void> previewVoice(String languageCode, String? voiceName);
}

/// Plays server WAV when present; otherwise optional on-device TTS fallback.
class AnswerPlayback implements AnswerPlaybackPort, VoiceCatalog {
  AnswerPlayback({
    this._player,
    this._tts,
    this.playbackTimeout = const Duration(seconds: 90),
    this.preferredVoice,
  });

  /// The voice the user picked in Settings for a language (null = automatic).
  final String? Function(String languageCode)? preferredVoice;

  /// Slightly slower than the engine default (0.5), normal pitch: calmer and
  /// less robotic on Google/Samsung TTS.
  static const double speechRate = 0.47;
  static const double speechPitch = 1.0;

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
  Future<void> speakText(String text, {required String languageCode}) =>
      _speak(text, languageCode: languageCode);

  Future<void> _speak(String text, {required String languageCode, String? voiceOverride,
      bool useOverride = false}) async {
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
          _engineChanged();
          installed = await _installedArabicLocale(tts);
        }
        if (installed == null) throw ArabicVoiceUnavailable();
        locale = installed;
      }
      if (_activeLocale != locale) {
        var result = await tts.setLanguage(locale);
        if (result != 1 && _defaultEngine != null && _activeEngine != _defaultEngine) {
          await tts.setEngine(_defaultEngine!);
          _activeEngine = _defaultEngine;
          _engineChanged();
          result = await tts.setLanguage(locale);
        }
        if (result != 1) throw StateError('tts_locale_unavailable');
        _activeLocale = locale;
        _appliedVoice.clear();
      }
      final language = arabic ? 'ar' : 'en';
      final voice = await _applyVoice(tts, language,
          wanted: useOverride ? voiceOverride : preferredVoice?.call(language));
      await _applyProsody(tts);
      if (!current()) return;
      // Let the engine carry intonation across ordinary sentences.
      for (final sentence in speechChunks(text)) {
        if (!current()) return;
        var result = await tts.speak(sentence);
        if (result != 1 && voice != null) {
          // A chosen voice may need data/network the phone lacks: fall back
          // to the language's default voice instead of staying silent.
          warningDiagnostic('tts_voice_failed name=${voice.name} using_default_voice');
          _voiceFailed.add(voice.name);
          _appliedVoice.remove(language);
          await tts.setLanguage(locale);
          result = await tts.speak(sentence);
        }
        if (result != 1) throw StateError('tts_playback_failed');
      }
    });
  }

  final Map<String, List<TtsVoiceOption>> _voices = {};
  final Map<String, String> _appliedVoice = {};
  final Set<String> _voiceFailed = {};
  bool _prosodySet = false;
  String? _activeLocale;

  /// A new engine has its own voices and resets rate/pitch.
  void _engineChanged() {
    _voices.clear();
    _appliedVoice.clear();
    _prosodySet = false;
    _activeLocale = null;
  }

  Future<List<TtsVoiceOption>> _voicesFor(FlutterTts tts, String language) async {
    final cached = _voices[language];
    if (cached != null) return cached;
    try {
      return _voices[language] = rankVoices(await tts.getVoices, language);
    } on Object {
      return const [];
    }
  }

  /// Sets the chosen voice, else the most natural one. Logs the choice.
  Future<TtsVoiceOption?> _applyVoice(FlutterTts tts, String language, {String? wanted}) async {
    final voices = (await _voicesFor(tts, language))
        .where((v) => !_voiceFailed.contains(v.name)).toList();
    if (voices.isEmpty) return null;
    final voice = voices.firstWhere((v) => v.name == wanted, orElse: () => automaticVoice(voices));
    if (_appliedVoice[language] == voice.name) return voice;
    try {
      await tts.setVoice(voice.asMap);
      _appliedVoice[language] = voice.name;
      warningDiagnostic('tts_voice_selected language=$language name=${voice.name} '
          'locale=${voice.locale} score=${voice.score} '
          '${wanted == null ? 'automatic' : 'user_choice'}');
      return voice;
    } on Object {
      return null;
    }
  }

  Future<void> _applyProsody(FlutterTts tts) async {
    if (_prosodySet) return;
    try {
      await tts.setSpeechRate(speechRate);
      await tts.setPitch(speechPitch);
      _prosodySet = true;
    } on Object {
      // Engine defaults stay.
    }
  }

  @override
  Future<List<TtsVoiceOption>> availableVoices(String languageCode) async {
    final tts = _tts ??= FlutterTts();
    final language = languageCode.toLowerCase().startsWith('ar') ? 'ar' : 'en';
    await _selectEngineFor(tts, arabic: language == 'ar');
    _voices.remove(language);
    return _voicesFor(tts, language);
  }

  @override
  Future<void> previewVoice(String languageCode, String? voiceName) =>
      _speak(voiceSample(languageCode), languageCode: languageCode,
          voiceOverride: voiceName, useOverride: true);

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
  /// prefer the installed Google engine for both languages. Missing language
  /// data falls back to the installed default; no voice data is downloaded.
  static const _googleEngine = 'com.google.android.tts';
  String? _defaultEngine;
  String? _activeEngine;

  Future<void> _selectEngineFor(FlutterTts tts, {required bool arabic}) async {
    try {
      _defaultEngine ??= (await tts.getDefaultEngine) as String?;
      String? wanted = _defaultEngine;
      final engines = await tts.getEngines;
      if (engines is List && engines.contains(_googleEngine)) {
        wanted = _googleEngine;
      }
      if (wanted != null && wanted != _activeEngine) {
        await tts.setEngine(wanted);
        _activeEngine = wanted;
        _engineChanged();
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
