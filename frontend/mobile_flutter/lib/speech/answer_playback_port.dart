import 'dart:typed_data';

class ArabicVoiceUnavailable implements Exception {}

/// In-memory answer audio playback (Task 35).
abstract class AnswerPlaybackPort {
  Future<void> playWav(Uint8List wav);

  Future<void> speakText(String text, {required String languageCode});

  Future<void> stop();

  bool get isPlaying;
}
