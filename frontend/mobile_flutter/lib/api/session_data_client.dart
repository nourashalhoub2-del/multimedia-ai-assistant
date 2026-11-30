import '../network/retrying_json_transport.dart';
import '../session/owner_session.dart';
import 'live_detections.dart';

/// Task 31 — owner-authenticated `/frames`, `/history`, `/questions`.
enum SessionDataFailure {
  notConfigured,
  unauthorized,
  forbidden,
  notFound,
  validationError,
  unsupportedLanguage,
  rateLimited,
  unavailable,
  sessionMismatch,
  invalidResponse,

  /// `409 viewer_grant_limit` from `POST /sessions/{id}/viewer-grants`.
  viewerGrantLimit,
}

class SessionDataException implements Exception {
  const SessionDataException(this.failure, {this.retryAfter});

  final SessionDataFailure failure;
  final Duration? retryAfter;
}

class FramePreview {
  const FramePreview({
    required this.frameId,
    required this.capturedAt,
    required this.ocrPreview,
    required this.detectionPreview,
    this.qualityScore,
  });

  final String frameId;
  final DateTime capturedAt;
  final List<String> ocrPreview;
  final List<String> detectionPreview;
  final double? qualityScore;

  factory FramePreview.fromJson(Map<String, Object?> json) {
    return FramePreview(
      frameId: json['frame_id']! as String,
      capturedAt: DateTime.parse(json['captured_at']! as String).toUtc(),
      ocrPreview: _stringList(json['ocr_preview']),
      detectionPreview: _stringList(json['detection_preview']),
      qualityScore: json['quality_score'] is num
          ? (json['quality_score'] as num).toDouble()
          : null,
    );
  }
}

class HistoryEntry {
  const HistoryEntry({
    required this.answerId,
    required this.sessionId,
    required this.questionText,
    required this.answerText,
    required this.language,
    required this.createdAt,
    required this.uncertaintyLevel,
  });

  final String answerId;
  final String sessionId;
  final String questionText;
  final String answerText;
  final String language;
  final DateTime createdAt;
  final String uncertaintyLevel;

  factory HistoryEntry.fromJson(Map<String, Object?> json) {
    final uncertainty = json['uncertainty'];
    final level = uncertainty is Map<String, Object?>
        ? uncertainty['level'] as String?
        : null;
    return HistoryEntry(
      answerId: json['answer_id']! as String,
      sessionId: json['session_id']! as String,
      questionText: json['question_text']! as String,
      answerText: json['answer_text']! as String,
      language: json['language']! as String,
      createdAt: DateTime.parse(json['created_at']! as String).toUtc(),
      uncertaintyLevel: level ?? 'high',
    );
  }
}

/// Colour names reported by the backend for the newest frame.
class SceneAppearance {
  const SceneAppearance({required this.primaryColour, this.secondaryColour});

  final String primaryColour;
  final String? secondaryColour;
}

class QuestionAnswer {
  const QuestionAnswer({
    required this.answerId,
    required this.sessionId,
    required this.questionText,
    required this.answerText,
    required this.language,
    required this.answerUncertaintyLevel,
    required this.evidenceCount,
    required this.createdAt,
  });

  final String answerId;
  final String sessionId;
  final String questionText;
  final String answerText;
  final String language;
  final String answerUncertaintyLevel;
  final int evidenceCount;
  final DateTime createdAt;

  factory QuestionAnswer.fromJson(
    Map<String, Object?> json,
    String expectedSessionId,
  ) {
    final sessionId = json['session_id']! as String;
    if (sessionId != expectedSessionId) {
      throw const FormatException('session_id mismatch');
    }
    final uncertainty = json['uncertainty'];
    final level = uncertainty is Map<String, Object?>
        ? uncertainty['level'] as String?
        : null;
    final evidence = json['evidence_refs'];
    return QuestionAnswer(
      answerId: json['answer_id']! as String,
      sessionId: sessionId,
      questionText: json['question_text']! as String,
      answerText: json['answer_text']! as String,
      language: json['language']! as String,
      answerUncertaintyLevel: level ?? 'high',
      evidenceCount: evidence is List ? evidence.length : 0,
      createdAt: DateTime.parse(json['created_at']! as String).toUtc(),
    );
  }
}

