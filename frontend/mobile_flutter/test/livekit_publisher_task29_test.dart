import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/livekit/livekit_publisher.dart';
import 'package:viewsense_flutter/livekit/livekit_room_port.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/livekit/publisher_consent.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

import 'livekit_token_client_test.dart';

void main() {
  test('stop during token acquisition cannot open or publish a late camera', () async {
    final transport = _DelayedTokenTransport();
    final room = FakeLiveKitRoomPort();
    final publisher = LiveKitPublisherController(
      tokenClient: LiveKitTokenClient(baseUrl: 'https://backend.example/api/v1/', transport: transport),
      roomPort: room,
    );
    final starting = publisher.start(sessionId: 's', sessionBearer: 'synthetic',
      consent: const SessionConsent(camera: true, microphone: false, liveStream: true));
    await publisher.stop();
    transport.response.complete(const JsonHttpResponse(statusCode: 200, body: {
      'token': 'synthetic', 'livekit_url': 'wss://lk.example', 'room_name': 'assist',
    }));
    await starting;
    expect(room.connectCalls, 0);
    expect(room.cameraEnabled, isFalse);
    expect(publisher.phase, LiveKitPublisherPhase.idle);
    publisher.dispose();
  });
  test('CPU streaming uses one 540p layer at 12 fps', () {
    expect(kPublisherRoomOptions.defaultCameraCaptureOptions.params.dimensions.width, 960);
    expect(kPublisherRoomOptions.defaultCameraCaptureOptions.params.dimensions.height, 540);
    expect(kPublisherRoomOptions.defaultCameraCaptureOptions.maxFrameRate, 12);
    expect(kPublisherRoomOptions.defaultVideoPublishOptions.simulcast, isFalse);
    expect(kPublisherRoomOptions.defaultVideoPublishOptions.videoEncoding?.maxBitrate, 1500000);
    expect(kPublisherRoomOptions.defaultVideoPublishOptions.backupVideoCodec.enabled, isFalse);
  });
  const consentAll = SessionConsent(
    camera: true,
    microphone: true,
    liveStream: true,
  );
  const consentCameraOnly = SessionConsent(
    camera: true,
    microphone: false,
    liveStream: true,
  );
  const consentMicOnly = SessionConsent(
    camera: false,
    microphone: true,
    liveStream: true,
  );
  const consentNoStream = SessionConsent(
    camera: true,
    microphone: true,
    liveStream: false,
  );

  test('publish plan respects consent boundaries', () {
    expect(LiveKitPublishPlan.shouldStream(consentAll), isTrue);
    expect(LiveKitPublishPlan.shouldStream(consentCameraOnly), isTrue);
    expect(LiveKitPublishPlan.shouldStream(consentMicOnly), isFalse);
    expect(LiveKitPublishPlan.shouldStream(consentNoStream), isFalse);
    expect(LiveKitPublishPlan.publishVideo(consentCameraOnly), isTrue);
    expect(LiveKitPublishPlan.publishAudio(consentCameraOnly), isFalse);
    expect(LiveKitPublishPlan.publishAudio(consentAll), isTrue);
  });

  test('publisher fetches token and enables tracks per consent', () async {
    final transport = FakeJsonHttpTransport();
    transport.enqueue(
      JsonHttpResponse(
        statusCode: 200,
        body: {
          'token': 'jwt',
          'livekit_url': 'wss://lk.example',
          'room_name': 'assist-1',
        },
      ),
    );
    final tokenClient = LiveKitTokenClient(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );
    final room = FakeLiveKitRoomPort();
    final publisher = LiveKitPublisherController(
      tokenClient: tokenClient,
      roomPort: room,
    );

    await publisher.start(
      sessionId: 'session-1',
      sessionBearer: 'vs_test',
      consent: consentCameraOnly,
    );

    expect(room.connectCalls, 1);
    expect(room.cameraEnabled, isTrue);
    expect(room.microphoneEnabled, isFalse);
    expect(publisher.isConnected, isTrue);

    await publisher.stop();
    expect(room.disconnected, isTrue);
    expect(publisher.isConnected, isFalse);
  });

  test('publisher does not start without live stream consent', () async {
    final room = FakeLiveKitRoomPort();
    final publisher = LiveKitPublisherController(
      tokenClient: LiveKitTokenClient(
        baseUrl: 'https://x/api/v1/',
        transport: FakeJsonHttpTransport(),
      ),
      roomPort: room,
    );
    await publisher.start(
      sessionId: 's',
      sessionBearer: 'b',
      consent: consentNoStream,
    );
    expect(room.connectCalls, 0);
    expect(publisher.isConnected, isFalse);
  });

  test('consent withdrawal disables tracks immediately', () async {
    final transport = FakeJsonHttpTransport();
    transport.enqueue(
      JsonHttpResponse(
        statusCode: 200,
        body: {
          'token': 'jwt',
          'livekit_url': 'wss://lk.example',
          'room_name': 'assist-1',
        },
      ),
    );
    final room = FakeLiveKitRoomPort();
    final publisher = LiveKitPublisherController(
      tokenClient: LiveKitTokenClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: transport,
      ),
      roomPort: room,
    );
    await publisher.start(
      sessionId: 's',
      sessionBearer: 'b',
      consent: consentAll,
    );
    expect(room.microphoneEnabled, isTrue);

    await publisher.applyConsent(consentCameraOnly);
    expect(room.microphoneEnabled, isFalse);
    expect(room.cameraEnabled, isTrue);
  });

  test('token request sends publisher role with bearer auth only', () async {
    final transport = FakeJsonHttpTransport();
    transport.enqueue(
      JsonHttpResponse(
        statusCode: 200,
        body: {
          'token': 'jwt',
          'livekit_url': 'wss://lk',
          'room_name': 'assist',
        },
      ),
    );
    final client = LiveKitTokenClient(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );
    await client.fetchPublisherToken(
      sessionId: '7c9e6679-7425-40de-944b-e07fc1f90ae7',
      sessionBearer: 'vs_secret',
    );
    final request = transport.requests.single;
    expect(request.uri.path, endsWith('/livekit/token'));
    expect(request.headers['Authorization'], 'Bearer vs_secret');
    expect(request.body['role'], 'publisher');
    expect(request.body['session_id'], isNotEmpty);
    expect(request.body.containsKey('room_name'), isFalse);
  });
}

class _DelayedTokenTransport implements JsonHttpTransport {
  final response = Completer<JsonHttpResponse>();
  @override
  Future<JsonHttpResponse> send({required String method, required Uri uri,
    required Map<String, String> headers, Map<String, Object>? body,
    Map<String, String>? queryParameters}) => response.future;
}
