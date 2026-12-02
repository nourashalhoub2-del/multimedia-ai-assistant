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

  test('logging is confined to the content-limited warning diagnostic sink', () {
    final logging = RegExp(r'\b(print|debugPrint|log)\s*\(|developer\.log');
    for (final source in sources) {
      if (source.path == 'lib/diagnostics/warning_diagnostics.dart') {
        expect(logging.allMatches(source.text), hasLength(1));
        expect(source.text, contains("debugPrint('[warnings] \$status')"));
        continue;
      }
      expect(logging.hasMatch(source.text), isFalse, reason: source.path);
    }
  });

  test('LiveKit API secrets are not present in app source', () {
    final secretPattern = RegExp(r'LIVEKIT_API_SECRET|livekit_api_secret', caseSensitive: false);
    for (final source in sources) {
      expect(secretPattern.hasMatch(source.text), isFalse, reason: source.path);
    }
  });

  test('no disk persistence or non-speech upload APIs in app code', () {
    final forbidden = RegExp(
      r'SharedPreferences|FlutterSecureStorage|path_provider|'
      r'writeAsString|writeAsBytes|takePicture|startVideoRecording|'
      r'startImageStream|MultipartRequest|enableAudio:\s*true',
    );
    for (final source in sources) {
      if (source.path.contains('/speech/') || source.path.contains('/api/voice')) {
        continue;
      }
      expect(forbidden.hasMatch(source.text), isFalse, reason: source.path);
    }
  });

  test('access token is referenced only by session and API clients', () {
    final users = sources
        .where((s) => s.text.contains('accessToken'))
        .map((s) => s.path.split('/').last)
        .toSet();
    expect(
      users,
      {'owner_session.dart', 'session_data_client.dart', 'voice_question_client.dart'},
    );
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
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) => Future.error(TimeoutException('slow network'));
}
