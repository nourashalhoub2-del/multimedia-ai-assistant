import 'dart:async';
import 'dart:typed_data';
import 'dart:ui' show SemanticsAction;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/livekit/livekit_publisher.dart';
import 'package:viewsense_flutter/livekit/livekit_room_port.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/screens/camera_screen.dart';
import 'package:viewsense_flutter/session/capabilities.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/speech/proactive_alert_announcer.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';

import 'helpers.dart';
import 'livekit_token_client_test.dart' show FakeJsonHttpTransport;

class _FakeCameraSession implements LocalCameraSession {
  _FakeCameraSession({this.initializeFailure, this.initializeGate});

  final LocalCameraException? initializeFailure;

  /// When set, initialize() waits for it (e.g. an OS permission dialog).
  final Completer<void>? initializeGate;
  int initializeCalls = 0;
  int disposeCalls = 0;

  @override
  double get aspectRatio => 4 / 3;

  // Like the plugin's CameraPreview: sizes itself to the rotated
  // (portrait 3:4) ratio from the width it is given.
  @override
  Widget buildPreview() => const AspectRatio(
    aspectRatio: 3 / 4,
    child: ColoredBox(key: Key('fake-camera-preview'), color: Colors.black),
  );

  @override
  Future<void> initialize() async {
    initializeCalls += 1;
    if (initializeGate case final gate?) await gate.future;
    if (initializeFailure case final failure?) throw failure;
  }

  @override
  Future<void> dispose() async {
    disposeCalls += 1;
  }
}

class _FakeCameraGateway implements LocalCameraGateway {
  _FakeCameraGateway(this.session);

  final _FakeCameraSession session;
  int createCalls = 0;

  @override
  Future<LocalCameraSession> createRearSession() async {
    createCalls += 1;
    return session;
  }
}

class _FakeOwnerSessionGateway implements OwnerSessionGateway {
  _FakeOwnerSessionGateway({
    this.createFailure,
    this.lifetime = const Duration(hours: 1),
    this.replaceFailure,
    this.endFailure,
    this.createGate,
  });

  final SessionException? createFailure;
  final SessionException? replaceFailure;
  final SessionException? endFailure;

  /// When set, create() waits for it (a slow backend).
  final Completer<void>? createGate;
  int createCalls = 0;
  final Duration lifetime;
  final List<SessionConsent> createdConsents = [];
  final List<SessionConsent> replacementConsents = [];
  int endCalls = 0;

  @override
  Future<OwnerSession> create(SessionConsent consent) async {
    createCalls += 1;
    if (createGate case final gate?) await gate.future;
    if (createFailure case final failure?) throw failure;
    createdConsents.add(consent);
    return OwnerSession(
      sessionId: 'server-generated-session',
      accessToken: 'owner-token-kept-in-memory',
      expiresAt: DateTime.now().toUtc().add(lifetime),
      consent: consent,
    );
  }

  @override
  Future<OwnerSession> replaceConsent(
    OwnerSession session,
    SessionConsent consent,
  ) async {
    replacementConsents.add(consent);
    if (replaceFailure case final failure?) throw failure;
    return session.withConsent(consent);
  }

  @override
  Future<void> end(OwnerSession session) async {
    endCalls += 1;
    if (endFailure case final failure?) throw failure;
  }
}

Future<void> _openCamera(
  WidgetTester tester,
  _FakeCameraGateway gateway,
  _FakeOwnerSessionGateway sessions,
) async {
  await pumpApp(tester, cameraGateway: gateway, sessionGateway: sessions);
  await tapTab(tester, 'nav-assist');
}

Future<void> _consentAndStart(WidgetTester tester) async {
  await scrollAndTap(tester, find.byKey(const Key('camera-consent-camera')));
  await scrollAndTap(tester, find.byKey(const Key('camera-start')));
}

Map<String, Object?> _capabilitiesReport({bool streaming = false}) => {
  'frame_ingestion_enabled': false,
  'voice_questions_enabled': false,
  'media_streaming_enabled': streaming,
  'answer_provider': 'grounded',
  'answer_languages': ['en'],
  'answer_language_certification': {'en': 'certified'},
  'decoder': {'provider': 'pillow', 'state': 'ready'},
  'object_detection': {'provider': 'none', 'state': 'not_configured'},
  'ocr': {'provider': 'none', 'state': 'not_configured'},
  'speech_to_text': {'provider': 'none', 'state': 'not_configured'},
  'text_to_speech': {'provider': 'none', 'state': 'not_configured'},
};

class _FakeCapabilitiesGet implements JsonGetTransport {
  _FakeCapabilitiesGet(this.body);

  final Map<String, Object?> body;
  final List<Uri> calls = [];

  @override
  Future<(int, Object?)> get(Uri uri) async {
    calls.add(uri);
    return (200, body);
  }
}

class _UnavailableCapabilitiesGet implements JsonGetTransport {
  @override
  Future<(int, Object?)> get(Uri uri) async => (503, null);
}

