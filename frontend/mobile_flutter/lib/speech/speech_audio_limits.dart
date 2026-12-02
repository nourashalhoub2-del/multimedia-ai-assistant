/// Mirrors backend ``AudioLimits`` (Task 33 / voice-questions route).
class SpeechAudioLimits {
  const SpeechAudioLimits._();

  static const int sampleRate = 16000;
  static const int channels = 1;
  static const int sampleWidthBytes = 2;
  static const int maxBytes = 2 * 1024 * 1024;
  static const double maxSeconds = 30.0;
  static const double minSeconds = 0.3;
}
