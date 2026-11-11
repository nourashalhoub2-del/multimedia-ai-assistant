import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/livekit/livekit_session_scaffold.dart';

void main() {
  test('unverified room refuses connect', () async {
    const token = LiveKitTokenResponse(
      token: 'jwt',
      url: 'wss://example.invalid',
      roomName: 'room-a',
    );
    final room = UnverifiedLiveKitRoom(token);
    expect(room.roomName, 'room-a');
    expect(room.state, LiveKitConnectionState.idle);
    await expectLater(room.connect(), throwsA(isA<UnsupportedError>()));
    expect(room.state, LiveKitConnectionState.error);
  });
}
