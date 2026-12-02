import 'package:camera/camera.dart';
import 'package:flutter/widgets.dart';

enum LocalCameraFailure { denied, restricted, unavailable, unknown }

class LocalCameraException implements Exception {
  const LocalCameraException(this.failure, [this.cause]);

  final LocalCameraFailure failure;
  final Object? cause;
}

/// Minimal camera surface used by the UI.
///
/// Deliberately exposes preview only: there is no capture, recording, image
/// stream, file, upload, or network API in this frontend boundary.
abstract interface class LocalCameraSession {
  Future<void> initialize();

  double get aspectRatio;

  Widget buildPreview();

  Future<void> dispose();
}

abstract interface class LocalCameraGateway {
  Future<LocalCameraSession> createRearSession();
}

class PluginLocalCameraGateway implements LocalCameraGateway {
  const PluginLocalCameraGateway();

  @override
  Future<LocalCameraSession> createRearSession() async {
    try {
      final cameras = await availableCameras();
      if (cameras.isEmpty) {
        throw const LocalCameraException(LocalCameraFailure.unavailable);
      }
      final description = cameras.cast<CameraDescription?>().firstWhere(
        (camera) => camera?.lensDirection == CameraLensDirection.back,
        orElse: () => cameras.first,
      )!;
      return _PluginLocalCameraSession(description);
    } on LocalCameraException {
      rethrow;
    } on CameraException catch (error) {
      throw _mapCameraException(error);
    } on Object catch (error) {
      throw LocalCameraException(LocalCameraFailure.unknown, error);
    }
  }
}

class _PluginLocalCameraSession implements LocalCameraSession {
  _PluginLocalCameraSession(CameraDescription description)
    : _controller = CameraController(
        description,
        ResolutionPreset.medium,
        enableAudio: false,
      );

  final CameraController _controller;

  @override
  double get aspectRatio => _controller.value.aspectRatio;

  @override
  Widget buildPreview() => CameraPreview(_controller);

  @override
  Future<void> initialize() async {
    try {
      await _controller.initialize();
    } on CameraException catch (error) {
      throw _mapCameraException(error);
    } on Object catch (error) {
      throw LocalCameraException(LocalCameraFailure.unknown, error);
    }
  }

  @override
  Future<void> dispose() => _controller.dispose();
}

LocalCameraException _mapCameraException(CameraException error) {
  final failure = switch (error.code) {
    'CameraAccessDenied' ||
    'CameraAccessDeniedWithoutPrompt' => LocalCameraFailure.denied,
    'CameraAccessRestricted' => LocalCameraFailure.restricted,
    _ => LocalCameraFailure.unknown,
  };
  return LocalCameraException(failure, error);
}
