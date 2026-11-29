import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:livekit_client/livekit_client.dart';

import '../session/owner_session.dart';
import 'livekit_room_port.dart';
import 'livekit_token_client.dart';
import 'operator_message_receiver.dart';
import 'operator_messages.dart';
import 'publisher_consent.dart';
import 'live_face_protection.dart';

/// The LiveKit room/signalling connection failed (network, wrong URL, server down).
///
/// Distinct from camera failures so the UI can tell them apart. Carries no
/// error text: underlying messages can include the signalling URL and token.
class LiveKitConnectionException implements Exception {
  const LiveKitConnectionException();

  @override
  String toString() => 'LiveKitConnectionException';
}

enum LiveKitPublisherPhase {
  idle,
  fetchingToken,
  connecting,
  connected,
  reconnecting,
  disconnecting,
  error,
}

/// Mobile publisher: token from backend, tracks per consent only.
class LiveKitPublisherController {
  LiveKitPublisherController({
    LiveKitTokenClient? tokenClient,
    this._roomPort,
    Room Function()? roomFactory,
  }) : _tokenClient = tokenClient ?? LiveKitTokenClient(),
       _roomFactory = roomFactory ?? _defaultRoom;

  final LiveKitTokenClient _tokenClient;
  final LiveKitRoomPort? _roomPort;
  final Room Function() _roomFactory;

  LiveKitPublisherPhase _phase = LiveKitPublisherPhase.idle;
  String? _lastError;
  String? _boundSessionId;
  String? _boundBearer;
  LiveKitRoomPort? _activePort;
  SessionConsent? _activeConsent;
  OperatorMessageReceiver? _operatorInbox;
  Future<void>? _automaticReconnect;
  bool _intentionalDisconnect = false;
  bool _disposed = false;
  int _startGeneration = 0;
  final ValueNotifier<OperatorMessage?> operatorInboxMessage =
      ValueNotifier<OperatorMessage?>(null);
  final ValueNotifier<LiveKitPublisherPhase> phaseNotifier =
      ValueNotifier<LiveKitPublisherPhase>(LiveKitPublisherPhase.idle);
  final privacyNotifier = ValueNotifier<LiveFacePrivacyState>(LiveFacePrivacyState.shielded);

  LiveKitPublisherPhase get phase => _phase;
  String? get lastError => _lastError;
  bool get isConnected => _phase == LiveKitPublisherPhase.connected;

  bool get isRecovering =>
      _phase == LiveKitPublisherPhase.reconnecting ||
      _phase == LiveKitPublisherPhase.fetchingToken ||
      _phase == LiveKitPublisherPhase.connecting;

  SessionConsent? get activeConsent => _activeConsent;

  void _setPhase(LiveKitPublisherPhase next) {
    _phase = next;
    if (phaseNotifier.value != next) phaseNotifier.value = next;
  }

  Future<void> start({
    required String sessionId,
    required String sessionBearer,
    required SessionConsent consent,
  }) async {
    if (!LiveKitPublishPlan.shouldStream(consent)) {
      return;
    }
    final generation = ++_startGeneration;
    _boundSessionId = sessionId;
    _boundBearer = sessionBearer;
    _setPhase(LiveKitPublisherPhase.fetchingToken);
    _lastError = null;
    final token = await _tokenClient.fetchPublisherToken(
      sessionId: sessionId,
      sessionBearer: sessionBearer,
    );
    if (generation != _startGeneration) return;
    _setPhase(LiveKitPublisherPhase.connecting);
    final publishVideo = LiveKitPublishPlan.publishVideo(consent);
    final publishAudio = LiveKitPublishPlan.publishAudio(consent);
    final port = _roomPort ?? _NativeRoomAdapter(_roomFactory(), (state) {
      if (!_disposed) privacyNotifier.value = state;
    });
    _activePort = port;
    _bindConnectionHandlers(port);
    try {
      try {
        await port.connect(url: token.livekitUrl, token: token.jwt);
      } on Object {
        throw const LiveKitConnectionException();
      }
      if (generation != _startGeneration) { await port.disconnect(); return; }
      if (publishVideo) {
        await port.setCameraEnabled(true);
      }
      if (generation != _startGeneration) { await port.disconnect(); return; }
      if (publishAudio) {
        await port.setMicrophoneEnabled(true);
      }
      _activeConsent = consent;
      _setPhase(LiveKitPublisherPhase.connected);
      _bindOperatorInbox(sessionId, port);
    } on Object catch (error) {
      if (generation != _startGeneration) return;
      _setPhase(LiveKitPublisherPhase.error);
      // Type name only: error text may contain the signalling URL/token.
      _lastError = error.runtimeType.toString();
      try {
        await port.disconnect();
      } on Object {
        // Best effort; the original failure is what matters.
      }
      _activePort = null;
      port.setConnectionHandlers();
      rethrow;
    }
  }

