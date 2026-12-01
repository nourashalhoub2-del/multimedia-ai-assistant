import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/session/scene_description.dart';
import 'package:viewsense_flutter/speech/voice_selection.dart';

import 'helpers.dart';

class _Camera implements LocalCameraSession {
  int initialized = 0, disposed = 0;
  @override
  double get aspectRatio => 4 / 3;
  @override
  Widget buildPreview() => const ColoredBox(key: Key('rotation-preview'), color: Colors.black);
  @override
  Future<void> initialize() async { initialized++; }
  @override
  Future<void> dispose() async { disposed++; }
}

class _Cameras implements LocalCameraGateway {
  final camera = _Camera();
  @override
  Future<LocalCameraSession> createRearSession() async => camera;
}

class _Sessions implements OwnerSessionGateway {
  int created = 0, ended = 0;
  final gate = Completer<void>();
  bool wait = false;
  @override
  Future<OwnerSession> create(SessionConsent consent) async {
    created++;
    if (wait) await gate.future;
    return OwnerSession(sessionId: 'test-session', accessToken: 'test-only',
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 1)), consent: consent);
  }
  @override
  Future<OwnerSession> replaceConsent(OwnerSession session, SessionConsent consent) async => session.withConsent(consent);
  @override
  Future<void> end(OwnerSession session) async { ended++; }
}

final _owner = OwnerSession(sessionId: 'test-session', accessToken: 'test-only',
    expiresAt: DateTime.utc(2100), consent: const SessionConsent(camera: true, microphone: false, liveStream: true));

LiveObservation _observation({Duration age = Duration.zero, String label = 'door'}) => LiveObservation(
    observationId: 'test-capture', capturedAt: DateTime.now().toUtc().subtract(age),
    detections: [LiveDetection(label: label, confidence: .41,
        bbox: const DetectionBoundingBox(xMin: .1, yMin: .1, xMax: .7, yMax: .9))]);

class _Client extends SessionDataClient {
  int forcedOcr = 0;
  @override
  Future<LiveObservation?> latestObservation(OwnerSession session) async => _observation();
  @override
  Future<LiveTextReading> readLatestText(OwnerSession session) async {
    forcedOcr++;
    throw StateError('Describe must not trigger a new OCR run');
  }
  @override
  Future<SceneAppearance> latestAppearance(OwnerSession session) async => const SceneAppearance(primaryColour: 'white');
  @override
  Future<QuestionAnswer> askQuestion(OwnerSession session, {required String questionText,
      required String language, String? clientRequestId}) async => QuestionAnswer(
          answerId: 'test-answer', sessionId: session.sessionId, questionText: questionText,
          answerText: 'I have no camera view.', language: language,
          answerUncertaintyLevel: 'high', evidenceCount: 0, createdAt: DateTime.now().toUtc());
}

void main() {
  for (final starting in [false, true]) {
    testWidgets('rotation preserves ${starting ? 'starting' : 'active'} camera session', (tester) async {
      final cameras = _Cameras();
      final sessions = _Sessions()..wait = starting;
      await pumpApp(tester, cameraGateway: cameras, sessionGateway: sessions);
      await startAssist(tester, settle: !starting);
      for (final size in [const Size(844, 390), const Size(390, 844)]) {
        tester.view.physicalSize = size * 3;
        if (starting) {
          await tester.pump();
          await tester.pump(const Duration(milliseconds: 16));
        } else {
          await tester.pumpAndSettle();
        }
        if (!starting) expect(assistStartScreen, findsNothing);
        expect(sessions.created, 1);
        expect(sessions.ended, 0);
        expect(cameras.camera.disposed, 0);
      }
      if (starting) {
        sessions.gate.complete();
        await tester.pumpAndSettle();
      }
      expect(find.byKey(const Key('rotation-preview')), findsOneWidget);
      expect(cameras.camera.initialized, 1);
      await tester.pumpWidget(const SizedBox());
      await tester.pumpAndSettle();
      expect(sessions.ended, 1);
    });
  }

  testWidgets('Describe returns the ready object answer despite hung optional enrichment', (tester) async {
    final describer = SceneDescriber(ask: (_, _, _) async => 'A door is on the left.',
        readText: (_) => Completer<List<LiveOcrLine>>().future,
        appearance: (_) => Completer<SceneAppearance>().future);
    String? result;
    unawaited(describer.describe(_owner, l10n: lookupAppLocalizations(const Locale('en')), language: 'en')
        .then((value) => result = value));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 501));
    expect(result, 'A door is on the left.');
  });

  test('missing grounded evidence uses only a fresh displayed detection', () async {
    final describer = SceneDescriber(ask: (_, _, _) async => '',
        readText: (_) async => [], appearance: (_) async => throw StateError('unavailable'));
    final en = lookupAppLocalizations(const Locale('en'));
    expect(await describer.describe(_owner, l10n: en, language: 'en', observation: _observation()),
        'I can see: door.');
    expect(await describer.describe(_owner, l10n: en, language: 'en',
        observation: _observation(age: const Duration(seconds: 4))), isNull);
  });

  test('production Describe reuses cached OCR and fresh boxes when the question has no evidence', () async {
    final client = _Client();
    final result = await SceneDescriber.fromClient(client).describe(_owner,
        l10n: lookupAppLocalizations(const Locale('en')), language: 'en', observation: _observation());
    expect(result, 'I can see: door. Main colour: white.');
    expect(client.forcedOcr, 0);
  });

  for (final label in ['closed door', 'open door']) {
    test('Describe fallback uses generic door wording for detector label $label', () async {
      final describer = SceneDescriber(ask: (_, _, _) async => '', readText: (_) async => [],
          appearance: (_) async => throw StateError('unavailable'));
      expect(await describer.describe(_owner, l10n: lookupAppLocalizations(const Locale('en')),
          language: 'en', observation: _observation(label: label)), 'I can see: door.');
    });
  }

  testWidgets('an unresponsive question has a deadline and uses the latest overlay', (tester) async {
    final describer = SceneDescriber(ask: (_, _, _) => Completer<String>().future,
        readText: (_) async => [], appearance: (_) async => throw StateError('unavailable'));
    String? result;
    unawaited(describer.describe(_owner, l10n: lookupAppLocalizations(const Locale('en')),
        language: 'en', observationNow: _observation).then((value) => result = value));
    await tester.pump();
    await tester.pump(const Duration(seconds: 6, milliseconds: 1));
    expect(result, 'I can see: door.');
  });

  test('boxes expire promptly and voice metadata identifies network-only voices', () {
    final observation = _observation(age: const Duration(seconds: 4));
    expect(freshOverlayObservation(observation, DateTime.now()), isFalse);
    final voices = rankVoices([
      {'name': 'cloud-neural', 'locale': 'en-US', 'quality': 500, 'network_required': '1'},
      {'name': 'device', 'locale': 'en-US', 'quality': 300, 'network_required': false},
    ], 'en');
    expect(automaticVoice(voices).name, 'device');
  });
}
