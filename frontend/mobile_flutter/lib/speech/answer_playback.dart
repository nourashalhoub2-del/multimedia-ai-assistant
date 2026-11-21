import 'dart:typed_data';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter_tts/flutter_tts.dart';

import 'answer_playback_port.dart';

/// Plays server WAV when present; otherwise optional on-device TTS fallback.
class AnswerPlayback implements AnswerPlaybackPort {
  AnswerPlayback({this._player, this._tts});

  AudioPlayer? _player;
  FlutterTts? _tts;
  bool _playing = false;

  @override
  bool get isPlaying => _playing;

  @override
  Future<void> playWav(Uint8List wav) async {
    await stop();
    final player = _player ??= AudioPlayer();
    _playing = true;
    await player.play(BytesSource(wav));
    player.onPlayerComplete.first.then((_) => _playing = false);
  }

  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    if (text.trim().isEmpty) return;
    await stop();
    final tts = _tts ??= FlutterTts();
    _playing = true;
    await tts.awaitSpeakCompletion(true);
    final arabic = languageCode.startsWith('ar');
    await _selectEngineFor(tts, arabic: arabic);
    await tts.setLanguage(arabic ? 'ar' : 'en-US');
    await tts.speak(text);
    _playing = false;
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
    await _player?.stop();
    await _tts?.stop();
    _playing = false;
  }

  Future<void> dispose() async {
    await stop();
    await _player?.dispose();
  }
}
