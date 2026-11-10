import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

/// Static privacy guards over lib/: the owner credential must stay in memory
/// and must never be logged; the app has no storage, upload or audio APIs.
void main() {
  final sources = Directory('lib')
      .listSync(recursive: true)
      .whereType<File>()
      .where((f) => f.path.endsWith('.dart'))
      .where((f) => !f.path.replaceAll('\\', '/').contains('/l10n/'))
      .map(
        (f) => (path: f.path.replaceAll('\\', '/'), text: f.readAsStringSync()),
      )
      .toList();

  test('no logging calls anywhere in app code', () {
    final logging = RegExp(r'\b(print|debugPrint|log)\s*\(|developer\.log');
    for (final source in sources) {
      expect(logging.hasMatch(source.text), isFalse, reason: source.path);
    }
  });

  test('no disk persistence, upload or audio APIs in app code', () {
    final forbidden = RegExp(
      r'SharedPreferences|FlutterSecureStorage|path_provider|'
      r'writeAsString|writeAsBytes|File\(|takePicture|startVideoRecording|'
      r'startImageStream|MultipartRequest|enableAudio:\s*true',
    );
    for (final source in sources) {
      expect(forbidden.hasMatch(source.text), isFalse, reason: source.path);
    }
  });

  test('the access token is only referenced by the session client', () {
    final users = sources
        .where((s) => s.text.contains('accessToken'))
        .map((s) => s.path.split('/').last)
        .toSet();
    expect(users, {'owner_session.dart'});
  });

  test(
    'connection timeout maps to unavailable without leaking details',
    () async {
      final gateway = ConfiguredOwnerSessionGateway(
        baseUrl: 'http://192.0.2.1:8000/api/v1/',
        transport: _TimeoutTransport(),
      );
      await expectLater(
        gateway.create(
          const SessionConsent(
            camera: true,
            microphone: false,
            liveStream: false,
          ),
        ),
        throwsA(
          isA<SessionException>().having(
            (e) => e.failure,
            'failure',
            SessionFailure.unavailable,
          ),
        ),
      );
    },
  );
}

class _TimeoutTransport implements JsonHttpTransport {
  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    required Map<String, Object> body,
  }) => Future.error(TimeoutException('slow network'));
}