class _GatedReconnectTransport implements JsonHttpTransport {
  int calls = 0;
  final reconnectResponse = Completer<JsonHttpResponse>();

  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    calls += 1;
    if (calls == 2) return reconnectResponse.future;
    return const JsonHttpResponse(
      statusCode: 200,
      body: {
        'token': 'jwt',
        'livekit_url': 'wss://lk.example',
        'room_name': 'assist-1',
      },
    );
  }
}

CapabilitiesClient _capabilitiesClient({
  bool streaming = false,
  _FakeCapabilitiesGet? transport,
}) {
  final t =
      transport ??
      _FakeCapabilitiesGet(_capabilitiesReport(streaming: streaming));
  return CapabilitiesClient(
    baseUrl: 'http://192.0.2.10:8000/api/v1/',
    transport: t,
  );
}

Future<void> _pumpCameraScreen(
  WidgetTester tester, {
  required _FakeCameraGateway gateway,
  required _FakeOwnerSessionGateway sessions,
  CapabilitiesClient? capabilitiesClient,
  LiveKitPublisherController? liveKitPublisher,
  SessionDataClient? sessionDataClient,
  ProactiveAlertAnnouncer? warningAnnouncer,
  Locale locale = const Locale('en'),
}) async {
  await tester.pumpWidget(
    MaterialApp(
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: CameraScreen(
          gateway: gateway,
          sessionGateway: sessions,
          capabilitiesClient: capabilitiesClient ?? _capabilitiesClient(),
          liveKitPublisher: liveKitPublisher,
          sessionDataClient: sessionDataClient,
          warningAnnouncer: warningAnnouncer,
          isActive: true,
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('warning banner stays above controls and expires after three seconds', (tester) async {
    final tokens = FakeJsonHttpTransport()..enqueue(const JsonHttpResponse(statusCode: 200, body: {
      'token': 'jwt', 'livekit_url': 'wss://lk.example', 'room_name': 'assist-1',
    }));
    final publisher = LiveKitPublisherController(tokenClient: LiveKitTokenClient(
      baseUrl: 'https://backend.example/api/v1/', transport: tokens), roomPort: FakeLiveKitRoomPort());
    final caps = _capabilitiesReport(streaming: true)..['proactive_alerts_enabled'] = true;
    await _pumpCameraScreen(tester, gateway: _FakeCameraGateway(_FakeCameraSession()),
      sessions: _FakeOwnerSessionGateway(), sessionDataClient: _BannerAlerts(), liveKitPublisher: publisher,
      warningAnnouncer: ProactiveAlertAnnouncer(_BannerPlayback()),
      capabilitiesClient: _capabilitiesClient(transport: _FakeCapabilitiesGet(caps)));
    await scrollAndTap(tester, find.byKey(const Key('camera-consent-camera')));
    await scrollAndTap(tester, find.byKey(const Key('camera-consent-streaming')));
    await tester.ensureVisible(find.byKey(const Key('camera-start')));
    await tester.tap(find.byKey(const Key('camera-start')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    final banner = find.byKey(const Key('automatic-warning-banner'));
    expect(banner, findsOneWidget);
    final box = tester.getRect(banner);
    for (final key in ['camera-stop', 'camera-read-text', 'voice-hold-to-ask']) {
      expect(box.overlaps(tester.getRect(find.byKey(Key(key)))), isFalse);
    }
    await tester.pump(const Duration(milliseconds: 2600));
    expect(banner, findsOneWidget);
    await tester.pump(const Duration(milliseconds: 200));
    expect(banner, findsNothing);
    await tester.pumpWidget(const SizedBox());
    await tester.pump();
  });
  testWidgets('pending warning preferences do not prevent the first alert GET', (tester) async {
    final data = _PendingWarningPreferences();
    final tokens = FakeJsonHttpTransport()..enqueue(const JsonHttpResponse(statusCode: 200, body: {
      'token': 'jwt', 'livekit_url': 'wss://lk.example', 'room_name': 'assist-1',
    }));
    final publisher = LiveKitPublisherController(tokenClient: LiveKitTokenClient(
      baseUrl: 'https://backend.example/api/v1/', transport: tokens), roomPort: FakeLiveKitRoomPort());
    final caps = _capabilitiesReport(streaming: true)..['proactive_alerts_enabled'] = true;
    await _pumpCameraScreen(tester, gateway: _FakeCameraGateway(_FakeCameraSession()),
      sessions: _FakeOwnerSessionGateway(), sessionDataClient: data, liveKitPublisher: publisher,
      capabilitiesClient: _capabilitiesClient(transport: _FakeCapabilitiesGet(caps)));
    await scrollAndTap(tester, find.byKey(const Key('camera-consent-camera')));
    await scrollAndTap(tester, find.byKey(const Key('camera-consent-streaming')));
    await tester.ensureVisible(find.byKey(const Key('camera-start')));
    await tester.tap(find.byKey(const Key('camera-start')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(data.preferences.isCompleted, isFalse);
    expect(data.alertGets, 1);
    expect(data.cursors, [0]);
    data.preferences.complete();
    await tester.pumpWidget(const SizedBox());
    await tester.pump();
  });
  group('image-storage consent', () {
    for (final mode in ['missing', 'disabled', 'enabled', 'failed']) {
      testWidgets('default off with $mode capability', (tester) async {
        final sessions = _FakeOwnerSessionGateway();
        final report = _capabilitiesReport();
        if (mode != 'missing')
          report['private_image_storage_enabled'] = mode == 'enabled';
        await _pumpCameraScreen(
          tester,
          gateway: _FakeCameraGateway(_FakeCameraSession()),
          sessions: sessions,
          capabilitiesClient: CapabilitiesClient(
            baseUrl: 'http://backend/api/v1/',
            transport: mode == 'failed'
                ? _UnavailableCapabilitiesGet()
                : _FakeCapabilitiesGet(report),
          ),
        );
        final tile = tester.widget<SwitchListTile>(
          find.byKey(const Key('camera-consent-image-storage')),
        );
        expect(tile.value, isFalse);
        expect(tile.onChanged != null, mode == 'enabled');
        await _consentAndStart(tester);
        expect(sessions.createdConsents.single.imageStorage, isFalse);
        await scrollAndTap(tester, find.byKey(const Key('camera-stop')));
      });
    }
    for (final locale in [const Locale('en'), const Locale('ar')]) {
      testWidgets(
        'localized accessible opt-in and active revocation ${locale.languageCode}',
        (tester) async {
          final semantics = tester.ensureSemantics();
          final sessions = _FakeOwnerSessionGateway();
          await _pumpCameraScreen(
            tester,
            gateway: _FakeCameraGateway(_FakeCameraSession()),
            sessions: sessions,
            locale: locale,
            capabilitiesClient: _capabilitiesClient(
              transport: _FakeCapabilitiesGet({
                ..._capabilitiesReport(),
                'private_image_storage_enabled': true,
              }),
            ),
          );
          final l10n = AppLocalizations.of(
            tester.element(find.byType(CameraScreen)),
          );
          expect(find.text(l10n.imageStorageExplanation), findsOneWidget);
          expect(l10n.imageStorageExplanation, contains('180'));
          expect(
            Directionality.of(tester.element(find.byType(CameraScreen))),
            locale.languageCode == 'ar' ? TextDirection.rtl : TextDirection.ltr,
          );
          final toggle = find.byKey(const Key('camera-consent-image-storage'));
          await tester.ensureVisible(toggle);
          await tester.pumpAndSettle();
          final node = tester.getSemantics(toggle);
          expect(node.label, contains(l10n.imageStorageConsent));
          expect(node.label, contains(l10n.imageStorageExplanation));
          tester.binding.pipelineOwner.semanticsOwner!.performAction(
            node.id,
            SemanticsAction.tap,
          );
          await tester.pumpAndSettle();
          semantics.dispose();
          expect(tester.widget<SwitchListTile>(toggle).value, isTrue);
          await _consentAndStart(tester);
          expect(sessions.createdConsents.single.imageStorage, isTrue);
          final active = find.byKey(const Key('camera-image-storage-active'));
          await scrollAndTap(tester, active);
          final revoked = sessions.replacementConsents.single;
          expect(revoked.imageStorage, isFalse);
          expect(revoked.camera, isTrue);
          expect(
            revoked.microphone,
            sessions.createdConsents.single.microphone,
          );
          expect(
            revoked.liveStream,
            sessions.createdConsents.single.liveStream,
          );
          expect(tester.widget<SwitchListTile>(active).value, isFalse);
          expect(find.text(l10n.imageStorageRevoked), findsOneWidget);
          expect(sessions.endCalls, 0);
          await scrollAndTap(tester, find.byKey(const Key('camera-stop')));
        },
      );
    }
    testWidgets('failed revocation preserves grant and permits retry', (
      tester,
    ) async {
      final sessions = _FakeOwnerSessionGateway(
        replaceFailure: const SessionException(SessionFailure.unavailable),
      );
      await _pumpCameraScreen(
        tester,
        gateway: _FakeCameraGateway(_FakeCameraSession()),
        sessions: sessions,
        capabilitiesClient: _capabilitiesClient(
          transport: _FakeCapabilitiesGet({
            ..._capabilitiesReport(),
            'private_image_storage_enabled': true,
          }),
        ),
      );
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-image-storage')),
      );
      await _consentAndStart(tester);
      final active = find.byKey(const Key('camera-image-storage-active'));
      await scrollAndTap(tester, active);
      expect(tester.widget<SwitchListTile>(active).value, isTrue);
      final l10n = AppLocalizations.of(
        tester.element(find.byType(CameraScreen)),
      );
      expect(find.text(l10n.imageStorageUpdateFailed), findsOneWidget);
      await scrollAndTap(tester, active);
      expect(sessions.replacementConsents, hasLength(2));
      await scrollAndTap(tester, find.byKey(const Key('camera-stop')));
    });
  });
  group('server streaming gate', () {
    testWidgets('capabilities failure keeps streaming checkbox disabled', (
      tester,
    ) async {
      await _pumpCameraScreen(
        tester,
        gateway: _FakeCameraGateway(_FakeCameraSession()),
        sessions: _FakeOwnerSessionGateway(),
        capabilitiesClient: CapabilitiesClient(
          baseUrl: 'http://192.0.2.10:8000/api/v1/',
          transport: _UnavailableCapabilitiesGet(),
        ),
      );

      final streaming = tester.widget<CheckboxListTile>(
        find.byKey(const Key('camera-consent-streaming')),
      );
      expect(streaming.onChanged, isNull);
    });

    testWidgets(
      'disables streaming consent when media_streaming_enabled is false',
      (tester) async {
        await _pumpCameraScreen(
          tester,
          gateway: _FakeCameraGateway(_FakeCameraSession()),
          sessions: _FakeOwnerSessionGateway(),
          capabilitiesClient: _capabilitiesClient(streaming: false),
        );

        final streaming = tester.widget<CheckboxListTile>(
          find.byKey(const Key('camera-consent-streaming')),
        );
        expect(streaming.onChanged, isNull);
      },
    );

    testWidgets(
      'camera-only start uses local preview and never requests livekit token',
      (tester) async {
        final camera = _FakeCameraSession();
        final gateway = _FakeCameraGateway(camera);
        final sessions = _FakeOwnerSessionGateway();
        final tokenTransport = FakeJsonHttpTransport();
        final publisher = LiveKitPublisherController(
          tokenClient: LiveKitTokenClient(
            baseUrl: 'http://192.0.2.10:8000/api/v1/',
            transport: tokenTransport,
          ),
        );

        await _pumpCameraScreen(
          tester,
          gateway: gateway,
          sessions: sessions,
          capabilitiesClient: _capabilitiesClient(streaming: false),
          liveKitPublisher: publisher,
        );

        await _consentAndStart(tester);

        expect(sessions.createdConsents.single.liveStream, isFalse);
        expect(camera.initializeCalls, 1);
        expect(
          tokenTransport.requests.where(
            (r) => r.uri.path.endsWith('livekit/token'),
          ),
          isEmpty,
        );
      },
    );
  });

  testWidgets('does not touch camera hardware before explicit consent', (
    tester,
  ) async {
    final gateway = _FakeCameraGateway(_FakeCameraSession());
    final sessions = _FakeOwnerSessionGateway();
    await _openCamera(tester, gateway, sessions);

    expect(gateway.createCalls, 0);
    expect(sessions.createdConsents, isEmpty);
    final start = tester.widget<FilledButton>(
      find.byKey(const Key('camera-start')),
    );
    expect(start.onPressed, isNull);
    expect(find.text('Session permissions'), findsOneWidget);
    expect(find.text('Camera'), findsOneWidget);
    expect(find.text('Microphone'), findsOneWidget);
    expect(
      find.text('No photos or videos are captured or saved.'),
      findsNothing,
    );
  });

  testWidgets('explicit consent starts a local preview and stop releases it', (
    tester,
  ) async {
    final session = _FakeCameraSession();
    final gateway = _FakeCameraGateway(session);
    final sessions = _FakeOwnerSessionGateway();
    await _openCamera(tester, gateway, sessions);

    await _consentAndStart(tester);

    expect(gateway.createCalls, 1);
    expect(sessions.createdConsents, hasLength(1));
    expect(sessions.createdConsents.single.camera, isTrue);
    expect(sessions.createdConsents.single.microphone, isFalse);
    expect(sessions.createdConsents.single.liveStream, isFalse);
    expect(session.initializeCalls, 1);
    expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);
    expect(find.text('Local preview active'), findsOneWidget);

    await tester.tap(find.byKey(const Key('camera-stop')));
    await tester.pumpAndSettle();

    expect(session.disposeCalls, 1);
    expect(sessions.replacementConsents.single.camera, isFalse);
    expect(sessions.replacementConsents.single.microphone, isFalse);
    expect(sessions.replacementConsents.single.liveStream, isFalse);
    expect(sessions.endCalls, 1);
    expect(find.text('Session permissions'), findsOneWidget);
    expect(find.byKey(const Key('fake-camera-preview')), findsNothing);
  });

  testWidgets('leaving the Camera tab keeps the session and preview', (
    tester,
  ) async {
    final session = _FakeCameraSession();
    final gateway = _FakeCameraGateway(session);
    final sessions = _FakeOwnerSessionGateway();
    await _openCamera(tester, gateway, sessions);
    await _consentAndStart(tester);

    await tapTab(tester, 'nav-history');
    expect(session.disposeCalls, 0);
    expect(sessions.endCalls, 0);

    await tapTab(tester, 'nav-assist');
    expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);
    expect(gateway.createCalls, 1, reason: 'the same session continues');
  });

  for (final background in [
    AppLifecycleState.hidden,
    AppLifecycleState.paused,
    AppLifecycleState.detached,
  ]) {
    testWidgets(
      'backgrounding ($background) stops preview and requires consent again',
      (tester) async {
        final session = _FakeCameraSession();
        final gateway = _FakeCameraGateway(session);
        final sessions = _FakeOwnerSessionGateway();
        await _openCamera(tester, gateway, sessions);
        await _consentAndStart(tester);

        final transition = tester.binding.handleAppLifecycleStateChanged;
        transition(AppLifecycleState.inactive);
        transition(AppLifecycleState.hidden);
        if (background != AppLifecycleState.hidden) {
          transition(AppLifecycleState.paused);
        }
        if (background == AppLifecycleState.detached) {
          transition(AppLifecycleState.detached);
        }
        await tester.pumpAndSettle();

        expect(session.disposeCalls, 1);
        expect(sessions.replacementConsents.single.camera, isFalse);
        expect(sessions.endCalls, 1);
        // No frames are drawn while hidden/paused; check the UI after resume.
        if (background == AppLifecycleState.paused) {
          transition(AppLifecycleState.hidden);
        }
        if (background != AppLifecycleState.detached) {
          transition(AppLifecycleState.inactive);
        }
        transition(AppLifecycleState.resumed);
        await tester.pumpAndSettle();
        expect(find.text('Session permissions'), findsOneWidget);
        expect(
          gateway.createCalls,
          1,
          reason: 'resume must not restart the camera',
        );
        expect(find.byKey(const Key('fake-camera-preview')), findsNothing);
      },
    );
  }

  testWidgets(
    'focus loss while visible (screenshot toolbar) keeps the preview',
    (tester) async {
      // Reproduced on Samsung A51: the screenshot toolbar takes window focus;
      // Flutter reports `inactive` while the activity is still resumed.
      final session = _FakeCameraSession();
      final gateway = _FakeCameraGateway(session);
      final sessions = _FakeOwnerSessionGateway();
      await _openCamera(tester, gateway, sessions);
      await _consentAndStart(tester);

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pumpAndSettle();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();

      expect(session.disposeCalls, 0);
      expect(sessions.endCalls, 0);
      expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);
      expect(find.byKey(const Key('camera-stop')), findsOneWidget);
    },
  );

  testWidgets(
    'permission dialog (inactive while starting) does not cancel the start',
    (tester) async {
      // Reproduced on Samsung A51: the OS permission dialog made the app
      // inactive during initialize(), which used to cancel the first start.
      final gate = Completer<void>();
      final session = _FakeCameraSession(initializeGate: gate);
      final gateway = _FakeCameraGateway(session);
      final sessions = _FakeOwnerSessionGateway();
      await _openCamera(tester, gateway, sessions);
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-camera')),
      );
      await tester.ensureVisible(find.byKey(const Key('camera-start')));
      await tester.tap(find.byKey(const Key('camera-start')));
      await tester.pump();
      expect(session.initializeCalls, 1);

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pump();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      gate.complete();
      await tester.pumpAndSettle();

      expect(session.disposeCalls, 0);
      expect(sessions.endCalls, 0);
      expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);
      expect(gateway.createCalls, 1, reason: 'one tap must be enough');

      // Real backgrounding still stops and releases everything.
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      await tester.pumpAndSettle();
      expect(session.disposeCalls, 1);
      expect(sessions.endCalls, 1);
    },
  );

  testWidgets('backgrounding during a pending start cancels it', (
    tester,
  ) async {
    final gate = Completer<void>();
    final session = _FakeCameraSession(initializeGate: gate);
    final gateway = _FakeCameraGateway(session);
    final sessions = _FakeOwnerSessionGateway();
    await _openCamera(tester, gateway, sessions);
    await scrollAndTap(tester, find.byKey(const Key('camera-consent-camera')));
    await tester.ensureVisible(find.byKey(const Key('camera-start')));
    await tester.tap(find.byKey(const Key('camera-start')));
    await tester.pump();

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    await tester.pump();
    gate.complete();
    await tester.pumpAndSettle();

    expect(session.disposeCalls, 1);
    expect(sessions.endCalls, 1);
    expect(find.byKey(const Key('fake-camera-preview')), findsNothing);
    expect(find.text('Session permissions'), findsOneWidget);
  });

  for (final (name, size) in [
    ('portrait', const Size(412, 915)),
    ('landscape', const Size(915, 412)),
  ]) {
    testWidgets('$name viewfinder fills the width, crops, keeps Stop visible', (
      tester,
    ) async {
      final session = _FakeCameraSession();
      final gateway = _FakeCameraGateway(session);
      final sessions = _FakeOwnerSessionGateway();
      await pumpApp(
        tester,
        logicalSize: size,
        cameraGateway: gateway,
        sessionGateway: sessions,
      );
      await tapTab(tester, 'nav-assist');
      await _consentAndStart(tester);

      final viewfinder = tester.getRect(
        find.byKey(const Key('camera-viewfinder')),
      );
      final preview = tester.getRect(
        find.byKey(const Key('fake-camera-preview')),
      );
      if (size.height > size.width) {
        expect(viewfinder.height, greaterThan(viewfinder.width));
        expect(viewfinder.height, greaterThanOrEqualTo(size.height * 0.55));
      } else {
        expect(viewfinder.height, greaterThanOrEqualTo(size.height * 0.7));
      }
      // Cover: the 3:4 preview fills the viewfinder in both directions
      // (cropped, never letterboxed) and keeps its own aspect ratio.
      expect(preview.width, greaterThanOrEqualTo(viewfinder.width - 0.5));
      expect(preview.height, greaterThanOrEqualTo(viewfinder.height - 0.5));
      expect(preview.width / preview.height, closeTo(3 / 4, 0.001));

      // Stop is within the visible screen without scrolling.
      final stop = tester.getRect(find.byKey(const Key('camera-stop')));
      expect(stop.top, greaterThanOrEqualTo(0));
      expect(stop.bottom, lessThanOrEqualTo(size.height));
      await tester.tap(find.byKey(const Key('camera-stop')));
      await tester.pumpAndSettle();
      expect(session.disposeCalls, 1);
      expect(sessions.endCalls, 1);
    });
  }

  testWidgets('permission denial is recoverable and honestly reported', (
    tester,
  ) async {
    final session = _FakeCameraSession(
      initializeFailure: const LocalCameraException(LocalCameraFailure.denied),
    );
    final gateway = _FakeCameraGateway(session);
    final sessions = _FakeOwnerSessionGateway();
    await _openCamera(tester, gateway, sessions);

    await _consentAndStart(tester);

    expect(session.disposeCalls, 1);
    expect(find.text('Camera could not start'), findsOneWidget);
    expect(
      find.text(
        'Camera access was denied. You can review the consent and try again.',
      ),
      findsOneWidget,
    );
    expect(find.byKey(const Key('camera-start')), findsOneWidget);
  });

  testWidgets('separate consent flags are sent to the session and publisher', (
    tester,
  ) async {
    final camera = _FakeCameraSession();
    final gateway = _FakeCameraGateway(camera);
    final sessions = _FakeOwnerSessionGateway();
    final room = FakeLiveKitRoomPort();
    final transport = FakeJsonHttpTransport()
      ..enqueue(
        const JsonHttpResponse(
          statusCode: 200,
          body: {
            'token': 'jwt',
            'livekit_url': 'wss://lk.example',
            'room_name': 'assist-1',
          },
        ),
      );
    final publisher = LiveKitPublisherController(
      tokenClient: LiveKitTokenClient(
        baseUrl: 'https://backend.example/api/v1/',
        transport: transport,
      ),
      roomPort: room,
    );
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: CameraScreen(
            gateway: gateway,
            sessionGateway: sessions,
            capabilitiesClient: _capabilitiesClient(streaming: true),
            liveKitPublisher: publisher,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await scrollAndTap(tester, find.byKey(const Key('camera-consent-camera')));
    await scrollAndTap(
      tester,
      find.byKey(const Key('camera-consent-microphone')),
    );
    await scrollAndTap(
      tester,
      find.byKey(const Key('camera-consent-streaming')),
    );
    final start = find.byKey(const Key('camera-start'));
    await tester.ensureVisible(start);
    await tester.pumpAndSettle();
    await tester.tap(start);
    // The fake room has no native video track, so its preview keeps spinning.
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));

    final consent = sessions.createdConsents.single;
    expect(consent.camera, isTrue);
    expect(consent.microphone, isTrue);
    expect(consent.liveStream, isTrue);
    expect(camera.initializeCalls, 0);
    expect(room.cameraEnabled, isTrue);
    expect(room.microphoneEnabled, isTrue);
    expect(find.text('Live stream active'), findsOneWidget);
  });

  testWidgets(
    'disconnected stream shows reconnecting then one Start again action',
    (tester) async {
      final sessions = _FakeOwnerSessionGateway();
      final room = FakeLiveKitRoomPort();
      final transport = _GatedReconnectTransport();
      final publisher = LiveKitPublisherController(
        tokenClient: LiveKitTokenClient(
          baseUrl: 'https://backend.example/api/v1/',
          transport: transport,
        ),
        roomPort: room,
      );
      await _pumpCameraScreen(
        tester,
        gateway: _FakeCameraGateway(_FakeCameraSession()),
        sessions: sessions,
        capabilitiesClient: _capabilitiesClient(streaming: true),
        liveKitPublisher: publisher,
      );
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-camera')),
      );
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-streaming')),
      );
      final start = find.byKey(const Key('camera-start'));
      await tester.ensureVisible(start);
      await tester.tap(start);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));

      room.simulateDisconnected();
      await tester.pump();
      expect(
        find.byKey(const Key('camera-stream-reconnecting')),
        findsOneWidget,
      );
      expect(find.text('Reconnecting live stream…'), findsWidgets);

      transport.reconnectResponse.complete(
        const JsonHttpResponse(statusCode: 401, body: {}),
      );
      await tester.pumpAndSettle();
      expect(
        find.byKey(const Key('camera-stream-disconnected')),
        findsOneWidget,
      );
      expect(
        find.byKey(const Key('camera-stream-start-again')),
        findsOneWidget,
      );
      expect(find.text('Start again'), findsOneWidget);

      final startAgain = find.byKey(const Key('camera-stream-start-again'));
      await tester.ensureVisible(startAgain);
      await tester.tap(startAgain);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(publisher.isConnected, isTrue);
      expect(sessions.createCalls, 2);
    },
  );

  testWidgets(
    'paused live stream reconnects on resume without ending the session',
    (tester) async {
      final sessions = _FakeOwnerSessionGateway();
      final room = FakeLiveKitRoomPort();
      final transport = FakeJsonHttpTransport()
        ..enqueue(
          const JsonHttpResponse(
            statusCode: 200,
            body: {
              'token': 'first',
              'livekit_url': 'wss://lk.example',
              'room_name': 'assist-1',
            },
          ),
        )
        ..enqueue(
          const JsonHttpResponse(
            statusCode: 200,
            body: {
              'token': 'second',
              'livekit_url': 'wss://lk.example',
              'room_name': 'assist-1',
            },
          ),
        );
      final publisher = LiveKitPublisherController(
        tokenClient: LiveKitTokenClient(
          baseUrl: 'https://backend.example/api/v1/',
          transport: transport,
        ),
        roomPort: room,
      );
      await _pumpCameraScreen(
        tester,
        gateway: _FakeCameraGateway(_FakeCameraSession()),
        sessions: sessions,
        capabilitiesClient: _capabilitiesClient(streaming: true),
        liveKitPublisher: publisher,
      );
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-camera')),
      );
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-streaming')),
      );
      final start = find.byKey(const Key('camera-start'));
      await tester.ensureVisible(start);
      await tester.tap(start);
      await tester.pump(const Duration(milliseconds: 300));

      final transition = tester.binding.handleAppLifecycleStateChanged;
      transition(AppLifecycleState.inactive);
      transition(AppLifecycleState.hidden);
      transition(AppLifecycleState.paused);
      await tester.pump(const Duration(milliseconds: 100));
      expect(publisher.phase, LiveKitPublisherPhase.idle);
      expect(sessions.endCalls, 0);

      transition(AppLifecycleState.hidden);
      transition(AppLifecycleState.inactive);
      transition(AppLifecycleState.resumed);
      await tester.pump(const Duration(milliseconds: 300));
      expect(publisher.isConnected, isTrue);
      expect(room.connectCalls, 2);
      expect(sessions.endCalls, 0);
    },
  );

  testWidgets('401 drops the credential and returns to safe consent flow', (
    tester,
  ) async {
    final gateway = _FakeCameraGateway(_FakeCameraSession());
    final sessions = _FakeOwnerSessionGateway(
      createFailure: const SessionException(SessionFailure.unauthorized),
    );
    await _openCamera(tester, gateway, sessions);

    await _consentAndStart(tester);

    expect(gateway.createCalls, 0);
    expect(find.textContaining('no longer authorized'), findsOneWidget);
    expect(find.byKey(const Key('camera-start')), findsOneWidget);
  });

  testWidgets('403 does not open the camera', (tester) async {
    final gateway = _FakeCameraGateway(_FakeCameraSession());
    final sessions = _FakeOwnerSessionGateway(
      createFailure: const SessionException(SessionFailure.forbidden),
    );
    await _openCamera(tester, gateway, sessions);

    await _consentAndStart(tester);

    expect(gateway.createCalls, 0);
    expect(find.textContaining('cannot perform this action'), findsOneWidget);
  });

  testWidgets('server expiry stops preview and drops the owner credential', (
    tester,
  ) async {
    final camera = _FakeCameraSession();
    final gateway = _FakeCameraGateway(camera);
    final sessions = _FakeOwnerSessionGateway(
      lifetime: const Duration(seconds: 1),
    );
    await _openCamera(tester, gateway, sessions);
    await _consentAndStart(tester);

    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();

    expect(camera.disposeCalls, 1);
    expect(find.byKey(const Key('fake-camera-preview')), findsNothing);
    expect(find.textContaining('no longer authorized'), findsOneWidget);
    expect(
      sessions.replacementConsents,
      isEmpty,
      reason: 'an expired credential must be dropped, not reused',
    );
  });

  group('backend failure paths', () {
    for (final (failure, message) in [
      (
        SessionFailure.unavailable,
        'The protected session service is unavailable. Check the connection and try again.',
      ),
      (
        SessionFailure.invalidResponse,
        'The session service returned an unexpected response. Do not start the camera.',
      ),
    ]) {
      testWidgets('$failure at start never opens the camera', (tester) async {
        final gateway = _FakeCameraGateway(_FakeCameraSession());
        final sessions = _FakeOwnerSessionGateway(
          createFailure: SessionException(failure),
        );
        await _openCamera(tester, gateway, sessions);
        await _consentAndStart(tester);

        expect(gateway.createCalls, 0);
        expect(find.text('Camera could not start'), findsOneWidget);
        expect(find.text(message), findsOneWidget);
        expect(find.byKey(const Key('fake-camera-preview')), findsNothing);
      });
    }

    testWidgets('Stop still ends the session when withdrawal fails', (
      tester,
    ) async {
      final session = _FakeCameraSession();
      final gateway = _FakeCameraGateway(session);
      final sessions = _FakeOwnerSessionGateway(
        replaceFailure: const SessionException(SessionFailure.unavailable),
      );
      await _openCamera(tester, gateway, sessions);
      await _consentAndStart(tester);

      await tester.tap(find.byKey(const Key('camera-stop')));
      await tester.pumpAndSettle();

      expect(session.disposeCalls, 1, reason: 'camera released first');
      expect(sessions.endCalls, 1, reason: 'end attempted despite failure');
      expect(find.text('Session permissions'), findsOneWidget);
    });

    testWidgets('unreachable server on Stop never keeps the camera on', (
      tester,
    ) async {
      final session = _FakeCameraSession();
      final gateway = _FakeCameraGateway(session);
      final sessions = _FakeOwnerSessionGateway(
        replaceFailure: const SessionException(SessionFailure.unavailable),
        endFailure: const SessionException(SessionFailure.unavailable),
      );
      await _openCamera(tester, gateway, sessions);
      await _consentAndStart(tester);

      await tester.tap(find.byKey(const Key('camera-stop')));
      await tester.pumpAndSettle();

      expect(session.disposeCalls, 1);
      expect(find.byKey(const Key('fake-camera-preview')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('Stop is idempotent', (tester) async {
      final session = _FakeCameraSession();
      final gateway = _FakeCameraGateway(session);
      final sessions = _FakeOwnerSessionGateway();
      await _openCamera(tester, gateway, sessions);
      await _consentAndStart(tester);

      await tester.tap(find.byKey(const Key('camera-stop')));
      await tester.pump();
      expect(find.byKey(const Key('camera-stop')), findsNothing);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      await tester.pumpAndSettle();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();

      expect(session.disposeCalls, 1);
      expect(sessions.endCalls, 1);
    });
  });

  group('startup races', () {
    testWidgets('duplicate Start taps create one session', (tester) async {
      final createGate = Completer<void>();
      final gateway = _FakeCameraGateway(_FakeCameraSession());
      final sessions = _FakeOwnerSessionGateway(createGate: createGate);
      await _openCamera(tester, gateway, sessions);
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-camera')),
      );
      final start = find.byKey(const Key('camera-start'));
      await tester.ensureVisible(start);
      await tester.tap(start);
      await tester.pump();
      await tester.tap(start, warnIfMissed: false);
      await tester.pump();
      createGate.complete();
      await tester.pumpAndSettle();

      expect(sessions.createCalls, 1);
      expect(gateway.createCalls, 1);
    });

    testWidgets('leaving the tab during session creation still completes it', (
      tester,
    ) async {
      final createGate = Completer<void>();
      final gateway = _FakeCameraGateway(_FakeCameraSession());
      final sessions = _FakeOwnerSessionGateway(createGate: createGate);
      await _openCamera(tester, gateway, sessions);
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-camera')),
      );
      await tester.ensureVisible(find.byKey(const Key('camera-start')));
      await tester.tap(find.byKey(const Key('camera-start')));
      await tester.pump();

      await tester.tap(find.byKey(const Key('nav-history')));
      await tester.pump();
      createGate.complete();
      await tester.pumpAndSettle();

      expect(gateway.createCalls, 1, reason: 'tab switches keep the session');
      expect(sessions.endCalls, 0);
      await tapTab(tester, 'nav-assist');
      expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);
    });

    testWidgets('backgrounding during session creation closes it', (
      tester,
    ) async {
      final createGate = Completer<void>();
      final gateway = _FakeCameraGateway(_FakeCameraSession());
      final sessions = _FakeOwnerSessionGateway(createGate: createGate);
      await _openCamera(tester, gateway, sessions);
      await scrollAndTap(
        tester,
        find.byKey(const Key('camera-consent-camera')),
      );
      await tester.ensureVisible(find.byKey(const Key('camera-start')));
      await tester.tap(find.byKey(const Key('camera-start')));
      await tester.pump();

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      await tester.pump();
      createGate.complete();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();

      expect(gateway.createCalls, 0);
      expect(sessions.endCalls, 1);
      expect(find.text('Session permissions'), findsOneWidget);
    });
  });
}

