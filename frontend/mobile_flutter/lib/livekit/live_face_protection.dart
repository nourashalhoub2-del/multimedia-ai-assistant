import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart' as rtc;
import 'package:livekit_client/livekit_client.dart';

enum LiveFacePrivacyState { shielded, active }

/// A native source guard, not a renderer overlay. No face data crosses this API.
class LiveFaceProtection implements TrackProcessor<VideoProcessorOptions> {
  LiveFaceProtection(this.onState);
  static const channel = MethodChannel('viewsense/live_face_privacy');
  final void Function(LiveFacePrivacyState) onState;
  String? _trackId;
  Timer? _timer;
  int _generation = 0;

  @override
  String get name => 'viewsense-live-face-privacy';
  @override
  rtc.MediaStreamTrack? get processedTrack => null; // Native source is replaced in-place.

  @override
  Future<void> init(VideoProcessorOptions options) async {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      throw StateError('Native video privacy requires Android');
    }
    final generation = ++_generation;
    onState(LiveFacePrivacyState.shielded);
    final id = options.track.id;
    _trackId = id;
    try {
      await channel.invokeMethod<void>('attach', {'trackId': id});
      if (generation != _generation) {
        await channel.invokeMethod<void>('close', {'trackId': id});
        throw StateError('Video privacy cancelled');
      }
      _timer = Timer.periodic(
        const Duration(seconds: 1),
        (_) => unawaited(_refresh(generation)),
      );
    } on Object {
      onState(LiveFacePrivacyState.shielded);
      rethrow;
    }
  }

  Future<void> _refresh(int generation) async {
    try {
      final status = await channel.invokeMapMethod<String, dynamic>('status', {
        'trackId': _trackId,
      });
      if (generation != _generation) return;
      onState(
        status?['state'] == 'active'
            ? LiveFacePrivacyState.active
            : LiveFacePrivacyState.shielded,
      );
    } on Object {
      if (generation != _generation) return;
      onState(LiveFacePrivacyState.shielded);
      // A missing native guard cannot be treated as protected.
      try {
        await destroy();
      } on Object {
        // Native guard remains installed. Channel failure never removes it.
      }
    }
  }

  @override
  Future<void> restart(VideoProcessorOptions options) async {
    await destroy();
    throw StateError('Create a fresh protected camera track');
  }

  @override
  Future<void> onPublish(Room room) async {
    if (_trackId == null) throw StateError('Video privacy unavailable');
    await channel.invokeMethod<Object?>('status', {'trackId': _trackId});
  }

  @override
  Future<void> onUnpublish() => destroy();

  @override
  Future<void> destroy() async {
    ++_generation;
    _timer?.cancel();
    _timer = null;
    final id = _trackId;
    _trackId = null;
    onState(LiveFacePrivacyState.shielded);
    if (id != null) await channel.invokeMethod<void>('close', {'trackId': id});
  }
}

/// SDK restartTrack replaces a sender before reattaching processors. Prohibit it:
/// restarts must create and protect a fresh unpublished track through the adapter.
class ProtectedCameraTrack extends LocalVideoTrack {
  ProtectedCameraTrack(
    rtc.MediaStream stream,
    rtc.MediaStreamTrack track,
    CameraCaptureOptions options,
  )
    // ignore: invalid_use_of_internal_member
    : super(TrackSource.camera, stream, track, options);

  @override
  Future<void> restartTrack([LocalTrackOptions? options]) async {
    await stop();
    throw StateError('Create a fresh protected camera track');
  }

  static Future<ProtectedCameraTrack> create(
    CameraCaptureOptions options,
    LiveFaceProtection protection,
  ) async {
    final stream = await rtc.navigator.mediaDevices.getUserMedia({
      'audio': false,
      'video': options.toMediaConstraintsMap(),
    });
    final track = ProtectedCameraTrack(
      stream,
      stream.getVideoTracks().first,
      options,
    );
    try {
      await track.setProcessor(protection);
      return track;
    } on Object {
      await track.stop();
      rethrow;
    }
  }
}
