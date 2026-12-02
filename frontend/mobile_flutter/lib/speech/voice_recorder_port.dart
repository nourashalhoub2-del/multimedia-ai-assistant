import 'dart:async';
import 'dart:typed_data';

enum VoiceRecorderFailure {
  consentRequired,
  permissionDenied,
  alreadyRecording,
  notRecording,
  interrupted,
  unavailable,
}

/// Testable boundary over the platform recorder (Task 35).
abstract class VoiceRecorderPort {
  Future<bool> hasMicPermission();

  Future<void> requestMicPermission();

  Future<void> start();

  Future<Uint8List> stopToPcm();

  Future<void> cancel();

  bool get isRecording;
}