  /// Disable tracks immediately (consent withdrawn) without waiting for full disconnect.
  Future<void> applyConsent(SessionConsent consent) async {
    final port = _activePort;
    if (port == null) return;
    final video = LiveKitPublishPlan.publishVideo(consent);
    final audio = LiveKitPublishPlan.publishAudio(consent);
    if (!video) await port.setCameraEnabled(false);
    if (!audio) await port.setMicrophoneEnabled(false);
    if (!LiveKitPublishPlan.shouldStream(consent)) {
      await stop();
    } else {
      _activeConsent = consent;
    }
  }

  /// Task 37 — notify dashboard listeners when a room is connected.
  Future<void> publishSessionEvent(List<int> payload) async {
    final port = _activePort;
    if (port == null || _phase != LiveKitPublisherPhase.connected) return;
    await port.publishData(payload);
  }

  void _bindOperatorInbox(String sessionId, LiveKitRoomPort port) {
    _clearOperatorInbox(port);
    _operatorInbox = OperatorMessageReceiver(
      sessionId: sessionId,
      onAccepted: (msg) => operatorInboxMessage.value = msg,
    );
    port.setDataHandler(_operatorInbox!.handlePayload);
  }

  void _clearOperatorInbox([LiveKitRoomPort? port]) {
    _operatorInbox?.dispose();
    _operatorInbox = null;
    operatorInboxMessage.value = null;
    (port ?? _activePort)?.setDataHandler(null);
  }

  void _bindConnectionHandlers(LiveKitRoomPort port) {
    port.setConnectionHandlers(
      onReconnecting: () {
        if (!_intentionalDisconnect && identical(_activePort, port)) {
          _setPhase(LiveKitPublisherPhase.reconnecting);
        }
      },
      onReconnected: () {
        if (!_intentionalDisconnect && identical(_activePort, port)) {
          _setPhase(LiveKitPublisherPhase.connected);
        }
      },
      onDisconnected: () {
        if (_intentionalDisconnect || !identical(_activePort, port)) return;
        _setPhase(LiveKitPublisherPhase.reconnecting);
        _automaticReconnect ??= _recoverDisconnectedStream();
      },
    );
  }

  Future<void> _recoverDisconnectedStream() async {
    try {
      await attemptReconnect();
    } finally {
      _automaticReconnect = null;
    }
  }

  /// Bounded LiveKit reconnect (Task 62). Returns true only when connected.
  Future<bool> attemptReconnect({int maxAttempts = 3}) async {
    final consent = _activeConsent;
    final sid = _boundSessionId;
    final bearer = _boundBearer;
    if (consent == null || sid == null || bearer == null) return false;
    if (!LiveKitPublishPlan.shouldStream(consent)) return false;
    if (_phase == LiveKitPublisherPhase.connected) return true;

    for (var attempt = 0; attempt < maxAttempts; attempt++) {
      _setPhase(LiveKitPublisherPhase.reconnecting);
      _lastError = null;
      await stop(preserveBinding: true, preserveRecoveringPhase: true);
      try {
        await start(sessionId: sid, sessionBearer: bearer, consent: consent);
        if (_phase == LiveKitPublisherPhase.connected) return true;
      } on LiveKitTokenException catch (error) {
        _lastError = error.failure.name;
        if (error.failure == LiveKitTokenFailure.unauthorized ||
            error.failure == LiveKitTokenFailure.forbidden) {
          _setPhase(LiveKitPublisherPhase.error);
          return false;
        }
      } on Object catch (error) {
        _lastError = error.runtimeType.toString();
      }
      final backoffMs = 400 * (1 << attempt);
      await Future<void>.delayed(
        Duration(milliseconds: backoffMs > 8000 ? 8000 : backoffMs),
      );
    }
    _setPhase(LiveKitPublisherPhase.error);
    return false;
  }

  Future<void> stop({
    bool preserveBinding = false,
    bool preserveRecoveringPhase = false,
  }) async {
    ++_startGeneration;
    if (_phase == LiveKitPublisherPhase.idle ||
        _phase == LiveKitPublisherPhase.disconnecting) {
      return;
    }
    _setPhase(
      preserveRecoveringPhase
          ? LiveKitPublisherPhase.reconnecting
          : LiveKitPublisherPhase.disconnecting,
    );
    final port = _activePort;
    _clearOperatorInbox(port);
    _activePort = null;
    if (!preserveBinding) {
      _activeConsent = null;
      _boundSessionId = null;
      _boundBearer = null;
    }
    if (port != null) {
      _intentionalDisconnect = true;
      port.setConnectionHandlers();
      try {
        await port.setCameraEnabled(false);
        await port.setMicrophoneEnabled(false);
        await port.disconnect();
      } finally {
        _intentionalDisconnect = false;
      }
    }
    _setPhase(
      preserveRecoveringPhase
          ? LiveKitPublisherPhase.reconnecting
          : LiveKitPublisherPhase.idle,
    );
    _lastError = null;
  }

  void dispose() {
    _disposed = true;
    unawaited(
      stop().whenComplete(() {
        operatorInboxMessage.dispose();
        phaseNotifier.dispose();
        privacyNotifier.dispose();
      }),
    );
  }

