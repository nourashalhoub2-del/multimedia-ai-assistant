import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/network/retry_policy.dart';

void main() {
  test('bounded delay growth', () {
    const policy = RetryPolicy(maxAttempts: 4);
    expect(policy.delayBeforeAttempt(0), Duration.zero);
    expect(policy.delayBeforeAttempt(1), const Duration(milliseconds: 400));
    expect(policy.delayBeforeAttempt(3), const Duration(milliseconds: 1600));
  });

  test('never retries auth failures', () {
    const policy = RetryPolicy();
    expect(policy.shouldNeverRetryHttpStatus(401), isTrue);
    expect(policy.shouldRetryHttpStatus(503), isTrue);
  });
}