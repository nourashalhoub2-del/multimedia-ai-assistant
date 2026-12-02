import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/localization/locale_controller.dart';
import 'package:viewsense_flutter/screens/settings_screen.dart';
import 'package:viewsense_flutter/session/capabilities.dart';

import 'helpers.dart';

Map<String, Object?> report({
  String detector = 'not_configured',
  String ocr = 'not_configured',
  String stt = 'not_configured',
  bool voice = false,
  bool streaming = false,
  Map<String, String>? answerCertification,
}) => {
  'frame_ingestion_enabled': false,
  'voice_questions_enabled': voice,
  'media_streaming_enabled': streaming,
  'answer_provider': 'grounded',
  'answer_languages': ['ar', 'en'],
  'answer_language_certification':
      answerCertification ??
      {'en': 'certified', 'ar': 'draft_provider_only_not_benchmarked'},
  'decoder': {'provider': 'pillow', 'state': 'ready'},
  'object_detection': {'provider': 'yolo_onnx', 'state': detector},
  'ocr': {'provider': 'paddleocr', 'state': ocr},
  'speech_to_text': {'provider': 'none', 'state': stt},
  'text_to_speech': {'provider': 'none', 'state': 'not_configured'},
};

class FakeGet implements JsonGetTransport {
  FakeGet(this.respond);
  final Future<(int, Object?)> Function(Uri uri) respond;
  final List<Uri> calls = [];

  @override
  Future<(int, Object?)> get(Uri uri) {
    calls.add(uri);
    return respond(uri);
  }
}

CapabilitiesClient client(FakeGet transport) => CapabilitiesClient(
  baseUrl: 'http://192.0.2.10:8000/api/v1',
  transport: transport,
);

Future<void> pumpSettings(
  WidgetTester tester,
  CapabilitiesClient capabilities, {
  Locale locale = const Locale('en'),
}) async {
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = const Size(390, 844) * 3.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    LocaleScope(
      controller: LocaleController(locale),
      child: MaterialApp(
        locale: locale,
        supportedLocales: AppLocalizations.supportedLocales,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        home: Scaffold(body: SettingsScreen(capabilitiesClient: capabilities)),
      ),
    ),
  );
  await tester.pumpAndSettle();
  await openMoreSettings(tester);
  await scrollAndTap(tester, find.byKey(const Key('settings-advanced')));
}

