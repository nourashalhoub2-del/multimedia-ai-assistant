import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:livekit_client/livekit_client.dart'
    show CameraPosition, VideoParametersPresets;
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/localization/detector_label_localizer.dart';
import 'package:viewsense_flutter/livekit/livekit_publisher.dart';
import 'package:viewsense_flutter/livekit/live_face_protection.dart';
import 'package:viewsense_flutter/livekit/livekit_room_port.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/platform/screen_wake_lock.dart';
import 'package:viewsense_flutter/screens/camera_screen.dart';
import 'package:viewsense_flutter/session/capabilities.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';

import 'livekit_token_client_test.dart' show FakeJsonHttpTransport;

const _sessionId = '11111111-1111-4111-8111-111111111111';
const _publisherJwt = 'publisher-jwt-never-logged';

class _FakeCameraSession implements LocalCameraSession {
  int disposeCalls = 0;

  @override
  double get aspectRatio => 4 / 3;

  @override
  Widget buildPreview() =>
      const ColoredBox(key: Key('fake-camera-preview'), color: Colors.black);

  @override
  Future<void> initialize() async {}

  @override
  Future<void> dispose() async => disposeCalls += 1;
}

class _FakeCameraGateway implements LocalCameraGateway {
  final session = _FakeCameraSession();
  int createCalls = 0;

  @override
  Future<LocalCameraSession> createRearSession() async {
    createCalls += 1;
    return session;
  }
}

class _FakeOwnerSessionGateway implements OwnerSessionGateway {
  _FakeOwnerSessionGateway({this.lifetime = const Duration(hours: 1)});

  final Duration lifetime;
  int endCalls = 0;

  @override
  Future<OwnerSession> create(SessionConsent consent) async => OwnerSession(
    sessionId: _sessionId,
    accessToken: 'owner-token-kept-in-memory',
    expiresAt: DateTime.now().toUtc().add(lifetime),
    consent: consent,
  );

  @override
  Future<OwnerSession> replaceConsent(
    OwnerSession session,
    SessionConsent consent,
  ) async => session.withConsent(consent);

  @override
  Future<void> end(OwnerSession session) async => endCalls += 1;
}

class _Capabilities implements JsonGetTransport {
  _Capabilities({required this.streaming});

  final bool streaming;

  @override
  Future<(int, Object?)> get(Uri uri) async => (
    200,
    {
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
    },
  );
}

class _FakeWakeLock implements ScreenWakeLock {
  final List<String> calls = [];

  @override
  Future<void> enable() async => calls.add('enable');

  @override
  Future<void> disable() async => calls.add('disable');
}

class _FakeDetectionClient extends SessionDataClient {
  _FakeDetectionClient() : super(baseUrl: 'http://192.0.2.10:8000/api/v1/');

  int calls = 0;

  @override
  Future<LiveTextReading> readLatestText(
    OwnerSession session,
  ) async => const LiveTextReading(
    refreshed: true,
    lines: [
      LiveOcrLine(
        text: 'EXIT',
        confidence: 0.91,
        bbox: DetectionBoundingBox(xMin: 0.1, yMin: 0.1, xMax: 0.5, yMax: 0.2),
        language: 'en',
      ),
      LiveOcrLine(
        text: 'MAIN HALL',
        confidence: 0.87,
        bbox: DetectionBoundingBox(xMin: 0.1, yMin: 0.2, xMax: 0.6, yMax: 0.3),
        language: 'en',
      ),
      LiveOcrLine(
        text: 'خروج',
        confidence: 0.88,
        bbox: DetectionBoundingBox(xMin: 0.1, yMin: 0.3, xMax: 0.5, yMax: 0.4),
        language: 'ar',
      ),
      LiveOcrLine(
        text: 'x',
        confidence: 0.99,
        bbox: DetectionBoundingBox(xMin: 0.1, yMin: 0.5, xMax: 0.2, yMax: 0.6),
      ),
    ],
  );

