import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/api/proactive_alert_poller.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/localization/locale_controller.dart';
import 'package:viewsense_flutter/localization/detector_label_localizer.dart';
import 'package:viewsense_flutter/screens/settings_screen.dart';
import 'package:viewsense_flutter/platform/warning_haptics.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';
import 'package:viewsense_flutter/speech/proactive_alert_announcer.dart';
import 'package:viewsense_flutter/speech/warning_sounds.dart';
import 'package:viewsense_flutter/widgets/proactive_alert_banner.dart';
import 'package:viewsense_flutter/localization/alert_message_localizer.dart';

import 'helpers.dart';

void main() {
  for (final language in ['en', 'ar']) {
    test('door crop-state wording $language has explicit closed open and generic outcomes', () {
      for (final state in ['closed door', 'open door', 'door']) {
        final alert = ProactiveAlert(sequence: 1, type: 'closed_door', value: state,
          message: 'Door ahead.', timestamp: DateTime.now(), announce: true);
        final expected = language == 'ar'
          ? {'closed door': 'باب مغلق أمامك.', 'open door': 'باب مفتوح أمامك.', 'door': 'باب أمامك.'}
          : {'closed door': 'Closed door ahead.', 'open door': 'Open door ahead.', 'door': 'Door ahead.'};
        expect(localizedAlertMessage(alert, language), expected[state]);
      }
      final legacy = ProactiveAlert(sequence: 1, type: 'closed_door', value: 'closed door',
        message: 'Door ahead.', uncertain: true, timestamp: DateTime.now(), announce: true);
      expect(localizedAlertMessage(legacy, language), language == 'ar' ? 'باب أمامك.' : 'Door ahead.');
    });
  }
  for (final language in ['en', 'ar']) {
    testWidgets('door information banner $language is not labeled as a warning', (tester) async {
      final alert = ProactiveAlert(sequence: 1, type: 'closed_door', value: 'open door',
        message: 'Open door ahead.', timestamp: DateTime.now(), announce: true, severity: 'information');
      await tester.pumpWidget(MaterialApp(locale: Locale(language),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: ProactiveAlertBanner(alert: alert))));
      expect(find.text(language == 'ar' ? 'معلومة' : 'Information'), findsOneWidget);
      expect(find.text(language == 'ar' ? 'تحذير' : 'Warning'), findsNothing);
      expect(tester.getSemantics(find.byType(ProactiveAlertBanner)).flagsCollection.isLiveRegion, isTrue);
    });
  }
  for (final language in ['en', 'ar']) {
    testWidgets('warning banner $language is red high contrast and localized', (tester) async {
      final alert = ProactiveAlert(sequence: 1, type: 'closed_door', value: 'closed door',
        message: 'Closed door ahead.', timestamp: DateTime.now(), announce: true);
      await tester.pumpWidget(MaterialApp(locale: Locale(language),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: ProactiveAlertBanner(alert: alert))));
      final container = tester.widget<Container>(find.byKey(const Key('automatic-warning-banner')));
      expect((container.decoration as BoxDecoration).color, const Color(0xFFB71C1C));
      final phrase = language == 'ar' ? 'باب مغلق أمامك.' : 'Closed door ahead.';
      expect(find.text(phrase), findsOneWidget);
      expect(tester.widget<Text>(find.text(phrase)).style?.color, Colors.white);
      expect(Directionality.of(tester.element(find.text(phrase))), language == 'ar' ? TextDirection.rtl : TextDirection.ltr);
    });
  }
  test('GET response preserves announce and enabled through polling to output and advances cursor once', () async {
    final previousPrint = debugPrint;
    final diagnostics = <String>[];
    debugPrint = (String? message, {int? wrapWidth}) { if (message != null) diagnostics.add(message); };
    addTearDown(() => debugPrint = previousPrint);
    final events = <String>[];
    final haptics = _Haptics();
    final playback = _Playback(events: events);
    final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics, sounds: _Sounds(events));
    final transport = _AlertHttp();
    final client = SessionDataClient(baseUrl: 'https://backend.example/api/v1/', transport: transport);
    void Function()? tick;
    final dispatched = Completer<void>();
    final poller = ProactiveAlertPoller(client.listProactiveAlerts, (alerts) {
      announcer.announce(alerts, enabled: true, languageCode: 'en')
        .then((_) => dispatched.complete(), onError: dispatched.completeError);
    }, schedule: (_, callback) { tick = callback; return _PollHandle(); });
    final session = OwnerSession(sessionId: 'test-session', accessToken: 'private-test-token',
      expiresAt: DateTime.now().add(const Duration(hours: 1)),
      consent: const SessionConsent(camera: true, microphone: false, liveStream: true));
    poller.start(session);
    await dispatched.future;
    expect(events, ['tone:door', 'speak']);
    expect(haptics.patterns, [WarningVibrationPattern.doorTwoShort]);
    expect(playback.spoken, ['en:Closed door ahead.']);
    tick!();
    await Future<void>.delayed(Duration.zero);
    expect(transport.cursors, ['0', '1']);
    expect(playback.spoken, hasLength(1));
    expect(diagnostics.join(' '), contains('received type=closed_door announce=true'));
    expect(diagnostics.join(' '), contains('dispatch played'));
    expect(diagnostics.join(' '), isNot(contains('private-test-token')));
    expect(diagnostics.join(' '), isNot(contains('test-session')));
    expect(diagnostics.join(' '), isNot(contains('Closed door ahead.')));
    poller.stop();
  });
  for (final value in ['closed door', 'open door', 'door']) {
    test('spoken door information $value has no tone or vibration', () async {
      final playback = _Playback();
      final haptics = _Haptics();
      final events = <String>[];
      final announcer = ProactiveAlertAnnouncer(playback, sounds: _Sounds(events), haptics: haptics);
      final alert = ProactiveAlert(sequence: 1, type: 'closed_door', value: value,
        message: 'Door information', timestamp: DateTime.now(), announce: true, severity: 'information');
      await announcer.announce([alert], enabled: true, languageCode: 'ar');
      expect(haptics.patterns, isEmpty);
      expect(events, isEmpty);
      expect(playback.spoken.single, {
        'closed door': 'ar:باب مغلق أمامك.', 'open door': 'ar:باب مفتوح أمامك.', 'door': 'ar:باب أمامك.',
      }[value]);
    });
  }
  for (final language in ['en', 'ar']) {
    testWidgets('Settings $language test warning uses the production announcer', (tester) async {
      final events = <String>[];
      final playback = _Playback(events: events);
      final haptics = _Haptics();
      final announcer = ProactiveAlertAnnouncer(playback, sounds: _Sounds(events), haptics: haptics);
      await tester.pumpWidget(LocaleScope(controller: LocaleController(Locale(language)),
        child: MaterialApp(locale: Locale(language),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: SettingsScreen(warningAnnouncer: announcer)))));
      final button = find.byKey(const Key('settings-test-warning'));
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(events, ['tone:door', 'speak']);
      expect(haptics.patterns, [WarningVibrationPattern.doorTwoShort]);
      expect(playback.spoken, [language == 'ar' ? 'ar:تنبيه تجريبي' : 'en:Test warning']);
    });
  }
  test('warning polling recovers after a hung GET without losing the cursor', () async {
    var calls = 0;
    final cursors = <int>[];
    final delivered = <ProactiveAlert>[];
    void Function()? tick;
    final poller = ProactiveAlertPoller((session, {int afterSequence = 0}) async {
      cursors.add(afterSequence);
      if (++calls == 1) return Completer<ProactiveAlertBatch>().future;
      return ProactiveAlertBatch(alerts: [ProactiveAlert(sequence: 1, type: 'wall',
        message: 'Wall close ahead.', timestamp: DateTime.now(), announce: true)], nextSequence: 1, enabled: true);
    }, delivered.addAll, requestTimeout: const Duration(milliseconds: 10),
      schedule: (_, callback) { tick = callback; return _PollHandle(); });
    poller.start(OwnerSession(sessionId: 'test-session', accessToken: 'test',
      expiresAt: DateTime.now().add(const Duration(hours: 1)),
      consent: const SessionConsent(camera: true, microphone: false, liveStream: true)));
    await Future<void>.delayed(const Duration(milliseconds: 20));
    tick!();
    await Future<void>.delayed(Duration.zero);
    expect(cursors, [0, 0]);
    expect(delivered.single.announce, isTrue);
    poller.stop();
  });
  for (final type in ['closed_door', 'wall', 'sign', 'camera_blocked']) {
    for (final busy in [false, true]) {
      test('$type when busy=$busy delivers expected speech sound and vibration', () async {
        final events = <String>[];
        final playback = _Playback(events: events, playing: busy);
        final haptics = _Haptics();
        final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics, sounds: _Sounds(events));
        final alert = ProactiveAlert(sequence: 1, type: type, message: 'Warning',
          spokenMessage: 'Warning', timestamp: DateTime.now(), announce: true);
        await announcer.announce([alert], enabled: true, languageCode: 'en');
        // Warning policy: a sign is spoken information (no vibration, no tone).
        final red = type != 'sign';
        expect(haptics.patterns, hasLength(red ? 1 : 0));
        expect(playback.spoken, hasLength(busy ? 0 : 1));
        expect(events.where((event) => event.startsWith('tone:')), hasLength(busy || !red ? 0 : 1));
        if (busy) {
          // Queued behind the answer, then spoken once the answer has finished.
          expect(announcer.hasQueued, isTrue);
          playback.playing = false;
          await announcer.resume();
          expect(playback.spoken, hasLength(1));
          expect(events.where((event) => event.startsWith('tone:')), hasLength(red ? 1 : 0));
        }
      });
    }
  }
  test('camera-blocked warning uses concise Arabic speech', () async {
    final playback = _Playback();
    await ProactiveAlertAnnouncer(playback).announce([
      ProactiveAlert(sequence: 1, type: 'camera_blocked', message: 'Something very close to the camera.',
        timestamp: DateTime.now(), announce: true),
    ], enabled: true, languageCode: 'ar');
    expect(playback.spoken, ['ar:شيء قريب جداً من الكاميرا.']);
  });
  test('plain door speaks Arabic without claiming closed', () async {
    final playback = _Playback();
    await ProactiveAlertAnnouncer(playback).announce([
      ProactiveAlert(sequence: 1, type: 'closed_door', value: 'door', message: 'Door ahead.',
        spokenMessage: 'Door ahead.', timestamp: DateTime.now(), announce: true),
    ], enabled: true, languageCode: 'ar');
    expect(playback.spoken, ['ar:باب أمامك.']);
  });
  test('hung warning speech resets dispatch and playback for the next warning', () async {
    final playback = _HungPlayback();
    final announcer = ProactiveAlertAnnouncer(playback, speechTimeout: const Duration(milliseconds: 20));
    final alert = ProactiveAlert(sequence: 1, type: 'wall', message: 'Wall close ahead.',
      timestamp: DateTime.now(), announce: true);
    await expectLater(announcer.announce([alert], enabled: true, languageCode: 'en'),
      throwsA(isA<TimeoutException>()));
    expect(playback.isPlaying, isFalse);
    expect(announcer.isAnnouncing, isFalse);
    playback.hang = false;
    await announcer.announce([alert], enabled: true, languageCode: 'en');
    expect(playback.spoken, ['en:Wall close ahead.']);
  });
  test('failed tone stop still permits warning speech', () async {
    final playback = _Playback();
    final announcer = ProactiveAlertAnnouncer(playback, sounds: _FailedStopSounds([]));
    await announcer.announce([
      ProactiveAlert(sequence: 1, type: 'wall', message: 'Wall close ahead.',
        timestamp: DateTime.now(), announce: true),
    ], enabled: true, languageCode: 'en');
    expect(playback.spoken, ['en:Wall close ahead.']);
  });
  test('warning reserves speech output through beep and releases focus before TTS', () async {
    final events = <String>[];
    final now = DateTime.utc(2026, 11, 26);
    late ProactiveAlertAnnouncer announcer;
    final sounds = _FocusSounds(events, () => expect(announcer.isAnnouncing, isTrue));
    announcer = ProactiveAlertAnnouncer(_Playback(events: events), sounds: sounds, clock: () => now);
    final alert = ProactiveAlert(sequence: 1, type: 'wall', message: 'Wall close ahead.',
        timestamp: now, announce: true);
    await announcer.announce([alert], enabled: true, languageCode: 'en');
    expect(events, ['tone', 'release_focus', 'speak']);
    expect(announcer.isAnnouncing, isFalse);
  });

  test('warning expiring during beep is not spoken or replayed', () async {
    final events = <String>[];
    var now = DateTime.utc(2026, 11, 26);
    final alert = ProactiveAlert(sequence: 1, type: 'wall', message: 'Wall close ahead.',
        timestamp: now, announce: true);
    final sounds = _FocusSounds(events, () => now = now.add(const Duration(seconds: 6)));
    final announcer = ProactiveAlertAnnouncer(_Playback(events: events), sounds: sounds, clock: () => now,
        maxQueuedAge: const Duration(seconds: 5));
    await announcer.announce([alert], enabled: true, languageCode: 'en');
    expect(events, ['tone', 'release_focus']);
    expect(announcer.hasQueued, isFalse);
  });
  test('server capture expiry tolerates clock offset without replaying stale alerts', () {
    final server = DateTime.utc(2026, 11, 26, 12);
    Map<String, Object?> event(int age) => {
      'seq': 1, 'alert_type': 'proximity', 'message': 'Large chair', 'announce': true,
      'timestamp': server.toIso8601String(),
      'captured_at': server.subtract(Duration(seconds: age)).toIso8601String(),
    };
    final fresh = ProactiveAlert.fromJson(event(1), serverTime: server,
        roundTrip: const Duration(milliseconds: 100));
    expect(freshProactiveAlert(fresh, DateTime.now()), isTrue);
    final stale = ProactiveAlert.fromJson(event(6), serverTime: server);
    expect(freshProactiveAlert(stale, DateTime.now()), isFalse);
    expect(freshProactiveAlert(fresh, DateTime.now().add(const Duration(seconds: 5))), isFalse);
  });
  final alert = ProactiveAlert(
    sequence: 1,
    type: 'closed_door',
    message: 'Possibly a closed door ahead.',
    spokenMessage: 'Maybe a closed door ahead.',
    timestamp: DateTime.utc(2026, 11, 21),
    announce: true,
  );

  test('automatic warning uses device speech only when enabled', () async {
    final playback = _Playback();
    final announcer = ProactiveAlertAnnouncer(playback);

    await announcer.announce([alert], enabled: false, languageCode: 'en');
    expect(playback.spoken, isEmpty);

    await announcer.announce([alert], enabled: true, languageCode: 'ar');
    expect(playback.spoken, ['ar:باب أمامك.']);

    final informational = ProactiveAlert(
      sequence: 2,
      type: 'scene_change',
      message: 'The camera view changed.',
      timestamp: DateTime.utc(2026, 11, 21),
      announce: false,
    );
    await announcer.announce(
      [informational],
      enabled: true,
      languageCode: 'en',
    );
    expect(playback.spoken, hasLength(1));
  });

  test('warning types select distinct vibration patterns', () async {
    final playback = _Playback();
    final haptics = _Haptics();
    final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics);
    final alerts = [
      alert,
      ProactiveAlert(
        sequence: 2,
        type: 'sign',
        message: 'Sign: EXIT',
        spokenMessage: 'Text: EXIT',
        timestamp: alert.timestamp,
        announce: true,
      ),
      ProactiveAlert(
        sequence: 3,
        type: 'new_object',
        message: 'New object in view: chair',
        spokenMessage: 'chair.',
        timestamp: alert.timestamp,
        announce: true,
      ),
      ProactiveAlert(
        sequence: 4,
        type: 'new_text',
        message: 'Info',
        timestamp: alert.timestamp,
        announce: false,
      ),
    ];

    await announcer.announce([
      ...alerts,
      ProactiveAlert(sequence: 5, type: 'wall', message: 'Wall close ahead.',
          timestamp: alert.timestamp, announce: true),
    ], enabled: true, languageCode: 'en');
    // Warning policy: only the door and the wall vibrate; a sign and a new
    // object are spoken information.
    expect(haptics.patterns, [
      WarningVibrationPattern.doorTwoShort,
      WarningVibrationPattern.obstacleThreeShort,
    ]);
    haptics.patterns.clear();
    await announcer.announce(
      alerts,
      enabled: true,
      languageCode: 'en',
      vibrate: false,
    );
    expect(haptics.patterns, isEmpty);
  });

  test('warning tone plays before spoken text and can be disabled', () async {
    final events = <String>[];
    final playback = _Playback(events: events);
    final sounds = _Sounds(events);
    final announcer = ProactiveAlertAnnouncer(playback, sounds: sounds);

    await announcer.announce([alert], enabled: true, languageCode: 'en');
    expect(events, ['tone:door', 'speak']);
    events.clear();
    await announcer.announce(
      [alert],
      enabled: true,
      languageCode: 'en',
      playSounds: false,
    );
    expect(events, ['speak']);
  });

  test(
    'busy answer playback suppresses all warning audio and keeps vibration',
    () async {
      final events = <String>[];
      final playback = _Playback(events: events, playing: true);
      final sounds = _Sounds(events);
      final haptics = _Haptics();
      final announcer = ProactiveAlertAnnouncer(
        playback,
        sounds: sounds,
        haptics: haptics,
      );

      await announcer.announce([alert], enabled: true, languageCode: 'en');

      expect(events, isEmpty);
      expect(haptics.patterns, [WarningVibrationPattern.doorTwoShort]);
      expect(playback.spoken, isEmpty);
    },
  );

  test(
    'wall warning uses Arabic speech when the app language is Arabic',
    () async {
      final playback = _Playback();
      final announcer = ProactiveAlertAnnouncer(playback);
      final wall = ProactiveAlert(
        sequence: 9,
        type: 'wall',
        message: 'Wall close ahead.',
        spokenMessage: 'Wall close ahead.',
        timestamp: alert.timestamp,
        announce: true,
      );
      await announcer.announce([wall], enabled: true, languageCode: 'ar');
      expect(playback.spoken, ['ar:حائط قريب أمامك.']);
    },
  );

  test(
    'Arabic object and door warnings use translated concise phrases',
    () async {
      final playback = _Playback();
      final labels = DetectorLabelLocalizer.fromMap({'chair': 'كرسي'});
      final announcer = ProactiveAlertAnnouncer(
        playback,
        translateLabel: labels.translate,
      );
      final warnings = [
        ProactiveAlert(
          sequence: 10,
          type: 'new_object',
          message: 'New object in view: chair',
          spokenMessage: 'Chair.',
          value: 'chair',
          timestamp: alert.timestamp,
          announce: true,
        ),
        ProactiveAlert(
          sequence: 11,
          type: 'new_object',
          message: 'Possibly a new object in view: chair',
          spokenMessage: 'Maybe a chair.',
          value: 'chair',
          timestamp: alert.timestamp,
          announce: true,
        ),
        ProactiveAlert(
          sequence: 12,
          type: 'closed_door',
          message: 'Closed door detected ahead.',
          spokenMessage: 'Closed door ahead.',
          value: 'closed door',
          timestamp: alert.timestamp,
          announce: true,
        ),
        ProactiveAlert(
          sequence: 13,
          type: 'closed_door',
          message: 'Possible closed door detected ahead.',
          spokenMessage: 'Maybe a closed door ahead.',
          value: 'closed door',
          timestamp: alert.timestamp,
          announce: true,
        ),
      ];
      await announcer.announce(warnings, enabled: true, languageCode: 'ar');
      expect(playback.spoken, [
        'ar:كرسي. ربما كرسي. باب مغلق أمامك. باب أمامك.',
      ]);
    },
  );

  testWidgets('Assist warning banner is a live region', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: ProactiveAlertBanner(alert: alert)),
      ),
    );

    expect(find.byKey(const Key('automatic-warning-banner')), findsOneWidget);
    expect(find.text('Warning'), findsOneWidget);
    expect(find.text('Door ahead.'), findsOneWidget);
    final semantics = tester.getSemantics(find.byType(ProactiveAlertBanner));
    expect(semantics.label, contains('Warning'));
  });

  testWidgets('automatic warnings default on and can be disabled', (
    tester,
  ) async {
    final preferences = AppPreferences();
    await tester.pumpWidget(
      LocaleScope(
        controller: LocaleController(const Locale('en')),
        child: MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: SettingsScreen(preferences: preferences),
        ),
      ),
    );

    await openMoreSettings(tester);
    final toggle = find.byKey(const Key('settings-automatic-warnings'));
    expect(toggle, findsOneWidget);
    expect(preferences.automaticWarnings, isTrue);
    expect(preferences.vibrateOnWarnings, isTrue);
    expect(preferences.warningSounds, isTrue);
    await tester.ensureVisible(toggle);
    await tester.tap(toggle);
    await tester.pump();
    expect(preferences.automaticWarnings, isFalse);
    final vibration = find.byKey(const Key('settings-vibrate-warnings'));
    await tester.ensureVisible(vibration);
    await tester.tap(vibration);
    await tester.pump();
    expect(preferences.vibrateOnWarnings, isFalse);
    final sounds = find.byKey(const Key('settings-warning-sounds'));
    await tester.ensureVisible(sounds);
    await tester.tap(sounds);
    await tester.pump();
    expect(preferences.warningSounds, isFalse);
  });
}

