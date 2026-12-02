import 'dart:async';
import 'dart:typed_data';

import 'package:record/record.dart';

import 'speech_audio_limits.dart';
import 'voice_recorder_port.dart';

/// Streams PCM in memory via ``record`` — no file writes.
class RecordVoiceRecorder implements VoiceRecorderPort {
  RecordVoiceRecorder({AudioRecorder? recorder}) : _recorder = recorder ?? AudioRecorder();

  final AudioRecorder _recorder;
  final BytesBuilder _buffer = BytesBuilder(copy: false);
  StreamSubscription<Uint8List>? _sub;
  bool _recording = false;

  static const _config = RecordConfig(
    encoder: AudioEncoder.pcm16bits,
    sampleRate: SpeechAudioLimits.sampleRate,
    numChannels: SpeechAudioLimits.channels,
  );

  @override
  bool get isRecording => _recording;

  @override
  Future<bool> hasMicPermission() => _recorder.hasPermission();

  @override
  Future<void> requestMicPermission() async {
    if (!await hasMicPermission()) {
      throw const VoiceRecorderException(VoiceRecorderFailure.permissionDenied);
    }
  }

  @override
  Future<void> start() async {
    if (_recording) {
      throw const VoiceRecorderException(VoiceRecorderFailure.alreadyRecording);
    }
    _buffer.clear();
    final stream = await _recorder.startStream(_config);
    _sub = stream.listen(_buffer.add, onError: (_) {
      unawaited(cancel());
    });
    _recording = true;
  }

  @override
  Future<Uint8List> stopToPcm() async {
    if (!_recording) {
      throw const VoiceRecorderException(VoiceRecorderFailure.notRecording);
    }
    await _recorder.stop();
    await _sub?.cancel();
    _sub = null;
    _recording = false;
    return Uint8List.fromList(_buffer.takeBytes());
  }

  @override
  Future<void> cancel() async {
    if (!_recording) return;
    try {
      await _recorder.stop();
    } on Object {
      // Best-effort release.
    }
    await _sub?.cancel();
    _sub = null;
    _buffer.clear();
    _recording = false;
  }
}

class VoiceRecorderException implements Exception {
  const VoiceRecorderException(this.failure);
  final VoiceRecorderFailure failure;
}
