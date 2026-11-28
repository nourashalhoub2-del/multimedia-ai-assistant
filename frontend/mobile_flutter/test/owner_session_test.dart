import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

class _Request {
  const _Request(this.method, this.uri, this.headers, this.body);

  final String method;
  final Uri uri;
  final Map<String, String> headers;
  final Map<String, Object> body;
}

class _FakeTransport implements JsonHttpTransport {
  _FakeTransport(this.responses);

  final List<JsonHttpResponse> responses;
  final List<_Request> requests = [];

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    requests.add(
      _Request(method, uri, Map.of(headers), Map.of(body ?? const {})),
    );
    return responses.removeAt(0);
  }
}

const _consent = SessionConsent(
  camera: true,
  microphone: false,
  liveStream: false,
);

JsonHttpResponse _createResponse() => const JsonHttpResponse(
  statusCode: 201,
  body: {
    'session': {'session_id': 'server-generated-id'},
    'credential': {
      'access_token': 'vs_owner-secret',
      'token_type': 'bearer',
      'role': 'owner',
      'expires_at': '2026-11-10T00:00:00Z',
    },
  },
);

void main() {
  test('storage is default off and copies preserve every existing consent', () {
    expect(_consent.imageStorage, isFalse);
    expect(const SessionConsent.none().imageStorage, isFalse);
    final grant = _consent.copyWith(imageStorage: true);
    expect(grant.copyWith().imageStorage, isTrue);
    expect(grant.toJson(), {..._consent.toJson(), 'image_storage': true});
    expect(grant.copyWith(imageStorage: false).toJson(), _consent.toJson());
  });

  test(
    'authenticated opt-in and revocation send full consent replacements',
    () async {
      final transport = _FakeTransport([
        _createResponse(),
        const JsonHttpResponse(statusCode: 200, body: {}),
      ]);
      final gateway = ConfiguredOwnerSessionGateway(
        baseUrl: 'http://backend/api/v1/',
        transport: transport,
      );
      final granted = _consent.copyWith(imageStorage: true);
      final owner = await gateway.create(granted);
      final revoked = await gateway.replaceConsent(
        owner,
        owner.consent.copyWith(imageStorage: false),
      );
      expect(
        (transport.requests.first.body['consent'] as Map)['image_storage'],
        isTrue,
      );
      expect(transport.requests.last.body, _consent.toJson());
      expect(transport.requests.last.headers, {
        'Authorization': 'Bearer vs_owner-secret',
      });
      expect(revoked.consent.imageStorage, isFalse);
    },
  );

  for (final grant in [false, true]) {
    test('legacy schema retries only default-off, opt-in=$grant', () async {
      final transport = _FakeTransport([
        const JsonHttpResponse(
          statusCode: 422,
          body: {
            'error': 'validation_error',
            'details': [
              {
                'type': 'extra_forbidden',
                'loc': ['body', 'consent', 'image_storage'],
              },
            ],
          },
        ),
        _createResponse(),
      ]);
      final gateway = ConfiguredOwnerSessionGateway(
        baseUrl: 'http://backend/api/v1/',
        transport: transport,
      );
      final result = gateway.create(_consent.copyWith(imageStorage: grant));
      if (grant) {
        await expectLater(result, throwsA(isA<SessionException>()));
        expect(transport.requests, hasLength(1));
      } else {
        expect((await result).consent.imageStorage, isFalse);
        expect(transport.requests, hasLength(2));
        final legacy = Map<String, Object>.of(_consent.toJson())
          ..remove('image_storage');
        expect(transport.requests.last.body, {'consent': legacy});
      }
    });
  }

  test(
    'unrelated validation failure never retries or changes consent',
    () async {
      final transport = _FakeTransport([
        const JsonHttpResponse(
          statusCode: 422,
          body: {
            'details': [
              {
                'type': 'extra_forbidden',
                'loc': ['body', 'consent', 'camera'],
              },
            ],
          },
        ),
      ]);
      final gateway = ConfiguredOwnerSessionGateway(
        baseUrl: 'http://backend/api/v1/',
        transport: transport,
      );
      await expectLater(
        gateway.create(_consent),
        throwsA(isA<SessionException>()),
      );
      expect(transport.requests, hasLength(1));
    },
  );
  test('default gateway uses the compile-time backend URL', () async {
    // Run with and without --dart-define=VIEWSENSE_API_BASE_URL=... .
    // Do not inject baseUrl: exercise the same default as the Assist screen.
    const configuredUrl = String.fromEnvironment('VIEWSENSE_API_BASE_URL');
    expect(kApiBaseUrl, configuredUrl);
    final transport = _FakeTransport([_createResponse()]);
    final gateway = ConfiguredOwnerSessionGateway(transport: transport);
    final uri = Uri.tryParse(configuredUrl.trim());

    if (configuredUrl.trim().isEmpty ||
        uri == null ||
        !uri.hasScheme ||
        uri.host.isEmpty) {
      await expectLater(
        gateway.create(_consent),
        throwsA(
          isA<SessionException>().having(
            (error) => error.failure,
            'failure',
            SessionFailure.notConfigured,
          ),
        ),
      );
      expect(transport.requests, isEmpty);
      return;
    }

    await gateway.create(_consent);
    final expectedPath = uri.path.endsWith('/')
        ? '${uri.path}sessions'
        : '${uri.path}/sessions';
    expect(transport.requests.single.uri, uri.replace(path: expectedPath));
    expect(transport.requests.single.method, 'POST');
    expect(transport.requests.single.body, {'consent': _consent.toJson()});
  });

  test('POST sessions uses separate consent and server-generated ID', () async {
    final transport = _FakeTransport([_createResponse()]);
    final gateway = ConfiguredOwnerSessionGateway(
      baseUrl: 'https://backend.example/api/v1',
      transport: transport,
    );

    final session = await gateway.create(_consent);

    expect(session.sessionId, 'server-generated-id');
    expect(session.accessToken, 'vs_owner-secret');
    final request = transport.requests.single;
    expect(request.method, 'POST');
    expect(request.uri, Uri.parse('https://backend.example/api/v1/sessions'));
    expect(request.headers, isEmpty);
    expect(request.body, {
      'consent': {
        'policy_version': '2026-11-draft',
        'camera': true,
        'microphone': false,
        'live_stream': false,
        'media_persistence': false,
        'image_storage': false,
      },
    });
    expect(request.body.toString(), isNot(contains('server-generated-id')));
  });

  test('consent replacement and end use owner bearer header only', () async {
    final transport = _FakeTransport([
      const JsonHttpResponse(statusCode: 200, body: {}),
      const JsonHttpResponse(statusCode: 200, body: {}),
    ]);
    final gateway = ConfiguredOwnerSessionGateway(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );
    final owner = OwnerSession(
      sessionId: 'server-generated-id',
      accessToken: 'vs_owner-secret',
      expiresAt: DateTime.utc(2026, 11, 10),
      consent: _consent,
    );

    final withdrawn = await gateway.replaceConsent(
      owner,
      const SessionConsent.none(),
    );
    await gateway.end(withdrawn);

    expect(transport.requests, hasLength(2));
    for (final request in transport.requests) {
      expect(request.headers, {'Authorization': 'Bearer vs_owner-secret'});
      expect(request.uri.toString(), isNot(contains('vs_owner-secret')));
      expect(request.body.toString(), isNot(contains('vs_owner-secret')));
    }
    expect(transport.requests.first.method, 'PUT');
    expect(
      transport.requests.first.uri.path,
      '/api/v1/sessions/server-generated-id/consent',
    );
    expect(transport.requests.last.method, 'POST');
    expect(
      transport.requests.last.uri.path,
      '/api/v1/sessions/server-generated-id/end',
    );
  });

  test('all 401 variants become unauthorized credential loss', () async {
    final transport = _FakeTransport([
      const JsonHttpResponse(
        statusCode: 401,
        body: {'error': 'session_expired'},
      ),
    ]);
    final gateway = ConfiguredOwnerSessionGateway(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );

    await expectLater(
      gateway.create(_consent),
      throwsA(
        isA<SessionException>().having(
          (error) => error.failure,
          'failure',
          SessionFailure.unauthorized,
        ),
      ),
    );
  });

  test('403 is distinct and does not retry', () async {
    final transport = _FakeTransport([
      const JsonHttpResponse(statusCode: 403, body: {'error': 'forbidden'}),
    ]);
    final gateway = ConfiguredOwnerSessionGateway(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );

    await expectLater(
      gateway.create(_consent),
      throwsA(
        isA<SessionException>().having(
          (error) => error.failure,
          'failure',
          SessionFailure.forbidden,
        ),
      ),
    );
    expect(transport.requests, hasLength(1));
  });

  test('429 exposes Retry-After without an automatic retry', () async {
    final transport = _FakeTransport([
      const JsonHttpResponse(
        statusCode: 429,
        body: {'error': 'rate_limited'},
        headers: {'retry-after': '12'},
      ),
    ]);
    final gateway = ConfiguredOwnerSessionGateway(
      baseUrl: 'https://backend.example/api/v1/',
      transport: transport,
    );

    try {
      await gateway.create(_consent);
      fail('Expected rate limit failure.');
    } on SessionException catch (error) {
      expect(error.failure, SessionFailure.rateLimited);
      expect(error.retryAfter, const Duration(seconds: 12));
    }
    expect(transport.requests, hasLength(1));
  });

  test('missing base URL fails closed before network access', () async {
    final transport = _FakeTransport([]);
    final gateway = ConfiguredOwnerSessionGateway(
      baseUrl: '',
      transport: transport,
    );

    await expectLater(
      gateway.create(_consent),
      throwsA(
        isA<SessionException>().having(
          (error) => error.failure,
          'failure',
          SessionFailure.notConfigured,
        ),
      ),
    );
    expect(transport.requests, isEmpty);
  });
}
