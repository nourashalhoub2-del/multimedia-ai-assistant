import '../session/owner_session.dart';
import 'pending_question_queue.dart';
import 'session_data_client.dart';

/// HTTP Q&A client with bounded pending-question queue (Task 62).
class ResilientSessionDataClient {
  ResilientSessionDataClient({
    SessionDataClient? inner,
    PendingQuestionQueue? queue,
  })  : _inner = inner ?? SessionDataClient(),
        pending = queue ?? PendingQuestionQueue();

  final SessionDataClient _inner;
  final PendingQuestionQueue pending;

  Future<List<FramePreview>> listFrames(OwnerSession session, {int limit = 20, String? cursor}) =>
      _inner.listFrames(session, limit: limit, cursor: cursor);

  Future<List<HistoryEntry>> listHistory(OwnerSession session, {int limit = 20, String? cursor}) =>
      _inner.listHistory(session, limit: limit, cursor: cursor);

  Future<QuestionAnswer> askQuestion(
    OwnerSession session, {
    required String questionText,
    required String language,
  }) =>
      _inner.askQuestion(
        session,
        questionText: questionText,
        language: language,
      );

  /// Submit or queue when unavailable / rate-limited (never queue auth errors).
  Future<QuestionSubmitOutcome> askQuestionResilient(
    OwnerSession session, {
    required String questionText,
    required String language,
  }) async {
    try {
      final answer = await _inner.askQuestion(
        session,
        questionText: questionText,
        language: language,
      );
      return QuestionSubmitOutcome.delivered(answer);
    } on SessionDataException catch (error) {
      if (error.failure == SessionDataFailure.unavailable ||
          error.failure == SessionDataFailure.rateLimited) {
        final queued = pending.enqueue(questionText: questionText, language: language);
        return QuestionSubmitOutcome.queued(queued, error.failure);
      }
      return QuestionSubmitOutcome.failed(error.failure, error.retryAfter);
    }
  }

  /// Flush at most [maxItems] pending questions (newest dropped when queue full).
  Future<List<QuestionSubmitOutcome>> flushPending(
    OwnerSession session, {
    int maxItems = 3,
  }) async {
    final results = <QuestionSubmitOutcome>[];
    for (var i = 0; i < maxItems && pending.peek() != null; i++) {
      final item = pending.peek()!;
      try {
        final answer = await _inner.askQuestion(
          session,
          questionText: item.questionText,
          language: item.language,
          clientRequestId: item.clientRequestId,
        );
        pending.removeFirst();
        results.add(QuestionSubmitOutcome.delivered(answer));
      } on SessionDataException catch (error) {
        if (error.failure == SessionDataFailure.unauthorized ||
            error.failure == SessionDataFailure.forbidden ||
            error.failure == SessionDataFailure.sessionMismatch) {
          pending.clear();
          results.add(QuestionSubmitOutcome.failed(error.failure, error.retryAfter));
          break;
        }
        results.add(QuestionSubmitOutcome.stillPending(item, error.failure));
        break;
      }
    }
    return results;
  }
}

sealed class QuestionSubmitOutcome {
  const QuestionSubmitOutcome();

  factory QuestionSubmitOutcome.delivered(QuestionAnswer answer) = DeliveredOutcome;
  factory QuestionSubmitOutcome.queued(PendingQuestion item, SessionDataFailure reason) =
      QueuedOutcome;
  factory QuestionSubmitOutcome.failed(SessionDataFailure failure, Duration? retryAfter) =
      FailedOutcome;
  factory QuestionSubmitOutcome.stillPending(PendingQuestion item, SessionDataFailure reason) =
      StillPendingOutcome;
}

class DeliveredOutcome extends QuestionSubmitOutcome {
  DeliveredOutcome(this.answer);
  final QuestionAnswer answer;
}

class QueuedOutcome extends QuestionSubmitOutcome {
  QueuedOutcome(this.item, this.reason);
  final PendingQuestion item;
  final SessionDataFailure reason;
}

class FailedOutcome extends QuestionSubmitOutcome {
  FailedOutcome(this.failure, this.retryAfter);
  final SessionDataFailure failure;
  final Duration? retryAfter;
}

class StillPendingOutcome extends QuestionSubmitOutcome {
  StillPendingOutcome(this.item, this.reason);
  final PendingQuestion item;
  final SessionDataFailure reason;
}