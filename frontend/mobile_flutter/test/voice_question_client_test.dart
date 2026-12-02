import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:viewsense_flutter/api/voice_question_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/speech/voice_question_controller.dart';

void main() {
  final session = OwnerSession(
    sessionId: '11111111-1111-4111-8111-111111111111',
    accessToken: 'owner-token',
    expiresAt: DateTime.utc(2099),
    consent: const SessionConsent(
      camera: true,
      microphone: true,
      liveStream: false,
    ),
  );

  test('parseResponse maps answer and speech fields', () {
    final answer = VoiceQuestionClient.parseResponse({
      'transcript': 'what is ahead',
      'transcript_confidence': 0.91,
      'answer': {
        'session_id': session.sessionId,
        'answer_text': 'A sign is visible.',
        'language': 'en',
      },
      'spoken_text': 'A sign is visible.',
      'speech': {'audio_base64': 'UklGRg=='},
    });
    expect(answer.transcript, 'what is ahead');
    expect(answer.answerText, 'A sign is visible.');
    expect(answer.speechWavBase64, 'UklGRg==');
  });
  test(
    'Arabic speech requests an Arabic answer and preserves returned Arabic',
    () async {
      final client = VoiceQuestionClient(
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1/',
        httpClient: MockClient((request) async {
          expect(request.url.queryParameters['language'], 'ar');
          expect(request.url.queryParameters['answer_language'], 'ar');
          return http.Response(
            jsonEncode({
              'transcript': 'ماذا ترى؟',
              'answer': {
                'session_id': session.sessionId,
                'answer_text': 'أرى زجاجة.',
                'language': 'ar',
              },
            }),
            200,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
        }),
      );
      final answer = await client.askWithWav(
        session,
        wavBytes: const [1],
        sttLanguageCode: 'ar',
        answerLanguageCode: 'ar',
      );
      expect(answer.language, 'ar');
      expect(answer.answerText, 'أرى زجاجة.');
    },
  );

  test('askWithWav posts wav body with bearer', () async {
    final client = VoiceQuestionClient(
      apiBaseUrl: 'http://127.0.0.1:8000/api/v1/',
      httpClient: MockClient((request) async {
        expect(request.method, 'POST');
        expect(request.headers['Authorization'], 'Bearer owner-token');
        expect(request.headers['Content-Type'], 'audio/wav');
        expect(
          request.url.path,
          '/api/v1/sessions/${session.sessionId}/voice-questions',
        );
        expect(request.url.query, 'language=en&answer_language=en&speak=true');
        return http.Response(
          jsonEncode({
            'transcript': 'hi',
            'answer': {
              'session_id': session.sessionId,
              'answer_text': 'ok',
              'language': 'en',
            },
          }),
          200,
          headers: {'content-type': 'application/json'},
        );
      }),
    );
    final out = await client.askWithWav(
      session,
      wavBytes: const [0x52, 0x49, 0x46, 0x46],
      sttLanguageCode: 'en',
    );
    expect(out.answerText, 'ok');
  });

  Future<VoiceQuestionFailure> failureFor(Map<String, Object> body) async {
    final client = VoiceQuestionClient(
      apiBaseUrl: 'http://127.0.0.1:8000/api/v1/',
      httpClient: MockClient(
        (request) async => http.Response(jsonEncode(body), 422),
      ),
    );
    try {
      await client.askWithWav(
        session,
        wavBytes: const [0x52, 0x49, 0x46, 0x46],
        sttLanguageCode: 'en',
      );
    } on VoiceQuestionException catch (e) {
      return e.failure;
    }
    fail('expected VoiceQuestionException');
  }

  test('422 error codes map to language mismatch / not understood', () async {
    expect(
      await failureFor({'error': 'language_mismatch', 'message': 'x'}),
      VoiceQuestionFailure.languageMismatch,
    );
    expect(
      await failureFor({'error': 'unintelligible_speech', 'message': 'x'}),
      VoiceQuestionFailure.notUnderstood,
    );
    expect(
      await failureFor({'error': 'empty_speech', 'message': 'x'}),
      VoiceQuestionFailure.notUnderstood,
    );
    expect(
      await failureFor({'error': 'audio_too_long', 'message': 'x'}),
      VoiceQuestionFailure.validationError,
    );
  });

  test('not-understood messages follow the app language', () {
    expect(
      voiceNotUnderstoodMessage(VoiceQuestionFailure.languageMismatch, 'en'),
      "Sorry, I couldn't understand. Please speak English.",
    );
    expect(
      voiceNotUnderstoodMessage(VoiceQuestionFailure.languageMismatch, 'ar'),
      'عذرًا، لم أفهم. يرجى التحدث بالعربية.',
    );
    expect(
      voiceNotUnderstoodMessage(VoiceQuestionFailure.rateLimited, 'en'),
      isNull,
    );
  });
}
