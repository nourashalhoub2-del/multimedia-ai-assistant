import 'dart:typed_data';

import 'speech_audio_limits.dart';

enum WavValidationFailure {
  empty,
  tooLarge,
  badHeader,
  badFormat,
  tooShort,
  tooLong,
}

/// Build 16-bit PCM mono WAV in memory (no filesystem).
Uint8List pcmToWav(Uint8List pcm) {
  final dataSize = pcm.length;
  final buffer = ByteData(44 + dataSize);
  void writeAscii(int offset, String value) {
    for (var i = 0; i < value.length; i++) {
      buffer.setUint8(offset + i, value.codeUnitAt(i));
    }
  }

  writeAscii(0, 'RIFF');
  buffer.setUint32(4, 36 + dataSize, Endian.little);
  writeAscii(8, 'WAVE');
  writeAscii(12, 'fmt ');
  buffer.setUint32(16, 16, Endian.little);
  buffer.setUint16(20, 1, Endian.little); // PCM
  buffer.setUint16(22, SpeechAudioLimits.channels, Endian.little);
  buffer.setUint32(24, SpeechAudioLimits.sampleRate, Endian.little);
  buffer.setUint32(
    28,
    SpeechAudioLimits.sampleRate *
        SpeechAudioLimits.channels *
        SpeechAudioLimits.sampleWidthBytes,
    Endian.little,
  );
  buffer.setUint16(
    32,
    SpeechAudioLimits.channels * SpeechAudioLimits.sampleWidthBytes,
    Endian.little,
  );
  buffer.setUint16(34, 16, Endian.little);
  writeAscii(36, 'data');
  buffer.setUint32(40, dataSize, Endian.little);
  final out = buffer.buffer.asUint8List().sublist(0, 44);
  final combined = Uint8List(44 + dataSize);
  combined.setRange(0, 44, out);
  combined.setRange(44, 44 + dataSize, pcm);
  return combined;
}

WavValidationFailure? validateWavBytes(Uint8List wav) {
  if (wav.isEmpty) return WavValidationFailure.empty;
  if (wav.length > SpeechAudioLimits.maxBytes) return WavValidationFailure.tooLarge;
  if (wav.length < 44) return WavValidationFailure.badHeader;
  final header = String.fromCharCodes(wav.sublist(0, 4));
  final wave = String.fromCharCodes(wav.sublist(8, 12));
  if (header != 'RIFF' || wave != 'WAVE') return WavValidationFailure.badHeader;
  final sampleRate = wav.buffer.asByteData().getUint32(24, Endian.little);
  final channels = wav.buffer.asByteData().getUint16(22, Endian.little);
  final bits = wav.buffer.asByteData().getUint16(34, Endian.little);
  if (sampleRate != SpeechAudioLimits.sampleRate ||
      channels != SpeechAudioLimits.channels ||
      bits != 16) {
    return WavValidationFailure.badFormat;
  }
  final dataBytes = wav.length - 44;
  final frames = dataBytes ~/ (SpeechAudioLimits.channels * SpeechAudioLimits.sampleWidthBytes);
  final seconds = frames / SpeechAudioLimits.sampleRate;
  if (seconds < SpeechAudioLimits.minSeconds) return WavValidationFailure.tooShort;
  if (seconds > SpeechAudioLimits.maxSeconds) return WavValidationFailure.tooLong;
  return null;
}

double wavDurationSeconds(Uint8List wav) {
  final dataBytes = wav.length > 44 ? wav.length - 44 : 0;
  final frames = dataBytes ~/ (SpeechAudioLimits.channels * SpeechAudioLimits.sampleWidthBytes);
  return frames / SpeechAudioLimits.sampleRate;
}
