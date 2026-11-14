import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

class FakeJsonHttpTransport implements JsonHttpTransport {
  final List<_RecordedRequest> requests = [];
  final List<JsonHttpResponse> _responses = [];

  void enqueue(JsonHttpResponse response) => _responses.add(response);

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    requests.add(_RecordedRequest(uri, headers, body ?? const {}));
    if (_responses.isEmpty) {
      throw const SessionException(SessionFailure.unavailable);
    }
    return _responses.removeAt(0);
  }
}

class _RecordedRequest {
  _RecordedRequest(this.uri, this.headers, this.body);

  final Uri uri;
  final Map<String, String> headers;
  final Map<String, Object> body;
}

void main() {
  test('403 maps to forbidden', () async {
    final transport = FakeJsonHttpTransport();
    transport.enqueue(const JsonHttpResponse(statusCode: 403, body: {}));
    final client = LiveKitTokenClient(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );
    await expectLater(
      client.fetchPublisherToken(sessionId: 's', sessionBearer: 'b'),
      throwsA(
        isA<LiveKitTokenException>().having(
          (e) => e.failure,
          'failure',
          LiveKitTokenFailure.forbidden,
        ),
      ),
    );
  });

  test('parses livekit_url and room_name from backend contract', () async {
    final transport = FakeJsonHttpTransport();
    transport.enqueue(
      const JsonHttpResponse(
        statusCode: 200,
        body: {
          'token': 'eyJ.test',
          'livekit_url': 'wss://livekit.example',
          'room_name': 'assist-uuid',
          'expires_at': '2026-11-13T12:00:00Z',
        },
      ),
    );
    final client = LiveKitTokenClient(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );
    final token = await client.fetchPublisherToken(
      sessionId: 'uuid',
      sessionBearer: 'b',
    );
    expect(token.jwt, 'eyJ.test');
    expect(token.livekitUrl, 'wss://livekit.example');
    expect(token.roomName, 'assist-uuid');
  });
}