  @override
  Future<LiveObservation?> latestObservation(OwnerSession session) async {
    calls += 1;
    return LiveObservation(
      observationId: 'frame-$calls',
      capturedAt: DateTime.now().toUtc(),
      detections: const [
        LiveDetection(
          label: 'bottle',
          confidence: 0.82,
          bbox: DetectionBoundingBox(
            xMin: 0.2,
            yMin: 0.2,
            xMax: 0.5,
            yMax: 0.7,
          ),
        ),
      ],
      ocrLines: const [
        LiveOcrLine(
          text: 'EXIT',
          confidence: 0.91,
          bbox: DetectionBoundingBox(
            xMin: 0.55,
            yMin: 0.2,
            xMax: 0.9,
            yMax: 0.4,
          ),
          language: 'en',
        ),
      ],
    );
  }
}

class _FakeAnswerPlayback implements AnswerPlaybackPort {
  final List<String> spoken = [];
  int stopCalls = 0;

  @override
  bool get isPlaying => false;

  @override
  Future<void> playWav(Uint8List wav) async {}

  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    spoken.add('$languageCode:$text');
  }

  @override
  Future<void> stop() async => stopCalls += 1;
}

class _Harness {
  _Harness({
    required this.streaming,
    Object? connectError,
    Duration sessionLifetime = const Duration(hours: 1),
  }) : room = FakeLiveKitRoomPort(connectError: connectError),
       sessions = _FakeOwnerSessionGateway(lifetime: sessionLifetime);

  final bool streaming;
  final FakeLiveKitRoomPort room;
  final gateway = _FakeCameraGateway();
  final _FakeOwnerSessionGateway sessions;
  final wakeLock = _FakeWakeLock();
  final detections = _FakeDetectionClient();
  final playback = _FakeAnswerPlayback();
  final preferences = AppPreferences();
  final tokens = FakeJsonHttpTransport()
    ..enqueue(
      const JsonHttpResponse(
        statusCode: 200,
        body: {
          'token': _publisherJwt,
          'livekit_url': 'ws://192.0.2.10:7880',
          'room_name': 'assist-$_sessionId',
        },
      ),
    )
    ..enqueue(
      const JsonHttpResponse(
        statusCode: 200,
        body: {
          'token': _publisherJwt,
          'livekit_url': 'ws://192.0.2.10:7880',
          'room_name': 'assist-$_sessionId',
        },
      ),
    );
  late final publisher = LiveKitPublisherController(
    tokenClient: LiveKitTokenClient(
      baseUrl: 'http://192.0.2.10:8000/api/v1/',
      transport: tokens,
    ),
    roomPort: room,
  );

  Widget screen({bool isActive = true}) => CameraScreen(
    gateway: gateway,
    sessionGateway: sessions,
    liveKitPublisher: publisher,
    capabilitiesClient: CapabilitiesClient(
      baseUrl: 'http://192.0.2.10:8000/api/v1/',
      transport: _Capabilities(streaming: streaming),
    ),
    wakeLock: wakeLock,
    sessionDataClient: detections,
    answerPlayback: playback,
    preferences: preferences,
    labelLocalizer: DetectorLabelLocalizer.fromMap({'bottle': 'زجاجة'}),
    isActive: isActive,
  );
}

/// Pumps a fixed number of frames: the streaming viewfinder shows an
/// indeterminate spinner (fake track), so pumpAndSettle would never settle.
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

Future<void> _pump(
  WidgetTester tester,
  _Harness h, {
  Size size = const Size(390, 844),
  double textScale = 1.0,
  Locale? locale,
}) async {
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = size * 3.0;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
  await tester.pumpWidget(
    MaterialApp(
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: h.screen()),
    ),
  );
  await _settle(tester);
}

Future<void> _tap(WidgetTester tester, Key key) async {
  final finder = find.byKey(key);
  await tester.ensureVisible(finder);
  await _settle(tester);
  await tester.tap(finder);
  await _settle(tester);
}

Future<void> _startStreaming(WidgetTester tester) async {
  await _tap(tester, const Key('camera-consent-camera'));
  await _tap(tester, const Key('camera-consent-streaming'));
  await _tap(tester, const Key('camera-start'));
}

