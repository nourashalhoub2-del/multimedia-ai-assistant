import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/livekit/operator_message_receiver.dart';
import 'package:viewsense_flutter/livekit/operator_messages.dart';

final _fixtures = jsonDecode(
  File('../../../tests/fixtures/livekit_data_contract.json').readAsStringSync(),
) as Map<String, dynamic>;

const session = '11111111-1111-4111-8111-111111111111';

void main() {
  test('parses valid operator fixture', () {
    final bytes = utf8.encode(jsonEncode(_fixtures['operator_message_valid']));
    final result = OperatorMessages.parse(
      bytes,
      expectedSessionId: session,
      now: DateTime.utc(2026, 11, 13, 20, 0, 5),
    );
    expect(result, isA<OperatorParseAccepted>());
    final msg = (result as OperatorParseAccepted).message;
    expect(msg.text, 'Please move slightly left');
  });

  test('rejects cross-session fixture', () {
    final bytes = utf8.encode(jsonEncode(_fixtures['operator_message_wrong_session']));
    final result = OperatorMessages.parse(
      bytes,
      expectedSessionId: session,
      now: DateTime.utc(2026, 11, 13, 20, 0, 5),
    );
    expect(result, isA<OperatorParseRejected>());
    expect(
      (result as OperatorParseRejected).reason,
      OperatorRejectReason.crossSession,
    );
  });

  test('message_id changes dedupe key at same ts', () {
    final a = utf8.encode(jsonEncode(_fixtures['operator_message_same_ts_different_id_a']));
    final b = utf8.encode(jsonEncode(_fixtures['operator_message_same_ts_different_id_b']));
    final now = DateTime.utc(2026, 11, 13, 20, 0, 5);
    final ra = OperatorMessages.parse(a, expectedSessionId: session, now: now);
    final rb = OperatorMessages.parse(b, expectedSessionId: session, now: now);
    expect(ra, isA<OperatorParseAccepted>());
    expect(rb, isA<OperatorParseAccepted>());
    final ka = (ra as OperatorParseAccepted).message.dedupeKey;
    final kb = (rb as OperatorParseAccepted).message.dedupeKey;
    expect(ka, isNot(equals(kb)));
  });

  test('receiver dedupes duplicate delivery', () {
    final bytes = utf8.encode(jsonEncode(_fixtures['operator_message_valid']));
    var count = 0;
    final receiver = OperatorMessageReceiver(
      sessionId: session,
      clock: () => DateTime.utc(2026, 11, 13, 20, 0, 5),
      onAccepted: (_) => count += 1,
    );
    receiver.handlePayload(bytes);
    receiver.handlePayload(bytes);
    expect(count, 1);
    receiver.dispose();
    receiver.handlePayload(bytes);
    expect(count, 1);
  });
}
