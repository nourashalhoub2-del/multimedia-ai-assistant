import 'dart:convert';

/// Operator → mobile payloads (Task 51). Keep in sync with dashboard `operatorMessages.ts`.
class OperatorMessages {
  const OperatorMessages._();

  static const schemaVersion = 1;
  static const eventOperatorMessage = 'operator_message';
  static const eventOperatorAck = 'operator_message_ack';

  /// Laptop and phone clocks often differ by a few seconds: a message stamped
  /// slightly "in the future" is still accepted (replays are stopped by the
  /// message_id dedupe, not by the clock).
  static const maxClockSkew = Duration(minutes: 5);
  static const maxTextLength = 500;
  static const defaultMaxAge = Duration(minutes: 10);

  static final _uuid = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
    caseSensitive: false,
  );

  static String normalizeSessionId(String id) => id.trim().toLowerCase();

  static OperatorParseResult parse(
    List<int> bytes, {
    required String expectedSessionId,
    DateTime? now,
    Duration maxAge = defaultMaxAge,
  }) {
    final clock = now ?? DateTime.now().toUtc();
    String text;
    try {
      text = utf8.decode(bytes, allowMalformed: false);
    } on Object {
      return const OperatorParseRejected(OperatorRejectReason.malformedEncoding);
    }
    Map<String, dynamic> raw;
    try {
      final decoded = jsonDecode(text);
      if (decoded is! Map<String, dynamic>) {
        return const OperatorParseRejected(OperatorRejectReason.malformedJson);
      }
      raw = decoded;
    } on Object {
      return const OperatorParseRejected(OperatorRejectReason.malformedJson);
    }
    if (raw['schema_version'] != schemaVersion) {
      return const OperatorParseRejected(OperatorRejectReason.badSchemaVersion);
    }
    if (raw['event'] != eventOperatorMessage) {
      return const OperatorParseRejected(OperatorRejectReason.wrongEvent);
    }
    final sessionId = raw['session_id'];
    if (sessionId is! String || !_uuid.hasMatch(sessionId.trim())) {
      return const OperatorParseRejected(OperatorRejectReason.badSessionId);
    }
    if (normalizeSessionId(sessionId) !=
        normalizeSessionId(expectedSessionId)) {
      return const OperatorParseRejected(OperatorRejectReason.crossSession);
    }
    final body = raw['text'];
    if (body is! String) {
      return const OperatorParseRejected(OperatorRejectReason.badText);
    }
    final trimmed = body.trim();
    if (trimmed.isEmpty || trimmed.length > maxTextLength) {
      return const OperatorParseRejected(OperatorRejectReason.badText);
    }
    final tsRaw = raw['ts'];
    if (tsRaw is! String) {
      return const OperatorParseRejected(OperatorRejectReason.badTimestamp);
    }
    final ts = DateTime.tryParse(tsRaw);
    if (ts == null) {
      return const OperatorParseRejected(OperatorRejectReason.badTimestamp);
    }
    final tsUtc = ts.toUtc();
    final age = clock.difference(tsUtc);
    if (age < -maxClockSkew || age > maxAge) {
      return const OperatorParseRejected(OperatorRejectReason.stale);
    }
    final messageIdRaw = raw['message_id'];
    String? messageId;
    String dedupeKey;
    if (messageIdRaw != null) {
      if (messageIdRaw is! String || !_uuid.hasMatch(messageIdRaw.trim())) {
        return const OperatorParseRejected(OperatorRejectReason.badMessageId);
      }
      messageId = messageIdRaw.trim().toLowerCase();
      dedupeKey =
          '${normalizeSessionId(sessionId)}|$eventOperatorMessage|$messageId';
    } else {
      dedupeKey =
          '${normalizeSessionId(sessionId)}|$eventOperatorMessage|$tsRaw';
    }
    return OperatorParseAccepted(
      OperatorMessage(
        sessionId: normalizeSessionId(sessionId),
        text: trimmed,
        timestamp: tsUtc,
        dedupeKey: dedupeKey,
        messageId: messageId,
      ),
    );
  }

  /// Delivery receipt sent back to the helper: ids only, never the text.
  static List<int>? buildAck(OperatorMessage message, {DateTime? now}) {
    final id = message.messageId;
    if (id == null) return null;
    return utf8.encode(jsonEncode({
      'schema_version': schemaVersion,
      'event': eventOperatorAck,
      'session_id': message.sessionId,
      'message_id': id,
      'ts': (now ?? DateTime.now().toUtc()).toUtc().toIso8601String(),
    }));
  }
}

class OperatorMessage {
  const OperatorMessage({
    required this.sessionId,
    required this.text,
    required this.timestamp,
    required this.dedupeKey,
    this.messageId,
  });

  /// Sender's id (for the delivery receipt); null for legacy payloads.
  final String? messageId;

  final String sessionId;
  final String text;
  final DateTime timestamp;
  final String dedupeKey;
}

enum OperatorRejectReason {
  malformedEncoding,
  malformedJson,
  badSchemaVersion,
  wrongEvent,
  badSessionId,
  crossSession,
  badText,
  badTimestamp,
  stale,
  badMessageId,
  duplicate,
}

sealed class OperatorParseResult {
  const OperatorParseResult();
}

class OperatorParseAccepted extends OperatorParseResult {
  const OperatorParseAccepted(this.message);
  final OperatorMessage message;
}

class OperatorParseRejected extends OperatorParseResult {
  const OperatorParseRejected(this.reason);
  final OperatorRejectReason reason;
}