  Widget? buildPreview() {
    final port = _activePort;
    final track = port?.previewVideoTrack;
    if (track is VideoTrack) {
      return VideoTrackRenderer(track, fit: VideoViewFit.cover);
    }
    return null;
  }
}

/// Local CPU demo defaults; override with dart-define for a physical OCR check.
const kStreamWidth = int.fromEnvironment('VIEWSENSE_STREAM_WIDTH', defaultValue: 960);
const kStreamHeight = int.fromEnvironment('VIEWSENSE_STREAM_HEIGHT', defaultValue: 540);
const kStreamFps = int.fromEnvironment('VIEWSENSE_STREAM_FPS', defaultValue: 12);
const RoomOptions kPublisherRoomOptions = RoomOptions(
  defaultCameraCaptureOptions: CameraCaptureOptions(
    // Back camera, matching the local preview (B3 finding: front camera was published).
    cameraPosition: CameraPosition.back,
    params: VideoParameters(dimensions: VideoDimensions(kStreamWidth, kStreamHeight)),
    maxFrameRate: kStreamFps * 1.0,
  ),
  defaultVideoPublishOptions: VideoPublishOptions(
    simulcast: false,
    backupVideoCodec: BackupVideoCodec(enabled: false),
    videoEncoding: VideoEncoding(maxFramerate: kStreamFps, maxBitrate: 1500000),
  ),
);

Room _defaultRoom() => Room(roomOptions: kPublisherRoomOptions);

class _NativeRoomAdapter implements LiveKitRoomPort {
  _NativeRoomAdapter(this._room, this._onPrivacyState);

  final Room _room;
  final void Function(LiveFacePrivacyState) _onPrivacyState;
  bool _closed = false;
  LocalVideoTrack? _cameraTrack;
  EventsListener<RoomEvent>? _listener;
  void Function(List<int> payload)? _dataHandler;
  void Function()? _onReconnecting;
  void Function()? _onReconnected;
  void Function()? _onDisconnected;

  @override
  Future<void> connect({required String url, required String token}) async {
    // Room options (camera capture defaults) are set when the Room is
    // constructed; passing them to connect() is deprecated in livekit_client.
    await _room.connect(url, token);
    _listener?.dispose();
    _listener = _room.createListener()
      ..on<DataReceivedEvent>((event) {
        _dataHandler?.call(event.data);
      })
      ..on<RoomReconnectingEvent>((_) => _onReconnecting?.call())
      ..on<RoomReconnectedEvent>((_) => _onReconnected?.call())
      ..on<RoomDisconnectedEvent>((_) => _onDisconnected?.call());
  }

  @override
  void setDataHandler(void Function(List<int> payload)? handler) {
    _dataHandler = handler;
  }

  @override
  void setConnectionHandlers({
    void Function()? onReconnecting,
    void Function()? onReconnected,
    void Function()? onDisconnected,
  }) {
    _onReconnecting = onReconnecting;
    _onReconnected = onReconnected;
    _onDisconnected = onDisconnected;
  }

  @override
  Future<void> setCameraEnabled(bool enabled) async {
    final participant = _room.localParticipant;
    if (participant == null) throw StateError('No local participant');
    if (enabled) {
      if (_closed) throw StateError('Video publication cancelled');
      if (_cameraTrack != null) return;
      final track = await ProtectedCameraTrack.create(
        kPublisherRoomOptions.defaultCameraCaptureOptions,
        LiveFaceProtection(_onPrivacyState),
      );
      try {
        if (_closed) throw StateError('Video publication cancelled');
        _cameraTrack = track;
        await participant.publishVideoTrack(track,
          publishOptions: kPublisherRoomOptions.defaultVideoPublishOptions);
        if (_closed) throw StateError('Video publication cancelled');
      } on Object {
        await track.stop();
        _cameraTrack = null;
        rethrow;
      }
    } else {
      // Stop native capture before unpublishing; never unmute a raw replacement.
      await _cameraTrack?.stop();
      _cameraTrack = null;
      for (final pub in participant.videoTrackPublications.toList()) {
        if (pub.source == TrackSource.camera) await participant.removePublishedTrack(pub.sid);
      }
      _onPrivacyState(LiveFacePrivacyState.shielded);
    }
  }

  @override
  Future<void> setMicrophoneEnabled(bool enabled) async {
    await _room.localParticipant?.setMicrophoneEnabled(enabled);
  }

  @override
  Future<void> publishData(List<int> payload, {bool reliable = true}) async {
    final participant = _room.localParticipant;
    if (participant == null) return;
    await participant.publishData(payload, reliable: reliable);
  }

  @override
  Future<void> disconnect() async {
    if (_closed) return;
    _closed = true;
    _dataHandler = null;
    setConnectionHandlers();
    _listener?.dispose();
    _listener = null;
    await _cameraTrack?.stop();
    await _room.localParticipant?.setMicrophoneEnabled(false);
    await _room.disconnect();
    await _room.dispose();
    _cameraTrack = null;
  }

  @override
  Object? get previewVideoTrack => _cameraTrack;
}
