import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

class _RecordingTransport implements JsonHttpTransport {
  _RecordingTransport(this.responses);

  final List<_Call> calls = [];
  final List<JsonHttpResponse> responses;

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    calls.add(_Call(method, uri, headers, body, queryParameters));
    if (responses.isEmpty) {
      throw const SessionDataException(SessionDataFailure.unavailable);
    }
    return responses.removeAt(0);
  }
}

class _ThrowingTransport implements JsonHttpTransport {
  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    throw StateError('network down');
  }
}

class _Call {
  _Call(this.method, this.uri, this.headers, this.body, this.query);

  final String method;
  final Uri uri;
  final Map<String, String> headers;
  final Map<String, Object>? body;
  final Map<String, String>? query;
}

final _owner = OwnerSession(
  sessionId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  accessToken: 'vs_owner_token_abcdefghijklmnopqrst',
  expiresAt: DateTime.utc(2026, 12, 1),
  consent: const SessionConsent(
    camera: true,
    microphone: false,
    liveStream: false,
  ),
);

final _other = OwnerSession(
  sessionId: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
  accessToken: 'vs_owner_other_session_credential',
  expiresAt: DateTime.utc(2026, 12, 1),
  consent: const SessionConsent(
    camera: true,
    microphone: false,
    liveStream: false,
  ),
);

SessionDataClient _client(List<JsonHttpResponse> responses) =>
    SessionDataClient(
      baseUrl: 'https://backend.example/api/v1/',
      transport: _RecordingTransport(responses),
    );

