/// Bounded HTTP retry policy (Task 62). No infinite loops.
class RetryPolicy {
  const RetryPolicy({
    this.maxAttempts = 3,
    this.baseDelay = const Duration(milliseconds: 400),
    this.maxDelay = const Duration(seconds: 8),
  }) : assert(maxAttempts >= 1 && maxAttempts <= 8);

  final int maxAttempts;
  final Duration baseDelay;
  final Duration maxDelay;

  static const apiDefault = RetryPolicy(maxAttempts: 3);

  Duration delayBeforeAttempt(int attemptIndex) {
    if (attemptIndex <= 0) return Duration.zero;
    final scaled = baseDelay * (1 << (attemptIndex - 1));
    return scaled > maxDelay ? maxDelay : scaled;
  }

  bool shouldRetryHttpStatus(int statusCode) {
    if (statusCode == 429) return true;
    if (statusCode >= 500 && statusCode < 600) return true;
    return false;
  }

  bool shouldRetryTransportError(Object error) => true;

  bool shouldNeverRetryHttpStatus(int statusCode) {
    return statusCode == 401 ||
        statusCode == 403 ||
        statusCode == 404 ||
        statusCode == 422 ||
        statusCode == 400;
  }
}