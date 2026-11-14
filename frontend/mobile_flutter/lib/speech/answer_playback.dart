import 'dart:typed_data';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter_tts/flutter_tts.dart';

import 'answer_playback_port.dart';

/// Plays server WAV when present; otherwise optional on-device TTS fallback.
class AnswerPlayback implements AnswerPlaybackPort {
  AnswerPlayback({AudioPlayer? player, FlutterTts? tts})
      : _player = player,
        _tts = tts;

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
    await tts.setLanguage(languageCode.startsWith('ar') ? 'ar' : 'en-US');
    await tts.speak(text);
    _playing = false;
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