void main() {
  group('success paths', () {
    test(
      'latest observation uses owner auth and parses normalized boxes',
      () async {
        final transport = _RecordingTransport([
          const JsonHttpResponse(
            statusCode: 200,
            body: {
              'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
              'observations': [
                {
                  'observation_id': 'frame-1',
                  'captured_at': '2026-11-19T10:00:00Z',
                  'detections': [
                    {
                      'label': 'bottle',
                      'confidence': 0.82,
                      'bbox': {
                        'x_min': 0.1,
                        'y_min': 0.2,
                        'x_max': 0.4,
                        'y_max': 0.8,
                      },
                    },
                  ],
                },
              ],
              'next_cursor': null,
            },
          ),
        ]);
        final client = SessionDataClient(
          baseUrl: 'https://backend.example/api/v1/',
          transport: transport,
        );
        final observation = await client.latestObservation(_owner);
        expect(observation!.detections.single.label, 'bottle');
        expect(observation.detections.single.bbox.xMax, 0.4);
        final call = transport.calls.single;
        expect(
          call.uri.path,
          endsWith('/sessions/${_owner.sessionId}/observations'),
        );
        expect(call.headers['Authorization'], 'Bearer ${_owner.accessToken}');
        expect(call.query, containsPair('limit', '1'));
        expect(call.query, containsPair('order', 'desc'));
        expect(call.query, containsPair('current', 'true'));
      },
    );

    test('frame retrieval with auth headers and session_id query', () async {
      final transport = _RecordingTransport([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            'frames': [
              {
                'frame_id': 'f1',
                'captured_at': '2026-11-01T00:00:00Z',
                'ocr_preview': ['EXIT'],
                'detection_preview': ['door'],
                'quality_score': 0.9,
              },
            ],
            'next_cursor': null,
          },
        ),
      ]);
      final client = SessionDataClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: transport,
      );
      final frames = await client.listFrames(_owner);
      expect(frames.single.ocrPreview, ['EXIT']);
      final call = transport.calls.single;
      expect(call.method, 'GET');
      expect(
        call.headers['Authorization'],
        'Bearer vs_owner_token_abcdefghijklmnopqrst',
      );
      expect(call.query?['session_id'], _owner.sessionId);
    });

    test('empty frames list is success', () async {
      final client = _client([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            'frames': [],
            'next_cursor': null,
          },
        ),
      ]);
      expect(await client.listFrames(_owner), isEmpty);
    });

    test('history retrieval', () async {
      final client = _client([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            'items': [
              {
                'answer_id': 'a1',
                'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
                'question_text': 'Q',
                'answer_text': 'A',
                'language': 'en',
                'uncertainty': {'level': 'low'},
                'evidence_refs': [],
                'created_at': '2026-11-01T00:00:00Z',
              },
            ],
            'next_cursor': null,
          },
        ),
      ]);
      final items = await client.listHistory(_owner);
      expect(items, hasLength(1));
      expect(items.first.answerText, 'A');
    });

    test('empty history list is success', () async {
      final client = _client([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            'items': [],
          },
        ),
      ]);
      expect(await client.listHistory(_owner), isEmpty);
    });

    test('question submission', () async {
      final transport = _RecordingTransport([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'answer_id': 'ans1',
            'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            'question_text': 'What is on the sign?',
            'answer_text': 'EXIT',
            'language': 'en',
            'uncertainty': {'level': 'high', 'message': 'x'},
            'evidence_refs': [],
            'created_at': '2026-11-01T00:00:00Z',
          },
        ),
      ]);
      final client = SessionDataClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: transport,
      );
      final answer = await client.askQuestion(
        _owner,
        questionText: 'What is on the sign?',
        language: 'en',
      );
      expect(answer.answerText, 'EXIT');
      final call = transport.calls.single;
      expect(call.method, 'POST');
      expect(call.uri.path, endsWith('/questions'));
      expect(call.body?['session_id'], _owner.sessionId);
    });
  });

  group('auth and session isolation', () {
    test('401 unauthorized on frames, history, questions', () async {
      for (final action in <Future<void> Function(SessionDataClient)>[
        (c) => c.listFrames(_owner),
        (c) => c.listHistory(_owner),
        (c) => c.askQuestion(_owner, questionText: 'Hi', language: 'en'),
      ]) {
        final client = _client([
          const JsonHttpResponse(statusCode: 401, body: {}),
        ]);
        await expectLater(
          action(client),
          throwsA(
            isA<SessionDataException>().having(
              (e) => e.failure,
              'failure',
              SessionDataFailure.unauthorized,
            ),
          ),
        );
      }
    });

    test('403 forbidden', () async {
      final client = _client([
        const JsonHttpResponse(statusCode: 403, body: {}),
      ]);
      await expectLater(
        client.listFrames(_owner),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.forbidden,
          ),
        ),
      );
    });

    test('404 not found', () async {
      final client = _client([
        const JsonHttpResponse(statusCode: 404, body: {}),
      ]);
      await expectLater(
        client.listHistory(_owner),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.notFound,
          ),
        ),
      );
    });

    test('response session_id mismatch fails closed', () async {
      final client = _client([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'session_id': 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
            'items': [],
          },
        ),
      ]);
      await expectLater(
        client.listHistory(_owner),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.sessionMismatch,
          ),
        ),
      );
    });

    test('question answer session mismatch', () async {
      final client = _client([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'answer_id': 'ans1',
            'session_id': 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
            'question_text': 'Q',
            'answer_text': 'A',
            'language': 'en',
            'uncertainty': {'level': 'low'},
            'evidence_refs': [],
            'created_at': '2026-11-01T00:00:00Z',
          },
        ),
      ]);
      await expectLater(
        client.askQuestion(_owner, questionText: 'Q', language: 'en'),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.sessionMismatch,
          ),
        ),
      );
    });

    test('credentials differ per owner session without cross-leak', () async {
      final transport = _RecordingTransport([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'session_id': 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
            'frames': [],
          },
        ),
      ]);
      final client = SessionDataClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: transport,
      );
      await client.listFrames(_other);
      expect(
        transport.calls.single.headers['Authorization'],
        'Bearer vs_owner_other_session_credential',
      );
      expect(transport.calls.single.query?['session_id'], _other.sessionId);
    });
  });

  group('validation and server errors', () {
    test('422 validation from server', () async {
      final client = _client([
        const JsonHttpResponse(statusCode: 422, body: {}),
      ]);
      await expectLater(
        client.askQuestion(_owner, questionText: 'Hi', language: 'en'),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.validationError,
          ),
        ),
      );
    });

    test('422 unsupported_language from server', () async {
      final client = _client([
        const JsonHttpResponse(
          statusCode: 422,
          body: {
            'error': 'unsupported_language',
            'message': 'Arabic answer path is not certified',
          },
        ),
      ]);
      await expectLater(
        client.askQuestion(_owner, questionText: 'مرحبا', language: 'ar'),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.unsupportedLanguage,
          ),
        ),
      );
    });

    test('client-side language validation', () async {
      final client = _client([]);
      await expectLater(
        client.askQuestion(_owner, questionText: 'Hi', language: 'en-US'),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.validationError,
          ),
        ),
      );
    });

    test('client-side empty question validation', () async {
      final client = _client([]);
      await expectLater(
        client.askQuestion(_owner, questionText: '   ', language: 'en'),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.validationError,
          ),
        ),
      );
    });

    test('429 rate limited with retry-after', () async {
      final client = SessionDataClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: _RecordingTransport([
          const JsonHttpResponse(
            statusCode: 429,
            body: {},
            headers: {'retry-after': '30'},
          ),
        ]),
      );
      await expectLater(
        client.listFrames(_owner),
        throwsA(
          isA<SessionDataException>()
              .having(
                (e) => e.failure,
                'failure',
                SessionDataFailure.rateLimited,
              )
              .having(
                (e) => e.retryAfter,
                'retry',
                const Duration(seconds: 30),
              ),
        ),
      );
    });

    test('5xx unavailable', () async {
      final client = _client([
        const JsonHttpResponse(statusCode: 503, body: {}),
      ]);
      await expectLater(
        client.listHistory(_owner),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.unavailable,
          ),
        ),
      );
    });

    test('network failure maps to unavailable', () async {
      final client = SessionDataClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: _ThrowingTransport(),
      );
      await expectLater(
        client.listFrames(_owner),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.unavailable,
          ),
        ),
      );
    });

    test('malformed frame JSON', () async {
      final client = _client([
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'session_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            'frames': [
              {'frame_id': 1},
            ],
          },
        ),
      ]);
      await expectLater(
        client.listFrames(_owner),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.invalidResponse,
          ),
        ),
      );
    });

    test('missing api base', () async {
      final client = SessionDataClient(
        baseUrl: '',
        transport: _RecordingTransport([]),
      );
      await expectLater(
        client.listFrames(_owner),
        throwsA(
          isA<SessionDataException>().having(
            (e) => e.failure,
            'failure',
            SessionDataFailure.notConfigured,
          ),
        ),
      );
    });
  });
}
