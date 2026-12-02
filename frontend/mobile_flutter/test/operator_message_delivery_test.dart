// Helper -> phone text messages: tolerant of clock differences, acknowledged
// back to the helper (ids only), and spoken without cutting an answer.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/livekit/livekit_publisher.dart';
import 'package:viewsense_flutter/livekit/livekit_room_port.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/livekit/operator_messages.dart';
import 'package:viewsense_flutter/platform/warning_haptics.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';
import 'package:viewsense_flutter/speech/proactive_alert_announcer.dart';

import 'livekit_token_client_test.dart';

const _session = '11111111-1111-4111-8111-111111111111';
const _messageId = '33333333-3333-4333-8333-333333333333';

List<int> _payload(DateTime ts, {String text = 'Step left', String? id = _messageId}) => utf8.encode(jsonEncode({
  'schema_version': 1,
  'event': 'operator_message',
  'session_id': _session,
  'text': text,
  'ts': ts.toUtc().toIso8601String(),
  'message_id': ?id,
}));

class _Playback implements AnswerPlaybackPort {
  bool playing = false;
  int stops = 0;
  final List<String> spoken = [];
  @override
  bool get isPlaying => playing;
  @override
  Future<void> playWav(Uint8List wav) async {}
  @override
  Future<void> speakText(String text, {required String languageCode}) async => spoken.add('$languageCode:$text');
  @override
  Future<void> stop() async => stops++;
}

class _Haptics implements WarningHaptics {
  final List<WarningVibrationPattern> patterns = [];
  @override
  Future<void> vibrate(WarningVibrationPattern pattern) async => patterns.add(pattern);
}

ProactiveAlert _spokenMessage(String text, {String id = 'a'}) => ProactiveAlert(
  sequence: 0, type: 'operator_message', value: id, message: text, spokenMessage: text,
  timestamp: DateTime.now().toUtc(), announce: true, severity: 'information');

void main() {
  group('clock differences between laptop and phone', () {
    final now = DateTime.utc(2026, 12, 1, 12);
    test('a message stamped a few seconds or minutes ahead is accepted', () {
      for (final ahead in [const Duration(seconds: 2), const Duration(minutes: 4)]) {
        final result = OperatorMessages.parse(_payload(now.add(ahead)), expectedSessionId: _session, now: now);
        expect(result, isA<OperatorParseAccepted>(), reason: '$ahead ahead');
      }
    });

    test('far-future or old messages are still rejected', () {
      for (final ts in [now.add(const Duration(minutes: 6)), now.subtract(const Duration(minutes: 11))]) {
        final result = OperatorMessages.parse(_payload(ts), expectedSessionId: _session, now: now);
        expect(result, isA<OperatorParseRejected>());
      }
    });
  });

  test('the delivery receipt carries ids only, matching the shared contract', () {
    final accepted = OperatorMessages.parse(_payload(DateTime.now()), expectedSessionId: _session) as OperatorParseAccepted;
    expect(accepted.message.messageId, _messageId);
    final ack = jsonDecode(utf8.decode(OperatorMessages.buildAck(accepted.message)!)) as Map<String, dynamic>;
    final contract = (jsonDecode(File('../../tests/fixtures/livekit_data_contract.json').readAsStringSync())
        as Map<String, dynamic>)['operator_message_ack_valid'] as Map<String, dynamic>;
    expect(ack.keys.toSet(), contract.keys.toSet());
    expect(ack['event'], 'operator_message_ack');
    expect(ack['message_id'], _messageId);
    expect(ack.containsKey('text'), isFalse);
    // Legacy payloads without an id cannot be acknowledged.
    final legacy = OperatorMessages.parse(_payload(DateTime.now(), id: null), expectedSessionId: _session) as OperatorParseAccepted;
    expect(OperatorMessages.buildAck(legacy.message), isNull);
  });

  test('the phone acknowledges an accepted message once, and not a rejected one', () async {
    final transport = FakeJsonHttpTransport()
      ..enqueue(JsonHttpResponse(statusCode: 200, body: {
        'token': 'jwt', 'livekit_url': 'wss://lk.example', 'room_name': 'assist-1'}));
    final fake = FakeLiveKitRoomPort();
    final publisher = LiveKitPublisherController(
      tokenClient: LiveKitTokenClient(baseUrl: 'https://backend.example/api/v1/', transport: transport),
      roomPort: fake,
    );
    await publisher.start(sessionId: _session, sessionBearer: 'token',
        consent: const SessionConsent(camera: true, microphone: false, liveStream: true));
    fake.publishedData.clear();
    fake.simulateInboundData(_payload(DateTime.now().add(const Duration(seconds: 3))));
    fake.simulateInboundData(_payload(DateTime.now())); // duplicate id
    fake.simulateInboundData(utf8.encode('{"event":"operator_message"}')); // invalid
    await Future<void>.delayed(Duration.zero);
    expect(publisher.operatorInboxMessage.value?.text, 'Step left');
    expect(fake.publishedData, hasLength(1));
    final ack = jsonDecode(utf8.decode(fake.publishedData.single)) as Map<String, dynamic>;
    expect(ack['event'], 'operator_message_ack');
    expect(utf8.decode(fake.publishedData.single), isNot(contains('Step left')));
    await publisher.stop();
  });

  group('spoken like a queued warning', () {
    test('no vibration or tone; spoken now when the audio is free', () async {
      final playback = _Playback();
      final haptics = _Haptics();
      final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics);
      await announcer.announce([_spokenMessage('Message from your helper: Turn around')],
          enabled: true, languageCode: 'en', vibrate: false, playSounds: false);
      expect(haptics.patterns, isEmpty);
      expect(playback.spoken, ['en:Message from your helper: Turn around']);
    });

    test('waits for the answer and never cuts it', () async {
      final playback = _Playback()..playing = true;
      final announcer = ProactiveAlertAnnouncer(playback);
      await announcer.announce([_spokenMessage('رسالة من المساعد: انتظر')],
          enabled: true, languageCode: 'ar', vibrate: false, playSounds: false);
      expect(playback.spoken, isEmpty);
      expect(playback.stops, 0);
      playback.playing = false;
      await announcer.resume();
      expect(playback.spoken, ['ar:رسالة من المساعد: انتظر']);
    });

    test('an Arabic message queued with an English warning keeps its own voice', () async {
      final playback = _Playback()..playing = true;
      final announcer = ProactiveAlertAnnouncer(playback);
      await announcer.announce([ProactiveAlert(sequence: 1, type: 'wall', message: 'Wall close ahead.',
          timestamp: DateTime.now().toUtc(), announce: true)], enabled: true, languageCode: 'en');
      await announcer.announce([_spokenMessage('رسالة من المساعد: انتظر')],
          enabled: true, languageCode: 'ar', vibrate: false, playSounds: false);
      playback.playing = false;
      await announcer.resume();
      expect(playback.spoken, ['en:Wall close ahead.', 'ar:رسالة من المساعد: انتظر']);
    });
  });
}
