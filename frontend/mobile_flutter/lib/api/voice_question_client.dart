import 'dart:convert';

import 'package:http/http.dart' as http;

import '../session/owner_session.dart';

/// Task 35 foundation — POST `/voice-questions` with in-memory WAV bytes.
///
/// Does not record microphone audio; callers supply PCM WAV (16 kHz, 16-bit).
/// Route exists only when `VOICE_QUESTIONS_ENABLED=true` on the backend.
enum VoiceQuestionFailure {
  notConfigured,
  unauthorized,
  forbidden,
  notFound,
  validationError,
  rateLimited,
  unavailable,
  sessionMismatch,
  invalidResponse,
  routeDisabled,
  /// The user spoke a different language than the app language.
  languageMismatch,
  /// No speech, or speech too unclear to recognise.
  notUnderstood,
}

class VoiceQuestionException implements Exception {
  const VoiceQuestionException(this.failure, {this.retryAfter});

  final VoiceQuestionFailure failure;
  final Duration? retryAfter;
}

class VoiceAnswer {
  const VoiceAnswer({
    required this.transcript,
    required this.answerText,
    required this.language,
    this.transcriptConfidence,
    this.spokenText,
    this.speechWavBase64,
    this.speechError,
  });

  final String transcript;
  final String answerText;
  final String language;
  final double? transcriptConfidence;
  final String? spokenText;
  final String? speechWavBase64;
  final String? speechError;

  factory VoiceAnswer.fromJson(Map<String, Object?> json) {
    final answer = json['answer'] as Map<String, Object?>? ?? {};
    final speech = json['speech'] as Map<String, Object?>?;
    return VoiceAnswer(
      transcript: json['transcript'] as String? ?? '',
      transcriptConfidence: json['transcript_confidence'] is num
          ? (json['transcript_confidence'] as num).toDouble()
          : null,
      answerText: answer['answer_text'] as String? ?? '',
      language: answer['language'] as String? ?? 'en',
      spokenText: json['spoken_text'] as String?,
      speechWavBase64: speech?['audio_base64'] as String?,
      speechError: json['speech_error'] as String?,
    );
  }
}

class VoiceQuestionClient {
  VoiceQuestionClient({http.Client? httpClient, String? apiBaseUrl})
      : _http = httpClient ?? http.Client(),
        _apiBaseUrl = apiBaseUrl ?? const String.fromEnvironment('VIEWSENSE_API_BASE_URL');

  final http.Client _http;
  final String _apiBaseUrl;

  bool get isConfigured => _apiBaseUrl.isNotEmpty;

  static VoiceAnswer parseResponse(Map<String, Object?> json) =>
      VoiceAnswer.fromJson(json);

  Uri _voiceUri(
    OwnerSession session, {
    required String sttLanguageCode,
    required String answerLanguageCode,
    bool speak = true,
  }) {
    final base = _apiBaseUrl.endsWith('/')
        ? _apiBaseUrl.substring(0, _apiBaseUrl.length - 1)
        : _apiBaseUrl;
    final apiBase = base.endsWith('/api/v1') ? base : '$base/api/v1';
    return Uri.parse('$apiBase/sessions/${session.sessionId}/voice-questions')
        .replace(queryParameters: {
      'language': sttLanguageCode,
      'answer_language': answerLanguageCode,
      'speak': speak.toString(),
    });
  }

  Future<VoiceAnswer> askWithWav(
    OwnerSession session, {
    required List<int> wavBytes,
    required String sttLanguageCode,
    String answerLanguageCode = 'en',
    bool speak = true,
  }) async {
    if (!isConfigured) {
      throw const VoiceQuestionException(VoiceQuestionFailure.notConfigured);
    }
    if (wavBytes.isEmpty) {
      throw const VoiceQuestionException(VoiceQuestionFailure.validationError);
    }
    final response = await _http.post(
      _voiceUri(
        session,
        sttLanguageCode: sttLanguageCode,
        answerLanguageCode: answerLanguageCode,
        speak: speak,
      ),
      headers: {
        'Authorization': 'Bearer ${session.accessToken}',
        'Content-Type': 'audio/wav',
        'Accept': 'application/json',
      },
      body: wavBytes,
    );
    if (response.statusCode == 401) {
      throw const VoiceQuestionException(VoiceQuestionFailure.unauthorized);
    }
    if (response.statusCode == 403) {
      throw const VoiceQuestionException(VoiceQuestionFailure.forbidden);
    }
    if (response.statusCode == 404) {
      throw const VoiceQuestionException(VoiceQuestionFailure.notFound);
    }
    if (response.statusCode == 405) {
      throw const VoiceQuestionException(VoiceQuestionFailure.routeDisabled);
    }
    if (response.statusCode == 422) {
      throw VoiceQuestionException(_failureFor422(response.body));
    }
    if (response.statusCode == 429) {
      final retry = response.headers['retry-after'];
      throw VoiceQuestionException(
        VoiceQuestionFailure.rateLimited,
        retryAfter: retry != null ? Duration(seconds: int.tryParse(retry) ?? 60) : null,
      );
    }
    if (response.statusCode >= 500) {
      throw const VoiceQuestionException(VoiceQuestionFailure.unavailable);
    }
    if (response.statusCode != 200) {
      throw const VoiceQuestionException(VoiceQuestionFailure.invalidResponse);
    }
    Map<String, Object?> body;
    try {
      body = jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, Object?>;
    } catch (_) {
      throw const VoiceQuestionException(VoiceQuestionFailure.invalidResponse);
    }
    final sid = body['answer'] is Map<String, Object?>
        ? (body['answer'] as Map<String, Object?>)['session_id'] as String?
        : null;
    if (sid != null && sid != session.sessionId) {
      throw const VoiceQuestionException(VoiceQuestionFailure.sessionMismatch);
    }
    return VoiceQuestionClient.parseResponse(body);
  }
}

/// Maps a 422 error body (`{"error": "...", "message": "..."}`) to a failure.
VoiceQuestionFailure _failureFor422(String body) {
  try {
    final decoded = jsonDecode(body);
    if (decoded is Map<String, dynamic>) {
      switch (decoded['error']) {
        case 'language_mismatch':
          return VoiceQuestionFailure.languageMismatch;
        case 'empty_speech':
        case 'unintelligible_speech':
          return VoiceQuestionFailure.notUnderstood;
      }
    }
  } on FormatException {
    // Fall through to the generic validation error.
  }
  return VoiceQuestionFailure.validationError;
}