class _Playback implements AnswerPlaybackPort {
  _Playback({this.events, this.playing = false});

  final List<String> spoken = [];
  final List<String>? events;
  bool playing;

  @override
  bool get isPlaying => playing;

  @override
  Future<void> playWav(Uint8List wav) async {}

  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    events?.add('speak');
    spoken.add('$languageCode:$text');
  }

  @override
  Future<void> stop() async {}
}

class _PollHandle implements PollingHandle {
  @override
  void cancel() {}
}

class _AlertHttp implements JsonHttpTransport {
  final cursors = <String?>[];
  @override
  Future<JsonHttpResponse> send({required String method, required Uri uri,
    required Map<String, String> headers, Map<String, Object>? body,
    Map<String, String>? queryParameters}) async {
    cursors.add(queryParameters?['after_seq']);
    final now = DateTime.now().toUtc().toIso8601String();
    return JsonHttpResponse(statusCode: 200, body: {
      'session_id': 'test-session', 'enabled': true, 'server_time': now, 'next_after_seq': 1,
      'alerts': cursors.length == 1 ? [{
        'seq': 1, 'alert_type': 'closed_door', 'message': 'Closed door ahead.',
        'spoken_message': 'Closed door ahead.', 'value': 'closed door',
        'timestamp': now, 'captured_at': now, 'announce': true, 'severity': 'warning',
      }] : [],
    });
  }
}

class _HungPlayback extends _Playback {
  bool hang = true;
  bool active = false;
  @override
  bool get isPlaying => active;
  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    active = true;
    if (hang) await Completer<void>().future;
    await super.speakText(text, languageCode: languageCode);
    active = false;
  }
  @override
  Future<void> stop() async => active = false;
}

class _FailedStopSounds extends _Sounds {
  _FailedStopSounds(super.events);
  @override
  Future<void> stop() async => throw StateError('stop failed');
}

class _Sounds implements WarningSoundOutput {
  _Sounds(this.events);

  final List<String> events;

  @override
  Future<void> play(WarningTone tone) async => events.add('tone:${tone.name}');

  @override
  Future<void> stop() async {}
}

class _FocusSounds implements WarningSoundOutput {
  _FocusSounds(this.events, this.onPlay);
  final List<String> events;
  final void Function() onPlay;
  @override
  Future<void> play(WarningTone tone) async { events.add('tone'); onPlay(); }
  @override
  Future<void> stop() async { events.add('release_focus'); }
}

class _Haptics implements WarningHaptics {
  final List<WarningVibrationPattern> patterns = [];

  @override
  Future<void> vibrate(WarningVibrationPattern pattern) async {
    patterns.add(pattern);
  }
}
