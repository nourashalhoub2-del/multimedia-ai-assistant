import 'dart:convert';

/// Payloads for `publishData` (Task 37). No PII beyond session id.
class LiveKitSessionEvents {
  const LiveKitSessionEvents._();

  /// Keep in sync with docs/livekit-session-events.md and dashboard sessionEvents.ts
  static const schemaVersion = 1;

  static const eventQuestionSubmitted = 'question_submitted';

  static List<int> encodeQuestionSubmitted({
    required String sessionId,
    required String language,
    bool voice = false,
  }) {
    return utf8.encode(
      jsonEncode({
        'schema_version': schemaVersion,
        'event': eventQuestionSubmitted,
        'session_id': sessionId,
        'language': language,
        'voice': voice,
        'ts': DateTime.now().toUtc().toIso8601String(),
      }),
    );
  }
}
