import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:livekit_client/livekit_client.dart'
    show CameraPosition;
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/localization/detector_label_localizer.dart';
import 'package:viewsense_flutter/livekit/livekit_publisher.dart';
import 'package:viewsense_flutter/livekit/livekit_room_port.dart';
import 'package:viewsense_flutter/livekit/livekit_token_client.dart';
import 'package:viewsense_flutter/platform/screen_wake_lock.dart';
import 'package:viewsense_flutter/screens/camera_screen.dart';
import 'package:viewsense_flutter/session/capabilities.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/session/scene_description.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';

import 'helpers.dart' show assistStartScreen;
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
  int failures = 0;
  int calls = 0;
  Completer<(int, Object?)>? firstPending;

  @override
  Future<(int, Object?)> get(Uri uri) async {
    calls++;
    if (calls == 1 && firstPending != null) return firstPending!.future;
    if (failures > 0) { failures--; return (503, <String, Object?>{}); }
    return (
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
  bool noObservation = false;
  int pendingReads = 0;
  bool alwaysPending = false;
  bool noText = false;
  int readCalls = 0;

  @override
  Future<LiveTextReading> readLatestText(
    OwnerSession session,
  ) async {
    readCalls++;
    if (noText) {
      return const LiveTextReading(lines: [], refreshed: true, reasonCode: 'no_readable_text');
    }
    if (alwaysPending || pendingReads > 0) {
      pendingReads--;
      return const LiveTextReading(lines: [], refreshed: false, reasonCode: 'ocr_busy');
    }
    return const LiveTextReading(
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
  }

  @override
  Future<LiveObservation?> latestObservation(OwnerSession session) async {
    calls += 1;
    if (noObservation) return null;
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
  late final capabilities = _Capabilities(streaming: streaming);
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

  SceneDescriber? describer;

  Widget screen({bool isActive = true}) => CameraScreen(
    sceneDescriber: describer,
    gateway: gateway,
    sessionGateway: sessions,
    liveKitPublisher: publisher,
    capabilitiesClient: CapabilitiesClient(
      baseUrl: 'http://192.0.2.10:8000/api/v1/',
      transport: capabilities,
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

/// Start → (first time) permission sheet → Allow and start, using this
/// file's bounded [_settle] (the LiveKit preview spinner never settles).
Future<void> _start(
  WidgetTester tester, {
  bool streaming = false,
  bool microphone = false,
}) async {
  await _tap(tester, const Key('camera-start'));
  if (find.byKey(const Key('consent-sheet-start')).evaluate().isEmpty) return;
  await _tap(tester, const Key('camera-consent-camera'));
  if (microphone) await _tap(tester, const Key('camera-consent-microphone'));
  if (streaming) await _tap(tester, const Key('camera-consent-streaming'));
  await _tap(tester, const Key('consent-sheet-start'));
}

Future<void> _startStreaming(WidgetTester tester) async {
  await _start(tester, streaming: true);
}

void main() {
  test('LiveKit publishes the BACK camera at 720p (720x960 upright) / 12 fps', () {
    final capture = kPublisherRoomOptions.defaultCameraCaptureOptions;
    expect(capture.cameraPosition, CameraPosition.back);
    expect(capture.params.dimensions.width, 960);
    expect(capture.params.dimensions.height, 720);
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

  testWidgets('Read text waits through busy OCR and then reads without a false failure', (tester) async {
    final h = _Harness(streaming: true);
    // The backend now waits for busy OCR itself; the phone retries at most once.
    h.detections.pendingReads = 1;
    await _pump(tester, h);
    await _startStreaming(tester);
    await _tap(tester, const Key('camera-read-text'));
    await _settle(tester);
    expect(h.playback.spoken, ['en:EXIT MAIN HALL', 'ar:خروج']);
  });

  testWidgets('Read text never loops: at most two requests, then one final answer', (tester) async {
    final h = _Harness(streaming: true);
    h.detections.alwaysPending = true;
    await _pump(tester, h);
    await _startStreaming(tester);
    final before = h.detections.readCalls;
    await _tap(tester, const Key('camera-read-text'));
    await _settle(tester);
    expect(h.detections.readCalls - before, lessThanOrEqualTo(2));
    expect(h.playback.spoken, hasLength(1));
  });

  for (final locale in [const Locale('en'), const Locale('ar')]) {
    testWidgets('no text says clearly that there is no text in ${locale.languageCode}', (tester) async {
      final h = _Harness(streaming: true);
      h.detections.noText = true;
      await _pump(tester, h, locale: locale);
      await _startStreaming(tester);
      await _tap(tester, const Key('camera-read-text'));
      await _settle(tester);
      final l10n = lookupAppLocalizations(locale);
      expect(h.playback.spoken, ['${locale.languageCode}:${l10n.readTextNone}']);
    });
  }

  for (final locale in [const Locale('en'), const Locale('ar')]) {
    testWidgets('busy Read text gives an honest pending response in ${locale.languageCode}', (tester) async {
      final h = _Harness(streaming: true);
      h.detections.alwaysPending = true;
      await _pump(tester, h, locale: locale);
      await _startStreaming(tester);
      await _tap(tester, const Key('camera-read-text'));
      await _settle(tester);
      final l10n = lookupAppLocalizations(locale);
      expect(h.playback.spoken, ['${locale.languageCode}:${l10n.readTextPending}']);
    });
  }

  group('session controls match the mode', () {
    testWidgets('Start retries capabilities after backend warm-up', (tester) async {
      final h = _Harness(streaming: true);
      h.capabilities.failures = 1;
      await _pump(tester, h);
      await _startStreaming(tester);
      expect(h.capabilities.calls, 2);
      expect(h.publisher.isConnected, isTrue);
      await _tap(tester, const Key('camera-stop'));
    });

    testWidgets('a late startup failure cannot disable recovered streaming', (tester) async {
      final h = _Harness(streaming: true);
      final pending = Completer<(int, Object?)>();
      h.capabilities.firstPending = pending;
      await _pump(tester, h);
      await _tap(tester, const Key('camera-start'));
      pending.complete((503, <String, Object?>{}));
      await _settle(tester);
      final choice = tester.widget<CheckboxListTile>(find.byKey(const Key('camera-consent-streaming')));
      expect(choice.onChanged, isNotNull);
      expect(h.capabilities.calls, 2);
    });

    testWidgets('local-only server keeps streaming unavailable', (
      tester,
    ) async {
      await _pump(tester, _Harness(streaming: false));
      expect(assistStartScreen, findsOneWidget);
      expect(find.text('Start'), findsOneWidget);
      await _tap(tester, const Key('camera-start'));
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

      await _tap(tester, const Key('camera-start'));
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
        await _start(tester);
        expect(find.text('Local preview active'), findsOneWidget);
        expect(
          find.textContaining('Leaving the screen stops it'),
          findsNothing,
        );
        // The Assist screen carries no long paragraphs; Stop explains itself.
        expect(
          find.textContaining('press Stop or leave the app'),
          findsNothing,
        );
        expect(find.byKey(const Key('camera-stop')), findsOneWidget);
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
    final liveRegion = find.descendant(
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

  testWidgets('Settings silences background speech while retaining helper delivery', (tester) async {
    final h = _Harness(streaming: true);
    await _pump(tester, h);
    await _startStreaming(tester);
    h.preferences.setAnnounceObjects(true);
    Widget app(bool active) => MaterialApp(
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: h.screen(isActive: active)),
    );
    final stops = h.playback.stopCalls;
    await tester.pumpWidget(app(false));
    await _settle(tester);
    expect(h.playback.stopCalls, greaterThan(stops));
    h.playback.spoken.clear();
    h.room.simulateInboundData(utf8.encode(
      '{"schema_version":1,"event":"operator_message","session_id":"$_sessionId",'
      '"text":"Hello from your helper.",'
      '"ts":"${DateTime.now().toUtc().toIso8601String()}"}',
    ));
    await tester.pump(const Duration(seconds: 2));
    await _settle(tester);
    expect(h.playback.spoken, isEmpty);
    expect(h.publisher.operatorInboxMessage.value?.text, 'Hello from your helper.');
    expect(h.publisher.isConnected, isTrue);
    await tester.pumpWidget(app(true));
    await _settle(tester);
    expect(h.playback.spoken, contains('en:Message from your helper: Hello from your helper.'));
    expect(h.sessions.endCalls, 0);
    await _tap(tester, const Key('camera-stop'));
  });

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
      await _start(tester);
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
      expect(assistStartScreen, findsOneWidget);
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

  group('streaming layout: controls never cover the LIVE indicator', () {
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

          final controls = tester.getRect(
            find.byKey(const Key('assist-controls')),
          );
          expect(live.overlaps(stop), isFalse, reason: 'live=$live stop=$stop');
          expect(
            live.overlaps(controls),
            isFalse,
            reason: 'live=$live controls=$controls',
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
          // Full-screen camera: the floating controls sit on the preview.
          expect(viewfinder.contains(stop.center), isTrue);
          if (size.width < size.height) {
            expect(viewfinder.width, size.width);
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
      await _start(tester);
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
      await _start(tester);
      expect(find.byKey(const Key('fake-camera-preview')), findsOneWidget);
      expect(h.wakeLock.calls, isEmpty);
    });
  });
  group('redesigned Assist screen', () {
    final asked = <String>[];
    SceneDescriber fakeDescriber({bool fail = false}) => SceneDescriber(
      ask: (session, question, language) async {
        asked.add('$language:$question');
        if (fail) throw const SessionDataException(SessionDataFailure.unavailable);
        return 'I can see a bottle on the left';
      },
      readText: (session) async {
        if (fail) throw const SessionDataException(SessionDataFailure.unavailable);
        return const [
          LiveOcrLine(
            text: 'EXIT',
            confidence: 0.9,
            bbox: DetectionBoundingBox(xMin: 0, yMin: 0, xMax: 1, yMax: 1),
          ),
        ];
      },
      appearance: (session) async {
        if (fail) throw const SessionDataException(SessionDataFailure.unavailable);
        return const SceneAppearance(
          primaryColour: 'red',
          secondaryColour: 'white',
        );
      },
    );
    const description =
        'I can see a bottle on the left. Text: EXIT. Main colours: red and white.';

    setUp(asked.clear);

    testWidgets('the camera fills the screen with one floating control bar', (
      tester,
    ) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      final viewfinder = tester.getRect(find.byKey(const Key('camera-viewfinder')));
      expect(viewfinder, Offset.zero & const Size(390, 844));
      for (final key in [
        'camera-read-text',
        'voice-hold-to-ask',
        'camera-describe',
        'camera-stop',
        'assist-help',
      ]) {
        expect(find.byKey(Key(key)), findsOneWidget, reason: key);
        final rect = tester.getRect(find.byKey(Key(key)));
        expect(rect.height, greaterThanOrEqualTo(48), reason: key);
      }
      expect(find.byKey(const Key('camera-live-indicator')), findsOneWidget);
      // No long paragraphs on the live screen.
      expect(find.textContaining('180 seconds'), findsNothing);
      expect(find.textContaining('protected session room'), findsNothing);
    });

    testWidgets('Describe shows one full description, speaks it, repeats and closes', (
      tester,
    ) async {
      final h = _Harness(streaming: true)..describer = fakeDescriber();
      await _pump(tester, h);
      await _startStreaming(tester);
      h.playback.spoken.clear();

      await _tap(tester, const Key('camera-describe'));
      expect(asked, ['en:Describe what is in front of me.']);
      expect(find.byKey(const Key('assist-answer-card')), findsOneWidget);
      expect(find.text('Scene description'), findsOneWidget);
      expect(find.text(description), findsOneWidget);
      expect(h.playback.spoken, ['en:$description']);

      await _tap(tester, const Key('answer-repeat'));
      expect(h.playback.spoken, ['en:$description', 'en:$description']);

      await _tap(tester, const Key('answer-close'));
      expect(find.byKey(const Key('assist-answer-card')), findsNothing);
    });

    testWidgets('the answer card hides itself after about 8 seconds', (
      tester,
    ) async {
      final h = _Harness(streaming: true)..describer = fakeDescriber();
      await _pump(tester, h);
      await _startStreaming(tester);
      await _tap(tester, const Key('camera-describe'));
      expect(find.byKey(const Key('assist-answer-card')), findsOneWidget);
      await tester.pump(const Duration(seconds: 7));
      expect(find.byKey(const Key('assist-answer-card')), findsOneWidget);
      await tester.pump(const Duration(seconds: 2));
      await _settle(tester);
      expect(find.byKey(const Key('assist-answer-card')), findsNothing);
    });

    testWidgets('with TalkBack the answer stays until it is closed', (
      tester,
    ) async {
      tester.platformDispatcher.accessibilityFeaturesTestValue =
          const FakeAccessibilityFeatures(accessibleNavigation: true);
      addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
      final h = _Harness(streaming: true)..describer = fakeDescriber();
      await _pump(tester, h);
      await _startStreaming(tester);
      await _tap(tester, const Key('camera-describe'));
      await tester.pump(const Duration(seconds: 20));
      expect(find.byKey(const Key('assist-answer-card')), findsOneWidget);
    });

    testWidgets('Describe failure with no fresh boxes says so instead of inventing a scene', (
      tester,
    ) async {
      final h = _Harness(streaming: true)..describer = fakeDescriber(fail: true);
      h.detections.noObservation = true;
      await _pump(tester, h);
      await _startStreaming(tester);
      await _tap(tester, const Key('camera-describe'));
      expect(
        find.text("I can't describe the scene right now. Try again."),
        findsOneWidget,
      );
    });

    testWidgets('Describe can reuse a fresh displayed box when server parts fail', (tester) async {
      final h = _Harness(streaming: true)..describer = fakeDescriber(fail: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      await _tap(tester, const Key('camera-describe'));
      // The displayed frame's finished OCR ("EXIT") is used too.
      expect(find.textContaining('I can see: bottle.'), findsOneWidget);
      expect(find.textContaining('EXIT'), findsOneWidget);
    });

    testWidgets('Describe without the live stream explains what is needed', (
      tester,
    ) async {
      final h = _Harness(streaming: false)..describer = fakeDescriber();
      await _pump(tester, h);
      await _start(tester);
      await _tap(tester, const Key('camera-describe'));
      expect(asked, isEmpty, reason: 'no backend call without frames');
      expect(find.textContaining('Describe needs the live stream'), findsOneWidget);
    });

    testWidgets('Show boxes setting hides and shows detection boxes', (
      tester,
    ) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h);
      await _startStreaming(tester);
      await tester.pump(const Duration(seconds: 2));
      await _settle(tester);
      expect(find.byKey(const Key('camera-detection-boxes')), findsOneWidget);

      h.preferences.setShowBoxes(false);
      await _settle(tester);
      expect(find.byKey(const Key('camera-detection-boxes')), findsNothing);

      h.preferences.setShowBoxes(true);
      await _settle(tester);
      expect(find.byKey(const Key('camera-detection-boxes')), findsOneWidget);
    });

    testWidgets('every control has a TalkBack label and hint', (tester) async {
      final semantics = tester.ensureSemantics();
      final h = _Harness(streaming: true)..describer = fakeDescriber();
      await _pump(tester, h);
      await _startStreaming(tester);
      for (final (key, label, hint) in [
        ('camera-read-text', 'Read text', 'Reads all text the camera sees, out loud.'),
        ('camera-describe', 'Describe', 'Describes the scene in one answer: objects, text and colours.'),
        ('voice-hold-to-ask', 'Hold to ask', 'Hold while speaking, then release to send. Double tap to start or stop with TalkBack.'),
      ]) {
        final node = tester.getSemantics(find.byKey(Key(key)));
        expect(node.label, label, reason: key);
        expect(node.hint, hint, reason: key);
      }
      expect(
        tester.getSemantics(find.byKey(const Key('camera-stop'))),
        isSemantics(
          label: 'Stop',
          hint: 'Stops the camera and ends this session.',
          isButton: true,
          hasTapAction: true,
        ),
      );
      await _tap(tester, const Key('camera-describe'));
      final liveRegion = find.ancestor(
        of: find.text(description),
        matching: find.byWidgetPredicate(
          (w) => w is Semantics && (w.properties.liveRegion ?? false),
        ),
      );
      expect(liveRegion, findsWidgets);
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      semantics.dispose();
    });

    testWidgets('Arabic mirrors the control bar', (tester) async {
      final h = _Harness(streaming: true);
      await _pump(tester, h, locale: const Locale('ar'));
      await _startStreaming(tester);
      final read = tester.getCenter(find.byKey(const Key('camera-read-text')));
      final ask = tester.getCenter(find.byKey(const Key('voice-hold-to-ask')));
      final describe = tester.getCenter(find.byKey(const Key('camera-describe')));
      expect(read.dx, greaterThan(ask.dx), reason: 'Read text is on the right in RTL');
      expect(describe.dx, lessThan(ask.dx));
      expect(find.text('قراءة النص'), findsOneWidget);
      expect(find.text('وصف'), findsOneWidget);
    });

    for (final (name, size, scale) in [
      ('phone', const Size(390, 844), 1.0),
      ('small phone large text', const Size(320, 568), 2.0),
      ('landscape', const Size(844, 390), 1.0),
    ]) {
      testWidgets('easy mode on a $name: huge Ask, large labelled controls', (
        tester,
      ) async {
        final h = _Harness(streaming: true);
        h.preferences.setEasyMode(true);
        await _pump(tester, h, size: size, textScale: scale);
        await _startStreaming(tester);
        expect(tester.takeException(), isNull, reason: 'no layout overflow');
        final ask = tester.getRect(find.byKey(const Key('voice-hold-to-ask')));
        expect(ask.height, greaterThanOrEqualTo(140));
        for (final key in ['camera-read-text', 'camera-describe', 'camera-stop']) {
          expect(
            tester.getRect(find.byKey(Key(key))).height,
            greaterThanOrEqualTo(64),
            reason: key,
          );
        }
        // No icon-only controls: Help shows its name.
        expect(
          find.descendant(
            of: find.byKey(const Key('assist-help')),
            matching: find.text('How to use'),
          ),
          findsOneWidget,
        );
        final stop = tester.getRect(find.byKey(const Key('camera-stop')));
        expect(stop.bottom, lessThanOrEqualTo(size.height));
      });
    }
  });
}
