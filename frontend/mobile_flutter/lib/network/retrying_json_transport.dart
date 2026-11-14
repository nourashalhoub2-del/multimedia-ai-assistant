import '../session/owner_session.dart';
import 'retry_policy.dart';

/// Wraps [JsonHttpTransport] with bounded retries for transient failures (Task 62).
class RetryingJsonHttpTransport implements JsonHttpTransport {
  RetryingJsonHttpTransport(
    this._inner, {
    this.policy = RetryPolicy.apiDefault,
  });

  final JsonHttpTransport _inner;
  final RetryPolicy policy;

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, String>? queryParameters,
    Map<String, Object>? body,
  }) async {
    Object? lastError;
    for (var attempt = 0; attempt < policy.maxAttempts; attempt++) {
      if (attempt > 0) {
        await Future<void>.delayed(policy.delayBeforeAttempt(attempt));
      }
      try {
        final response = await _inner.send(
          method: method,
          uri: uri,
          headers: headers,
          queryParameters: queryParameters,
          body: body,
        );
        if (policy.shouldNeverRetryHttpStatus(response.statusCode)) {
          return response;
        }
        if (policy.shouldRetryHttpStatus(response.statusCode) &&
            attempt < policy.maxAttempts - 1) {
          continue;
        }
        return response;
      } on Object catch (error) {
        lastError = error;
        if (attempt >= policy.maxAttempts - 1 ||
            !policy.shouldRetryTransportError(error)) {
          rethrow;
        }
      }
    }
    throw lastError ?? StateError('retry transport exhausted');
  }
}