class _PendingWarningPreferences extends SessionDataClient {
  final preferences = Completer<void>();
  int alertGets = 0;
  final cursors = <int>[];
  @override
  Future<void> setProactiveAlertsEnabled(OwnerSession session, bool enabled) => preferences.future;
  @override
  Future<LiveObservation?> latestObservation(OwnerSession session) async => null;
  @override
  Future<ProactiveAlertBatch> listProactiveAlerts(OwnerSession session, {int afterSequence = 0}) async {
    alertGets++;
    cursors.add(afterSequence);
    return ProactiveAlertBatch(alerts: [], nextSequence: 0, enabled: true);
  }
}

class _BannerAlerts extends _PendingWarningPreferences {
  @override
  Future<void> setProactiveAlertsEnabled(OwnerSession session, bool enabled) async {}
  @override
  Future<ProactiveAlertBatch> listProactiveAlerts(OwnerSession session, {int afterSequence = 0}) async =>
    ProactiveAlertBatch(alerts: ++alertGets == 1 ? [ProactiveAlert(sequence: 1, type: 'closed_door', value: 'door',
      message: 'Door ahead.', timestamp: DateTime.now(), announce: true)] : [], nextSequence: 1, enabled: true);
}

class _BannerPlayback implements AnswerPlaybackPort {
  @override
  bool get isPlaying => false;
  @override
  Future<void> stop() async {}
  @override
  Future<void> playWav(Uint8List wav) async {}
  @override
  Future<void> speakText(String text, {required String languageCode}) async {}
}