void main() {
  for (final locale in [const Locale('en'), const Locale('ar')]) {
    testWidgets('live privacy status is accessible and updates ${locale.languageCode}', (tester) async {
      final semantics = tester.ensureSemantics();
      final h = _Harness(streaming: true);
      await _pump(tester, h, locale: locale);
      await _startStreaming(tester);
      final status = find.byKey(const Key('camera-face-privacy-status'));
      await tester.ensureVisible(status);
      await _settle(tester);
      final l10n = AppLocalizations.of(tester.element(status));
      expect(tester.getSemantics(status).label, contains(l10n.liveFacePrivacyShielded));
      final region = tester.widget<Semantics>(find.ancestor(of: status, matching: find.byType(Semantics)).first);
      expect(region.properties.liveRegion, isTrue);
      h.publisher.privacyNotifier.value = LiveFacePrivacyState.active;
      await _settle(tester);
      expect(tester.getSemantics(status).label, contains(l10n.liveFacePrivacyActive));
      h.publisher.privacyNotifier.value = LiveFacePrivacyState.shielded;
      await _settle(tester);
      expect(tester.getSemantics(status).label, contains(l10n.liveFacePrivacyShielded));
      semantics.dispose();
    });
  }
  test('LiveKit publishes the BACK camera at 540p / 12 fps', () {
    final capture = kPublisherRoomOptions.defaultCameraCaptureOptions;
    expect(capture.cameraPosition, CameraPosition.back);
    expect(capture.params.dimensions.width, 960);
    expect(capture.params.dimensions.height, 540);
    expect(capture.maxFrameRate, 12);
  });

  testWidgets('Read text speaks every usable line with its language', (
    tester,
  ) async {
    final h = _Harness(streaming: true);
    await _pump(tester, h);
    await _startStreaming(tester);
    await _tap(tester, const Key('camera-read-text'));
    expect(h.playback.spoken, ['en:EXIT MAIN HALL', 'ar:خروج']);
  });

  testWidgets('Arabic UI reads recognized Arabic without translating mixed text', (tester) async {
    final h = _Harness(streaming: true);
    await _pump(tester, h, locale: const Locale('ar'));
    await _startStreaming(tester);
    await _tap(tester, const Key('camera-read-text'));
    expect(h.playback.spoken, ['en:EXIT MAIN HALL', 'ar:خروج']);
  });

  group('session controls match the mode', () {
    testWidgets('local-only server keeps streaming unavailable', (
      tester,
    ) async {
      await _pump(tester, _Harness(streaming: false));
      expect(find.text('Session permissions'), findsOneWidget);
      expect(find.text('Start'), findsOneWidget);
      final streaming = tester.widget<CheckboxListTile>(
        find.byKey(const Key('camera-consent-streaming')),
      );
      expect(streaming.onChanged, isNull);
    });

    testWidgets('streaming server enables the live stream choice', (
      tester,
    ) async {
      await _pump(tester, _Harness(streaming: true));
      expect(find.text('Start'), findsOneWidget);

      await _tap(tester, const Key('camera-consent-camera'));
      await _tap(tester, const Key('camera-consent-streaming'));
      expect(find.text('Start'), findsOneWidget);

      await _tap(tester, const Key('camera-consent-microphone'));
      expect(
        tester
            .widget<CheckboxListTile>(
              find.byKey(const Key('camera-consent-microphone')),
            )
            .value,
        isTrue,
      );
    });

    testWidgets(
      'local preview active text no longer says leaving the screen stops it',
      (tester) async {
        final h = _Harness(streaming: false);
        await _pump(tester, h);
        await _tap(tester, const Key('camera-consent-camera'));
        await _tap(tester, const Key('camera-start'));
        expect(find.text('Local preview active'), findsOneWidget);
        expect(
          find.textContaining('Leaving the screen stops it'),
          findsNothing,
        );
        expect(
          find.textContaining('press Stop or leave the app'),
          findsOneWidget,
        );
      },
    );
  });

  testWidgets('operator message is shown on the Camera screen as a live region', (
    tester,
  ) async {
    final h = _Harness(streaming: true);
    await _pump(tester, h);
    await _startStreaming(tester);
    expect(h.publisher.isConnected, isTrue);
    expect(find.byKey(const Key('camera-operator-message')), findsNothing);

    h.room.simulateInboundData(
      utf8.encode(
        '{"schema_version":1,"event":"operator_message","session_id":"$_sessionId",'
        '"text":"Hello, I can see your camera now.",'
        '"ts":"${DateTime.now().toUtc().toIso8601String()}"}',
      ),
    );
    await _settle(tester);

    final message = find.byKey(const Key('camera-operator-message'));
    expect(message, findsOneWidget);
    expect(find.text('Message from your helper'), findsOneWidget);
    expect(find.text('Hello, I can see your camera now.'), findsOneWidget);
    final liveRegion = find.ancestor(
      of: message,
      matching: find.byWidgetPredicate(
        (w) => w is Semantics && (w.properties.liveRegion ?? false),
      ),
    );
    expect(liveRegion, findsOneWidget);

    await _tap(tester, const Key('camera-stop'));
    expect(find.text('Hello, I can see your camera now.'), findsNothing);
  });

  testWidgets(
    'live detections poll only while streaming and announcements are opt-in',
    (tester) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);

      expect(h.detections.calls, 1);
      expect(find.text('Detected: bottle · EXIT'), findsOneWidget);
      expect(find.byKey(const Key('camera-detection-boxes')), findsOneWidget);
      expect(h.preferences.announceObjects, isFalse);
      expect(h.playback.spoken, isEmpty);

      h.preferences.setAnnounceObjects(true);
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      await _settle(tester);
      expect(h.playback.spoken, ['en:I can see: bottle. Text: EXIT']);

      await tester.pump(const Duration(seconds: 2));
      await _settle(tester);
      expect(
        h.playback.spoken,
        hasLength(1),
        reason: 'same label is muted for ten seconds',
      );

      await _tap(tester, const Key('camera-stop'));
      final callsAfterStop = h.detections.calls;
      await tester.pump(const Duration(seconds: 3));
      expect(h.detections.calls, callsAfterStop);
    },
  );

  testWidgets(
    'switching tabs keeps the session; backgrounding still stops it',
    (tester) async {
      final h = _Harness(streaming: false);
      tester.view.devicePixelRatio = 3.0;
      tester.view.physicalSize = const Size(390, 844) * 3.0;
      addTearDown(tester.view.reset);
      Widget app({required bool active}) => MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: h.screen(isActive: active)),
      );
      await tester.pumpWidget(app(active: true));
      await _settle(tester);
      await _tap(tester, const Key('camera-consent-camera'));
      await _tap(tester, const Key('camera-start'));
      expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);

      // Another tab selected (CameraScreen stays mounted in the IndexedStack).
      await tester.pumpWidget(app(active: false));
      await _settle(tester);
      await tester.pumpWidget(app(active: true));
      await _settle(tester);
      expect(h.gateway.session.disposeCalls, 0);
      expect(h.sessions.endCalls, 0);
      expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await _settle(tester);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await _settle(tester);
      expect(h.gateway.session.disposeCalls, 1);
      expect(h.sessions.endCalls, 1);
      expect(find.text('Session permissions'), findsOneWidget);
    },
  );

  testWidgets(
    'LiveKit connect failure shows a network message, not a camera one',
    (tester) async {
      final h = _Harness(
        streaming: true,
        connectError: Exception(
          'ws://192.0.2.10:7880/rtc?access_token=$_publisherJwt refused',
        ),
      );
      await _pump(tester, h);
      await _startStreaming(tester);

      expect(find.text('Live stream could not start'), findsOneWidget);
      expect(
        find.textContaining('Could not connect to the live stream server'),
        findsOneWidget,
      );
      expect(
        find.text('The camera could not be opened. Stop and try again.'),
        findsNothing,
      );
      expect(h.sessions.endCalls, 1, reason: 'failed session is closed');
      expect(h.publisher.lastError, isNot(contains(_publisherJwt)));
      expect(h.wakeLock.calls, isEmpty);
    },
  );

  test('publisher wraps connect failures without leaking the token', () async {
    final h = _Harness(
      streaming: true,
      connectError: StateError('access_token=$_publisherJwt'),
    );
    await expectLater(
      h.publisher.start(
        sessionId: _sessionId,
        sessionBearer: 'owner',
        consent: const SessionConsent(
          camera: true,
          microphone: false,
          liveStream: true,
        ),
      ),
      throwsA(isA<LiveKitConnectionException>()),
    );
    expect(h.publisher.lastError, 'LiveKitConnectionException');
    expect(
      const LiveKitConnectionException().toString(),
      isNot(contains(_publisherJwt)),
    );
  });

  group('streaming layout: Stop never covers the LIVE indicator', () {
    for (final (name, size) in [
      ('phone', const Size(390, 844)),
      ('small phone', const Size(320, 568)),
      ('landscape', const Size(844, 390)),
    ]) {
      for (final scale in [1.0, 1.5, 2.0]) {
        testWidgets('$name at text scale $scale', (tester) async {
          final h = _Harness(streaming: true);
          await _pump(tester, h, size: size, textScale: scale);
          await _startStreaming(tester);
          expect(h.publisher.isConnected, isTrue);
          expect(tester.takeException(), isNull, reason: 'no layout overflow');

          final live = tester.getRect(
            find.byKey(const Key('camera-live-indicator')),
          );
          final stop = tester.getRect(find.byKey(const Key('camera-stop')));
          final viewfinder = tester.getRect(
            find.byKey(const Key('camera-viewfinder')),
          );

          expect(live.overlaps(stop), isFalse, reason: 'live=$live stop=$stop');
          expect(
            stop.overlaps(viewfinder),
            isFalse,
            reason: 'Stop is not drawn on the preview',
          );
          expect(
            viewfinder.contains(live.topLeft) &&
                viewfinder.contains(live.bottomRight - const Offset(1, 1)),
            isTrue,
            reason: 'LIVE indicator fully inside the preview',
          );
          expect(stop.height, greaterThanOrEqualTo(48));
          // Reachable without scrolling after start.
          expect(stop.top, greaterThanOrEqualTo(0));
          expect(stop.bottom, lessThanOrEqualTo(size.height));
          if (size.width < size.height) {
            expect(
              stop.width,
              closeTo(viewfinder.width, 0.5),
              reason: 'full width below preview',
            );
            expect(stop.top, greaterThanOrEqualTo(viewfinder.bottom));
          }
        });
      }
    }

    testWidgets('LIVE indicator has its own screen-reader label', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      expect(find.bySemanticsLabel('Live stream active'), findsOneWidget);
      expect(
        tester
            .getSemantics(find.byKey(const Key('camera-live-indicator')))
            .label,
        'Live stream active',
      );
      semantics.dispose();
    });
  });

  group('Stop button is short and consistent', () {
    String stopLabel(WidgetTester tester) => tester
        .widget<Text>(
          find.descendant(
            of: find.byKey(const Key('camera-stop')),
            matching: find.byType(Text),
          ),
        )
        .data!;

    testWidgets('live streaming', (tester) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      expect(find.byKey(const Key('camera-live-indicator')), findsOneWidget);
      expect(stopLabel(tester), 'Stop');
    });

    testWidgets('local preview', (tester) async {
      final h = _Harness(streaming: false);
      await _pump(tester, h);
      await _tap(tester, const Key('camera-consent-camera'));
      await _tap(tester, const Key('camera-start'));
      expect(stopLabel(tester), 'Stop');
    });

    testWidgets('Arabic (DRAFT) label while streaming', (tester) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h, locale: const Locale('ar'));
      await _startStreaming(tester);
      expect(stopLabel(tester), 'إيقاف');
      expect(find.textContaining('زجاجة'), findsOneWidget);
    });
  });

  group('screen wake lock', () {
    testWidgets('held while streaming, released on Stop', (tester) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      expect(h.wakeLock.calls, ['enable']);

      await _tap(tester, const Key('camera-stop'));
      expect(h.wakeLock.calls, ['enable', 'disable']);
    });

    testWidgets('released when the app goes to the background', (tester) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await _settle(tester);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await _settle(tester);
      expect(h.wakeLock.calls, ['enable', 'disable', 'enable']);
    });

    testWidgets('released when the session expires', (tester) async {
      final h = _Harness(
        streaming: true,
        sessionLifetime: const Duration(seconds: 2),
      );
      await _pump(tester, h);
      await _startStreaming(tester);
      expect(h.wakeLock.calls, ['enable']);

      await tester.pump(const Duration(seconds: 3));
      await _settle(tester);
      expect(h.wakeLock.calls, ['enable', 'disable']);
    });

    testWidgets('released when the streaming screen is disposed', (
      tester,
    ) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      expect(h.wakeLock.calls, ['enable']);

      await tester.pumpWidget(const SizedBox.shrink());
      await _settle(tester);
      expect(h.wakeLock.calls, ['enable', 'disable']);
    });

    testWidgets('not used for a local-only preview', (tester) async {
      final h = _Harness(streaming: false);
      await _pump(tester, h);
      await _tap(tester, const Key('camera-consent-camera'));
      await _tap(tester, const Key('camera-start'));
      expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);
      expect(h.wakeLock.calls, isEmpty);
    });
  });
}
