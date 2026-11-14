import 'event_dedupe.dart';
import 'operator_messages.dart';

/// Inbox for operator LiveKit data messages (Task 51). Not authoritative auth.
class OperatorMessageReceiver {
  OperatorMessageReceiver({
    required String sessionId,
    this.onAccepted,
    this.maxAge = OperatorMessages.defaultMaxAge,
    DateTime Function()? clock,
    int dedupeCapacity = 256,
  })  : _sessionId = OperatorMessages.normalizeSessionId(sessionId),
        _clock = clock ?? (() => DateTime.now().toUtc()),
        _dedupe = EventDedupe(maxSize: dedupeCapacity);

  final String _sessionId;
  final void Function(OperatorMessage message)? onAccepted;
  final Duration maxAge;
  final DateTime Function() _clock;
  final EventDedupe _dedupe;
  bool _disposed = false;

  void handlePayload(List<int> bytes) {
    if (_disposed) return;
    final result = OperatorMessages.parse(
      bytes,
      expectedSessionId: _sessionId,
      now: _clock(),
      maxAge: maxAge,
    );
    if (result is OperatorParseRejected) return;
    final msg = (result as OperatorParseAccepted).message;
    if (!_dedupe.accept(msg.dedupeKey)) return;
    onAccepted?.call(msg);
  }

  void dispose() {
    _disposed = true;
    _dedupe.reset();
  }
}
