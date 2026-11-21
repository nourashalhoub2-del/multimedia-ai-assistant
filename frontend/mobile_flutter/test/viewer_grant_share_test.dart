import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/viewer_grant_client.dart';
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/screens/camera_screen.dart';
import 'package:viewsense_flutter/session/capabilities.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/widgets/viewer_grant_qr.dart';

const _sessionId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const _viewerToken = 'vs_viewer_token_zyxwvutsrqponmlkji';

class _FakeCameraSession implements LocalCameraSession {
  @override
  double get aspectRatio => 4 / 3;

  @override
  Widget buildPreview() => const ColoredBox(color: Colors.black);

  @override
  Future<void> initialize() async {}

  @override
  Future<void> dispose() async {}
}

class _FakeCameraGateway implements LocalCameraGateway {
  @override
  Future<LocalCameraSession> createRearSession() async => _FakeCameraSession();
}

class _FakeOwnerSessionGateway implements OwnerSessionGateway {
  @override
  Future<OwnerSession> create(SessionConsent consent) async => OwnerSession(
    sessionId: _sessionId,
    accessToken: 'owner-token-kept-in-memory',
    expiresAt: DateTime.now().toUtc().add(const Duration(hours: 1)),
    consent: consent,
  );

  @override
  Future<OwnerSession> replaceConsent(
    OwnerSession session,
    SessionConsent consent,
  ) async => session.withConsent(consent);

  @override
  Future<void> end(OwnerSession session) async {}
}

class _NoStreamingCapabilities implements JsonGetTransport {
  @override
  Future<(int, Object?)> get(Uri uri) async => (503, null);
}

class _GrantTransport implements JsonHttpTransport {
  _GrantTransport(this.response);

  final JsonHttpResponse response;
  int calls = 0;

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    calls += 1;
    return response;
  }
}

JsonHttpResponse _created() => const JsonHttpResponse(
  statusCode: 201,
  body: {
    'session_id': _sessionId,
    'credential': {
      'access_token': _viewerToken,
      'token_type': 'bearer',
      'role': 'viewer',
      'credential_id': 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
      'expires_at': '2026-11-18T23:12:30Z',
    },
  },
);

Future<_GrantTransport> _pump(
  WidgetTester tester,
  JsonHttpResponse response,
) async {
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = const Size(390, 844) * 3.0;
  addTearDown(tester.view.reset);
  final transport = _GrantTransport(response);
  await tester.pumpWidget(
    MaterialApp(
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: CameraScreen(
          gateway: _FakeCameraGateway(),
          sessionGateway: _FakeOwnerSessionGateway(),
          capabilitiesClient: CapabilitiesClient(
            baseUrl: 'http://192.0.2.10:8000/api/v1/',
            transport: _NoStreamingCapabilities(),
          ),
          viewerGrantClient: ViewerGrantClient(
            baseUrl: 'http://192.0.2.10:8000/api/v1/',
            transport: transport,
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return transport;
}

Future<void> _tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _startSession(WidgetTester tester) async {
  await _tapVisible(tester, find.byKey(const Key('camera-consent-camera')));
  await _tapVisible(tester, find.byKey(const Key('camera-start')));
}

final _shareMenu = find.byKey(const Key('camera-menu'));

Future<void> _tapShare(WidgetTester tester) async {
  await _tapVisible(tester, _shareMenu);
  await _tapVisible(tester, find.byKey(const Key('camera-share-dashboard')));
}

void main() {
  testWidgets(
    'share button is absent until a session is active, then removed on stop',
    (tester) async {
      await _pump(tester, _created());
      expect(_shareMenu, findsNothing);

      await _startSession(tester);
      expect(_shareMenu, findsOneWidget);

      await tester.tap(find.byKey(const Key('camera-stop')));
      await tester.pumpAndSettle();
      expect(_shareMenu, findsNothing);
    },
  );

  testWidgets(
    'tapping share shows session ID, viewer credential, expiry and warning',
    (tester) async {
      final clipboard = <String>[];
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        (call) async {
          if (call.method == 'Clipboard.setData') {
            clipboard.add((call.arguments as Map)['text'] as String);
          }
          return null;
        },
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          SystemChannels.platform,
          null,
        ),
      );

      final transport = await _pump(tester, _created());
      await _startSession(tester);
      await _tapShare(tester);

      expect(transport.calls, 1);
      expect(find.byKey(const Key('viewer-grant-dialog')), findsOneWidget);
      expect(find.widgetWithText(SelectableText, _sessionId), findsOneWidget);
      expect(find.widgetWithText(SelectableText, _viewerToken), findsOneWidget);
      expect(find.byKey(const Key('viewer-grant-expiry')), findsOneWidget);
      expect(find.byKey(const Key('viewer-grant-qr')), findsOneWidget);
      expect(
        viewerGrantQrPayload(_sessionId, _viewerToken),
        '$_sessionId $_viewerToken',
      );
      expect(find.textContaining('Expires'), findsOneWidget);
      expect(
        find.textContaining(
          'Anyone with this credential can view the live session',
        ),
        findsOneWidget,
      );

      final semantics = tester.ensureSemantics();
      expect(find.bySemanticsLabel('Copy session ID'), findsOneWidget);
      expect(find.bySemanticsLabel('Copy viewer credential'), findsOneWidget);
      semantics.dispose();

      await _tapVisible(
        tester,
        find.byKey(const Key('viewer-grant-copy-session-id')),
      );
      await _tapVisible(
        tester,
        find.byKey(const Key('viewer-grant-copy-credential')),
      );
      expect(clipboard, [_sessionId, _viewerToken]);
      expect(find.text('Copied'), findsNWidgets(2));

      await _tapVisible(tester, find.byKey(const Key('viewer-grant-close')));
      expect(find.byKey(const Key('viewer-grant-dialog')), findsNothing);
      expect(find.text(_viewerToken), findsNothing);
    },
  );

  testWidgets('409 shows the viewer limit message and no dialog', (
    tester,
  ) async {
    await _pump(
      tester,
      const JsonHttpResponse(
        statusCode: 409,
        body: {'error': 'viewer_grant_limit'},
      ),
    );
    await _startSession(tester);
    await _tapShare(tester);

    expect(find.byKey(const Key('viewer-grant-dialog')), findsNothing);
    expect(find.byKey(const Key('camera-share-error')), findsOneWidget);
    expect(
      find.textContaining('maximum number of dashboard viewers'),
      findsOneWidget,
    );
  });

  testWidgets('more menu meets the 56dp tap target and is labelled', (
    tester,
  ) async {
    await _pump(tester, _created());
    await _startSession(tester);
    final size = tester.getSize(_shareMenu);
    expect(size.height, greaterThanOrEqualTo(56));
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
  });
}
