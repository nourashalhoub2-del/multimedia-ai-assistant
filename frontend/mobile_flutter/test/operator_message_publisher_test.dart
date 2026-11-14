import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/livekit/livekit_publisher.dart';
import 'package:viewsense_flutter/livekit/livekit_room_port.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

import 'livekit_token_client_test.dart';

void main() {
  test('publisher delivers operator message via fake room port', () async {
    final transport = FakeJsonHttpTransport();
    transport.enqueue(
      JsonHttpResponse(
        statusCode: 200,
        body: {
          'token': 'jwt',
          'livekit_url': 'wss://lk.example',
          'room_name': 'assist-1',
        },
      ),
    );
    final fake = FakeLiveKitRoomPort();
    final publisher = LiveKitPublisherController(
      tokenClient: LiveKitTokenClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: transport,
      ),
      roomPort: fake,
    );
    const consent = SessionConsent(
      camera: true,
      microphone: false,
      liveStream: true,
    );
    await publisher.start(
      sessionId: '11111111-1111-4111-8111-111111111111',
      sessionBearer: 'token',
      consent: consent,
    );
    expect(publisher.isConnected, isTrue);
    final payload = utf8.encode(
      '{"schema_version":1,"event":"operator_message",'
      '"session_id":"11111111-1111-4111-8111-111111111111",'
      '"text":"Step left","ts":"${DateTime.now().toUtc().toIso8601String()}"}',
    );
    fake.simulateInboundData(payload);
    expect(publisher.operatorInboxMessage.value?.text, 'Step left');
    await publisher.stop();
    expect(publisher.operatorInboxMessage.value, isNull);
  });
}
