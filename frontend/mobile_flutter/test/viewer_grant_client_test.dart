import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/api/viewer_grant_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

const _sessionId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const _ownerToken = 'vs_owner_token_abcdefghijklmnopqrst';
const _viewerToken = 'vs_viewer_token_zyxwvutsrqponmlkji';

class _Call {
  _Call(this.method, this.uri, this.headers, this.body);

  final String method;
  final Uri uri;
  final Map<String, String> headers;
  final Map<String, Object>? body;
}

class _FakeTransport implements JsonHttpTransport {
  _FakeTransport(this.responses);

  final List<JsonHttpResponse> responses;
  final List<_Call> calls = [];

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    calls.add(_Call(method, uri, headers, body));
    return responses.removeAt(0);
  }
}

class _ThrowingTransport implements JsonHttpTransport {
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
    throw StateError('network down');
  }
}

final _owner = OwnerSession(
  sessionId: _sessionId,
  accessToken: _ownerToken,
  expiresAt: DateTime.utc(2026, 12, 1),
  consent: const SessionConsent(camera: true, microphone: false, liveStream: false),
);

Map<String, Object?> _grantBody({
  String sessionId = _sessionId,
  String role = 'viewer',
  Object? token = _viewerToken,
}) => {
  'session_id': sessionId,
  'credential': {
    'access_token': token,
    'token_type': 'bearer',
    'role': role,
    'credential_id': 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
    'expires_at': '2026-11-18T23:12:30.363244Z',
  },
};

(ViewerGrantClient, _FakeTransport) _client(List<JsonHttpResponse> responses) {
  final transport = _FakeTransport(responses);
  return (
    ViewerGrantClient(baseUrl: 'https://backend.example/api/v1', transport: transport),
    transport,
  );
}

Matcher _failsWith(SessionDataFailure failure) => throwsA(
  isA<SessionDataException>().having((e) => e.failure, 'failure', failure),
);

void main() {
  test('success: POSTs with the owner bearer and returns viewer credential + expiry', () async {
    final (client, transport) = _client([
      JsonHttpResponse(statusCode: 201, body: _grantBody()),
    ]);

    final grant = await client.createViewerGrant(_owner);

    expect(grant.sessionId, _sessionId);
    expect(grant.viewerCredential, _viewerToken);
    expect(grant.expiresAt, DateTime.utc(2026, 11, 18, 23, 12, 30, 363, 244));
    expect(transport.calls, hasLength(1));
    final call = transport.calls.single;
    expect(call.method, 'POST');
    expect(
      call.uri.toString(),
      'https://backend.example/api/v1/sessions/$_sessionId/viewer-grants',
    );
    expect(call.headers['Authorization'], 'Bearer $_ownerToken');
    // The credential must never appear in a printable form of the grant.
    expect(grant.toString(), isNot(contains(_viewerToken)));
  });

  test('409 viewer_grant_limit maps to viewerGrantLimit and is not retried', () async {
    final (client, transport) = _client([
      const JsonHttpResponse(statusCode: 409, body: {'error': 'viewer_grant_limit'}),
    ]);

    await expectLater(
      client.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.viewerGrantLimit),
    );
    expect(transport.calls, hasLength(1));
  });

  test('401 maps to unauthorized', () async {
    final (client, _) = _client([
      const JsonHttpResponse(statusCode: 401, body: {'error': 'invalid_credential'}),
    ]);
    await expectLater(
      client.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.unauthorized),
    );
  });

  test('403 maps to forbidden', () async {
    final (client, _) = _client([
      const JsonHttpResponse(statusCode: 403, body: {'error': 'forbidden'}),
    ]);
    await expectLater(
      client.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.forbidden),
    );
  });

  test('429 maps to rateLimited with Retry-After', () async {
    final (client, _) = _client([
      const JsonHttpResponse(
        statusCode: 429,
        body: {'error': 'rate_limited'},
        headers: {'retry-after': '7'},
      ),
    ]);
    await expectLater(
      client.createViewerGrant(_owner),
      throwsA(
        isA<SessionDataException>()
            .having((e) => e.failure, 'failure', SessionDataFailure.rateLimited)
            .having((e) => e.retryAfter, 'retryAfter', const Duration(seconds: 7)),
      ),
    );
  });

  test('5xx maps to unavailable', () async {
    final (client, _) = _client([
      const JsonHttpResponse(statusCode: 503, body: {}),
    ]);
    await expectLater(
      client.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.unavailable),
    );
  });

  test('transport error maps to unavailable after a single attempt', () async {
    final transport = _ThrowingTransport();
    final client = ViewerGrantClient(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );
    await expectLater(
      client.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.unavailable),
    );
    expect(transport.calls, 1);
  });

  test('rejects a non-viewer credential or a different session', () async {
    final (ownerRole, _) = _client([
      JsonHttpResponse(statusCode: 201, body: _grantBody(role: 'owner')),
    ]);
    await expectLater(
      ownerRole.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.invalidResponse),
    );

    final (otherSession, _) = _client([
      JsonHttpResponse(
        statusCode: 201,
        body: _grantBody(sessionId: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'),
      ),
    ]);
    await expectLater(
      otherSession.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.sessionMismatch),
    );

    final (missingToken, _) = _client([
      JsonHttpResponse(statusCode: 201, body: _grantBody(token: null)),
    ]);
    await expectLater(
      missingToken.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.invalidResponse),
    );
  });

  test('unconfigured base URL fails without a request', () async {
    final transport = _ThrowingTransport();
    final client = ViewerGrantClient(baseUrl: '', transport: transport);
    await expectLater(
      client.createViewerGrant(_owner),
      _failsWith(SessionDataFailure.notConfigured),
    );
    expect(transport.calls, 0);
  });
}
