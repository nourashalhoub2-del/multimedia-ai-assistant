import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';

class _Transport implements JsonHttpTransport {
  _Transport(this.room);
  final String room;
  @override
  Future<JsonHttpResponse> send({required String method, required Uri uri,
    required Map<String,String> headers, Map<String,Object>? body,
    Map<String,String>? queryParameters}) async => JsonHttpResponse(statusCode: 200,
      body: {'token':'synthetic','room_name':room,'livekit_url':'ws://localhost:7880'});
}

void main() {
  test('strict prototype refuses a successful legacy publisher token response', () async {
    final client=LiveKitTokenClient(baseUrl:'http://localhost:18000/api/v1/',transport:_Transport('assist-synthetic'));
    await expectLater(client.fetchPublisherToken(sessionId:'synthetic',sessionBearer:'synthetic'),
      throwsA(isA<LiveKitTokenException>()));
    final privateClient=LiveKitTokenClient(baseUrl:'http://localhost:18000/api/v1/',transport:_Transport('assist-synthetic-raw'));
    expect((await privateClient.fetchPublisherToken(sessionId:'synthetic',sessionBearer:'synthetic')).roomName,
      'assist-synthetic-raw');
  },skip:!kBackendPrivacyPrototype);
}