class ProactiveAlert {
  const ProactiveAlert({
    required this.sequence,
    required this.type,
    required this.message,
    this.spokenMessage,
    this.value,
    required this.timestamp,
    required this.announce,
    this.capturedAt,
    this.validUntil,
    this.severity = 'warning',
    this.uncertain = false,
  });

  final int sequence;
  final String type;
  final String message;
  final String? spokenMessage;
  final String? value;
  final DateTime timestamp;
  final bool announce;
  final DateTime? capturedAt;
  final DateTime? validUntil;
  final String severity;
  final bool uncertain;

  factory ProactiveAlert.fromJson(Map<String, Object?> json, {DateTime? serverTime, Duration roundTrip = Duration.zero}) {
    final captured = DateTime.parse((json['captured_at'] ?? json['timestamp'])! as String).toUtc();
    return ProactiveAlert(
      sequence: json['seq']! as int,
      type: json['alert_type']! as String,
      message: json['message']! as String,
      spokenMessage: json['spoken_message'] as String?,
      value: json['value'] as String?,
      timestamp: DateTime.parse(json['timestamp']! as String).toUtc(),
      announce: json['announce'] == true,
      severity: json['severity'] as String? ?? 'warning',
      uncertain: json['uncertain'] == true,
      capturedAt: captured,
      validUntil: serverTime == null ? null : DateTime.now().toUtc().add(
          captured.add(const Duration(seconds: 5)).difference(serverTime) - roundTrip),
    );
  }
}

class ProactiveAlertBatch {
  const ProactiveAlertBatch({
    required this.alerts,
    required this.nextSequence,
    required this.enabled,
  });

  final List<ProactiveAlert> alerts;
  final int nextSequence;
  final bool enabled;
}

List<String> _stringList(Object? value) => value is List
    ? value.whereType<String>().toList(growable: false)
    : const [];

class SessionDataClient {
  SessionDataClient({
    String baseUrl = kApiBaseUrl,
    JsonHttpTransport? transport,
  }) : _base = _parseApiBase(baseUrl),
       _transport =
           transport ?? RetryingJsonHttpTransport(DartIoJsonHttpTransport());

  final Uri? _base;
  final JsonHttpTransport _transport;

  static final _questionLanguagePattern = RegExp(r'^[a-z]{2}$');

