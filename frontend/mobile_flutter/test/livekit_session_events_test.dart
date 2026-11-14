import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/livekit/session_events.dart';

void main() {
  test('encodeQuestionSubmitted is JSON with event type', () {
    final bytes = LiveKitSessionEvents.encodeQuestionSubmitted(
      sessionId: 'abc',
      language: 'en',
      voice: true,
    );
    final map = jsonDecode(utf8.decode(bytes)) as Map<String, dynamic>;
    expect(map['schema_version'], LiveKitSessionEvents.schemaVersion);
    expect(map['event'], LiveKitSessionEvents.eventQuestionSubmitted);
    expect(map['session_id'], 'abc');
    expect(map['voice'], isTrue);
  });
}
