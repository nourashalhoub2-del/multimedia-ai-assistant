import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/speech/pcm_wav.dart';
import 'package:viewsense_flutter/speech/speech_audio_limits.dart';

void main() {
  test('pcmToWav encodes 16kHz mono PCM', () {
    final pcm = Uint8List(
      SpeechAudioLimits.sampleRate * SpeechAudioLimits.sampleWidthBytes ~/ 2,
    ); // 0.5s silence
    final wav = pcmToWav(pcm);
    expect(validateWavBytes(wav), isNull);
    expect(wavDurationSeconds(wav), closeTo(0.5, 0.01));
  });

  test('rejects too short audio', () {
    final pcm = Uint8List(100);
    final wav = pcmToWav(pcm);
    expect(validateWavBytes(wav), WavValidationFailure.tooShort);
  });

  test('rejects wrong sample rate in header', () {
    final pcm = Uint8List(SpeechAudioLimits.sampleRate);
    final wav = pcmToWav(pcm);
    wav.buffer.asByteData().setUint32(24, 8000, Endian.little);
    expect(validateWavBytes(wav), WavValidationFailure.badFormat);
  });
}