  Future<LiveObservation?> latestObservation(OwnerSession session) async {
    final page = await _getAuthorized(
      session,
      'sessions/${session.sessionId}/observations',
      {'session_id': session.sessionId, 'limit': '1', 'order': 'desc', 'current': 'true'},
    );
    _expectSessionId(page['session_id'], session.sessionId);
    final observations = page['observations'];
    if (observations is! List) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    if (observations.isEmpty) return null;
    final item = observations.first;
    if (item is! Map<String, Object?>) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    try {
      return LiveObservation.fromJson(item);
    } on FormatException {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    } on TypeError {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
  }

  Future<LiveTextReading> readLatestText(OwnerSession session) async {
    final response = await _sendAuthorized(
      session,
      'sessions/${session.sessionId}/read-text',
      {'session_id': session.sessionId},
    );
    _expectSessionId(response['session_id'], session.sessionId);
    try {
      return LiveTextReading.fromJson(response);
    } on FormatException {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    } on TypeError {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
  }

  /// Main colours of the newest frame (`GET /sessions/{id}/appearance`).
  Future<SceneAppearance> latestAppearance(OwnerSession session) async {
    final response = await _getAuthorized(
      session,
      'sessions/${session.sessionId}/appearance',
      {'session_id': session.sessionId},
    );
    _expectSessionId(response['session_id'], session.sessionId);
    final primary = response['primary_color'];
    final secondary = response['secondary_color'];
    if (primary is! String || (secondary != null && secondary is! String)) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    return SceneAppearance(
      primaryColour: primary,
      secondaryColour: secondary as String?,
    );
  }

  Future<ProactiveAlertBatch> listProactiveAlerts(
    OwnerSession session, {
    int afterSequence = 0,
  }) async {
    final requestClock = Stopwatch()..start();
    final page = await _getAuthorized(
      session,
      'sessions/${session.sessionId}/alerts',
      {
        'session_id': session.sessionId,
        'after_seq': '$afterSequence',
        'limit': '20',
      },
    );
    _expectSessionId(page['session_id'], session.sessionId);
    final raw = page['alerts'];
    if (raw is! List ||
        page['next_after_seq'] is! int ||
        page['enabled'] is! bool) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    try {
      return ProactiveAlertBatch(
        alerts: raw
            .map(
              (item) => ProactiveAlert.fromJson(item as Map<String, Object?>,
                  serverTime: page['server_time'] is String ? DateTime.parse(page['server_time']! as String).toUtc() : null,
                  roundTrip: requestClock.elapsed),
            )
            .toList(growable: false),
        nextSequence: page['next_after_seq']! as int,
        enabled: page['enabled']! as bool,
      );
    } on Object {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
  }

  Future<void> setProactiveAlertsEnabled(
    OwnerSession session,
    bool enabled,
  ) async {
    await _putAuthorized(
      session,
      'sessions/${session.sessionId}/alerts/preferences',
      {'enabled': enabled},
    );
  }

  Future<List<FramePreview>> listFrames(
    OwnerSession session, {
    int limit = 20,
    String? cursor,
  }) async {
    final page = await _getAuthorized(session, 'frames', {
      'session_id': session.sessionId,
      'limit': '${_clampLimit(limit)}',
      'cursor': ?cursor,
    });
    _expectSessionId(page['session_id'], session.sessionId);
    final frames = page['frames'];
    if (frames is! List) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    if (frames.isEmpty) return const [];
    final out = <FramePreview>[];
    for (final item in frames) {
      if (item is! Map<String, Object?>) {
        throw const SessionDataException(SessionDataFailure.invalidResponse);
      }
      try {
        out.add(FramePreview.fromJson(item));
      } on FormatException {
        throw const SessionDataException(SessionDataFailure.invalidResponse);
      } on TypeError {
        throw const SessionDataException(SessionDataFailure.invalidResponse);
      }
    }
    return out;
  }

  Future<List<HistoryEntry>> listHistory(
    OwnerSession session, {
    int limit = 20,
    String? cursor,
  }) async {
    final page = await _getAuthorized(session, 'history', {
      'session_id': session.sessionId,
      'limit': '${_clampLimit(limit)}',
      'cursor': ?cursor,
    });
    _expectSessionId(page['session_id'], session.sessionId);
    final items = page['items'];
    if (items is! List) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    if (items.isEmpty) return const [];
    final out = <HistoryEntry>[];
    for (final item in items) {
      if (item is! Map<String, Object?>) {
        throw const SessionDataException(SessionDataFailure.invalidResponse);
      }
      try {
        out.add(HistoryEntry.fromJson(item));
      } on FormatException {
        throw const SessionDataException(SessionDataFailure.invalidResponse);
      } on TypeError {
        throw const SessionDataException(SessionDataFailure.invalidResponse);
      }
    }
    return out;
  }

  Future<QuestionAnswer> askQuestion(
    OwnerSession session, {
    required String questionText,
    required String language,
    String? clientRequestId,
  }) async {
    final trimmed = questionText.trim();
    if (trimmed.isEmpty || trimmed.length > 500) {
      throw const SessionDataException(SessionDataFailure.validationError);
    }
    final lang = language.trim().toLowerCase();
    if (!_questionLanguagePattern.hasMatch(lang)) {
      throw const SessionDataException(SessionDataFailure.validationError);
    }
    final body = <String, Object>{
      'session_id': session.sessionId,
      'question_text': trimmed,
      'language': lang,
      'client_request_id': ?clientRequestId,
    };
    final response = await _sendAuthorized(session, 'questions', body);
    try {
      return QuestionAnswer.fromJson(response, session.sessionId);
    } on FormatException catch (e) {
      if (e.message == 'session_id mismatch') {
        throw const SessionDataException(SessionDataFailure.sessionMismatch);
      }
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    } on TypeError {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
  }

  Future<Map<String, Object?>> _getAuthorized(
    OwnerSession session,
    String path,
    Map<String, String> query,
  ) async {
    final base = _base;
    if (base == null) {
      throw const SessionDataException(SessionDataFailure.notConfigured);
    }
    if (query['session_id'] != session.sessionId) {
      throw const SessionDataException(SessionDataFailure.sessionMismatch);
    }
    try {
      final response = await _transport.send(
        method: 'GET',
        uri: base.resolve(path),
        headers: {
          'Authorization': 'Bearer ${session.accessToken}',
          'Accept': 'application/json',
        },
        queryParameters: query,
      );
      _mapErrors(response);
      return response.body;
    } on SessionDataException {
      rethrow;
    } on Object {
      throw const SessionDataException(SessionDataFailure.unavailable);
    }
  }

  Future<Map<String, Object?>> _sendAuthorized(
    OwnerSession session,
    String path,
    Map<String, Object> body,
  ) async {
    final base = _base;
    if (base == null) {
      throw const SessionDataException(SessionDataFailure.notConfigured);
    }
    if (body['session_id'] != session.sessionId) {
      throw const SessionDataException(SessionDataFailure.sessionMismatch);
    }
    try {
      final response = await _transport.send(
        method: 'POST',
        uri: base.resolve(path),
        headers: {
          'Authorization': 'Bearer ${session.accessToken}',
          'Accept': 'application/json',
        },
        body: body,
      );
      _mapErrors(response);
      return response.body;
    } on SessionDataException {
      rethrow;
    } on Object {
      throw const SessionDataException(SessionDataFailure.unavailable);
    }
  }

  Future<Map<String, Object?>> _putAuthorized(
    OwnerSession session,
    String path,
    Map<String, Object> body,
  ) async {
    final base = _base;
    if (base == null) {
      throw const SessionDataException(SessionDataFailure.notConfigured);
    }
    try {
      final response = await _transport.send(
        method: 'PUT',
        uri: base.resolve(path),
        headers: {
          'Authorization': 'Bearer ${session.accessToken}',
          'Accept': 'application/json',
        },
        body: body,
      );
      _mapErrors(response);
      return response.body;
    } on SessionDataException {
      rethrow;
    } on Object {
      throw const SessionDataException(SessionDataFailure.unavailable);
    }
  }

  void _mapErrors(JsonHttpResponse response) {
    if (response.statusCode == 401) {
      throw const SessionDataException(SessionDataFailure.unauthorized);
    }
    if (response.statusCode == 403) {
      throw const SessionDataException(SessionDataFailure.forbidden);
    }
    if (response.statusCode == 404) {
      throw const SessionDataException(SessionDataFailure.notFound);
    }
    if (response.statusCode == 422 || response.statusCode == 400) {
      final err = response.body['error'];
      if (err == 'unsupported_language') {
        throw const SessionDataException(
          SessionDataFailure.unsupportedLanguage,
        );
      }
      throw const SessionDataException(SessionDataFailure.validationError);
    }
    if (response.statusCode == 429) {
      final seconds = int.tryParse(response.headers['retry-after'] ?? '');
      throw SessionDataException(
        SessionDataFailure.rateLimited,
        retryAfter: seconds == null ? null : Duration(seconds: seconds),
      );
    }
    if (response.statusCode >= 500) {
      throw const SessionDataException(SessionDataFailure.unavailable);
    }
    if (response.statusCode != 200) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
  }

  static void _expectSessionId(Object? sessionId, String expected) {
    if (sessionId != expected) {
      throw const SessionDataException(SessionDataFailure.sessionMismatch);
    }
  }

  static int _clampLimit(int limit) => limit.clamp(1, 100);

  static Uri? _parseApiBase(String value) {
    final uri = Uri.tryParse(value.trim());
    if (value.trim().isEmpty ||
        uri == null ||
        !uri.hasScheme ||
        uri.host.isEmpty) {
      return null;
    }
    final path = uri.path.endsWith('/') ? uri.path : '${uri.path}/';
    return uri.replace(path: path);
  }
}