void main() {
  test('image-storage capability requires an explicit boolean true', () {
    expect(BackendCapabilities.fromJson(report()).imageStorageEnabled, isFalse);
    for (final value in [false, null, 'true', 1, true]) {
      expect(
        BackendCapabilities.fromJson({
          ...report(),
          'private_image_storage_enabled': value,
        }).imageStorageEnabled,
        value == true,
      );
    }
  });
  group('BackendCapabilities parsing', () {
    test('maps states and keeps unknown values unavailable', () {
      final caps = BackendCapabilities.fromJson(
        report(detector: 'ready', ocr: 'something_new'),
      );
      expect(caps.objectDetection, ComponentAvailability.ready);
      expect(caps.textReading, ComponentAvailability.unavailable);
      expect(caps.answerLanguages, ['ar', 'en']);
    });

    test('voice accepts lazy STT and blocks real unavailable states', () {
      expect(
        BackendCapabilities.fromJson(report(voice: true)).canAskByVoice,
        isFalse,
      );
      expect(
        BackendCapabilities.fromJson(report(stt: 'ready')).canAskByVoice,
        isFalse,
      );
      expect(
        BackendCapabilities.fromJson(report(voice: true, stt: 'ready'))
            .canAskByVoice,
        isTrue,
      );
      expect(
        BackendCapabilities.fromJson(report(voice: true, stt: 'not_loaded'))
            .canAskByVoice,
        isTrue,
      );
      expect(
        BackendCapabilities.fromJson(report(voice: true, stt: 'unavailable'))
            .canAskByVoice,
        isFalse,
      );
    });

    test('a malformed report is rejected', () {
      expect(
        () => BackendCapabilities.fromJson({'object_detection': 'ready'}),
        throwsFormatException,
      );
    });

    test(
      'parses answer certification and does not treat languages as certified',
      () {
        final caps = BackendCapabilities.fromJson(
          report(
            answerCertification: {
              'en': 'certified',
              'ar': 'not_certified_pending_tasks_21_33_34_47',
            },
          ),
        );
        expect(caps.isAnswerGenerationCertified('en'), isTrue);
        expect(caps.isAnswerGenerationCertified('ar'), isFalse);
        expect(caps.answerLanguages, contains('ar'));
      },
    );

    test('missing certification map fails closed', () {
      final json = report();
      json.remove('answer_language_certification');
      final caps = BackendCapabilities.fromJson(json);
      expect(caps.hasAnswerCertificationReport, isFalse);
      expect(caps.isAnswerGenerationCertified('en'), isFalse);
    });
  });

  group('CapabilitiesClient', () {
    test('requests the public endpoint under the configured base', () async {
      final t = FakeGet((_) async => (200, report()));
      await client(t).fetch();
      expect(
        t.calls.single.toString(),
        'http://192.0.2.10:8000/api/v1/capabilities',
      );
    });

    test('maps failures without exposing details', () async {
      Future<CapabilitiesFailure> failure(
        FakeGet t, {
        String base = 'http://192.0.2.10:8000/api/v1/',
      }) async {
        try {
          await CapabilitiesClient(baseUrl: base, transport: t).fetch();
        } on CapabilitiesException catch (e) {
          return e.failure;
        }
        fail('expected a failure');
      }

      expect(
        await failure(FakeGet((_) async => (200, report())), base: ''),
        CapabilitiesFailure.notConfigured,
      );
      expect(
        await failure(FakeGet((_) => Future.error(TimeoutException('x')))),
        CapabilitiesFailure.unavailable,
      );
      expect(
        await failure(FakeGet((_) async => (503, null))),
        CapabilitiesFailure.unavailable,
      );
      expect(
        await failure(FakeGet((_) async => (404, null))),
        CapabilitiesFailure.unavailable,
      );
      expect(
        await failure(FakeGet((_) async => (200, ['not', 'a', 'map']))),
        CapabilitiesFailure.invalidResponse,
      );
      expect(
        await failure(
          FakeGet((_) async => (200, {'frame_ingestion_enabled': true})),
        ),
        CapabilitiesFailure.invalidResponse,
      );
    });
  });

  group('Settings connection panel', () {
    testWidgets('makes no request until the user taps the button', (
      tester,
    ) async {
      final t = FakeGet((_) async => (200, report()));
      await pumpSettings(tester, client(t));
      expect(t.calls, isEmpty);
      await scrollAndTap(tester, find.byKey(const Key('check-connection')));
      expect(t.calls, hasLength(1));
      expect(find.text('Backend reachable.'), findsOneWidget);
      expect(find.text('Object detection'), findsOneWidget);
      expect(find.text('Not set up'), findsNWidgets(2)); // detection and OCR
      expect(find.text('Off'), findsNWidgets(2)); // voice and live streaming
      expect(find.text('Ready'), findsNothing);
    });

    testWidgets('status is announced as a live region', (tester) async {
      await pumpSettings(tester, client(FakeGet((_) async => (503, null))));
      await scrollAndTap(tester, find.byKey(const Key('check-connection')));
      final status = find.byKey(const Key('connection-status'));
      expect(find.textContaining('could not be reached'), findsOneWidget);
      final semantics = tester.getSemantics(status);
      expect(semantics.flagsCollection.isLiveRegion, isTrue);
    });

    testWidgets('a second tap while checking is ignored', (tester) async {
      final gate = Completer<(int, Object?)>();
      final t = FakeGet((_) => gate.future);
      await pumpSettings(tester, client(t));
      await tester.ensureVisible(find.byKey(const Key('check-connection')));
      await tester.tap(find.byKey(const Key('check-connection')));
      await tester.pump();
      await tester.tap(
        find.byKey(const Key('check-connection')),
        warnIfMissed: false,
      );
      await tester.pump();
      expect(t.calls, hasLength(1));
      expect(find.text('Checking the backend…'), findsOneWidget);
      gate.complete((200, report(detector: 'ready')));
      await tester.pumpAndSettle();
      expect(find.text('Ready'), findsOneWidget);
    });

    testWidgets('Arabic texts and RTL', (tester) async {
      await pumpSettings(
        tester,
        client(FakeGet((_) async => (200, report(detector: 'unavailable')))),
        locale: const Locale('ar'),
      );
      await scrollAndTap(tester, find.byKey(const Key('check-connection')));
      expect(find.text('الخادم متاح.'), findsOneWidget);
      expect(find.text('غير متاح'), findsOneWidget);
      expect(
        Directionality.of(
          tester.element(find.byKey(const Key('connection-status'))),
        ),
        TextDirection.rtl,
      );
    });

    testWidgets('the real app without a configured address says so', (
      tester,
    ) async {
      await pumpApp(tester);
      await tapTab(tester, 'nav-settings');
      await openMoreSettings(tester);
      await scrollAndTap(tester, find.byKey(const Key('settings-advanced')));
      await scrollAndTap(tester, find.byKey(const Key('check-connection')));
      expect(
        find.text('No backend address is configured in this build.'),
        findsOneWidget,
      );
    });

    testWidgets('shows answer certification after a successful check', (
      tester,
    ) async {
      await pumpSettings(tester, client(FakeGet((_) async => (200, report()))));
      await scrollAndTap(tester, find.byKey(const Key('check-connection')));
      expect(find.text('Answer languages'), findsOneWidget);
      expect(find.text('Certified for grounded answers'), findsOneWidget);
      expect(find.text('Draft path only — not benchmarked'), findsOneWidget);
    });
  });
}
