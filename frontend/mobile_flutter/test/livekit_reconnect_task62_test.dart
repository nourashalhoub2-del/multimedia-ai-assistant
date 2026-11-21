import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/livekit/livekit_publisher.dart';
import 'package:viewsense_flutter/livekit/livekit_room_port.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

class FakeJsonHttpTransport implements JsonHttpTransport {
  int calls = 0;

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    if (++calls > 1) {
      return const JsonHttpResponse(statusCode: 401, body: {});
    }
    return JsonHttpResponse(
      statusCode: 200,
      body: {
        'token': 'jwt',
        'livekit_url': 'ws://192.168.1.1:7880',
        'room_name': 'room',
      },
      headers: const {},
    );
  }
}

void main() {
  test('attemptReconnect stops on auth errors', () async {
    final transport = FakeJsonHttpTransport();
    final tokenClient = LiveKitTokenClient(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );
    final port = FakeLiveKitRoomPort();
    final publisher = LiveKitPublisherController(
      tokenClient: tokenClient,
      roomPort: port,
    );
    const consent = SessionConsent(
      camera: true,
      microphone: false,
      liveStream: true,
    );
    await publisher.start(
      sessionId: '11111111-1111-4111-8111-111111111111',
      sessionBearer: 'bearer',
      consent: consent,
    );
    await publisher.stop(preserveBinding: true);
    final ok = await publisher.attemptReconnect(maxAttempts: 2);
    expect(ok, isFalse);
    expect(transport.calls, 2);
    expect(port.connectCalls, 1);
    await publisher.stop();
  });

  test(
    'disconnect automatically reconnects with a new publisher token',
    () async {
      final transport = _ReconnectSuccessTransport();
      final port = FakeLiveKitRoomPort();
      final publisher = LiveKitPublisherController(
        tokenClient: LiveKitTokenClient(
          baseUrl: 'https://backend.example/api/v1/',
          transport: transport,
        ),
        roomPort: port,
      );
      const consent = SessionConsent(
        camera: true,
        microphone: false,
        liveStream: true,
      );
      await publisher.start(
        sessionId: '11111111-1111-4111-8111-111111111111',
        sessionBearer: 'bearer',
        consent: consent,
      );

      port.simulateDisconnected();
      expect(publisher.phase, LiveKitPublisherPhase.reconnecting);
      for (var i = 0; i < 20 && !publisher.isConnected; i++) {
        await Future<void>.delayed(Duration.zero);
      }

      expect(publisher.isConnected, isTrue);
      expect(transport.calls, 2);
      expect(port.connectCalls, 2);
      await publisher.stop();
    },
  );
}

class _ReconnectSuccessTransport implements JsonHttpTransport {
  int calls = 0;

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    calls += 1;
    return const JsonHttpResponse(
      statusCode: 200,
      body: {
        'token': 'jwt',
        'livekit_url': 'ws://192.168.1.1:7880',
        'room_name': 'room',
      },
    );
  }
}
