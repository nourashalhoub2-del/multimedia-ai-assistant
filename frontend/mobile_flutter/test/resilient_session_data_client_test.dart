import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/pending_question_queue.dart';
import 'package:viewsense_flutter/api/resilient_session_data_client.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

class _FailThenOkTransport implements JsonHttpTransport {
  int posts = 0;

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    if (method == 'POST' && uri.path.contains('questions')) {
      posts += 1;
      if (posts == 1) {
        return JsonHttpResponse(statusCode: 503, body: {}, headers: const {});
      }
      return JsonHttpResponse(
        statusCode: 200,
        body: {
          'answer_id': 'a',
          'session_id': body!['session_id'],
          'question_text': body['question_text'],
          'answer_text': 'ok',
          'language': 'en',
          'uncertainty': {'level': 'low'},
          'evidence_refs': [],
          'created_at': '2026-11-14T10:00:00Z',
        },
        headers: const {},
      );
    }
    throw UnimplementedError();
  }
}

void main() {
  test('queues then flushes on recovery', () async {
    final transport = _FailThenOkTransport();
    final inner = SessionDataClient(
      baseUrl: 'http://127.0.0.1:8000/api/v1/',
      transport: transport,
    );
    final client = ResilientSessionDataClient(inner: inner, queue: PendingQuestionQueue());
    final session = OwnerSession(
      sessionId: '11111111-1111-4111-8111-111111111111',
      accessToken: 'tok',
      expiresAt: DateTime.utc(2099),
      consent: const SessionConsent(
        camera: true,
        microphone: false,
        liveStream: false,
      ),
    );
    final first = await client.askQuestionResilient(
      session,
      questionText: 'hello',
      language: 'en',
    );
    expect(first, isA<QueuedOutcome>());
    final results = await client.flushPending(session);
    expect(results.single, isA<DeliveredOutcome>());
    expect(client.pending.isEmpty, isTrue);
  });
}
