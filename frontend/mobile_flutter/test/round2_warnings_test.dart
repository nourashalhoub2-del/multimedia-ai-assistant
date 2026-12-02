// Round 2 (A6, B2, B6): warnings during questions, the warning policy, and
// Arabic alert wording. Fakes only; real vibration/TTS needs a phone test.
import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/api/warning_policy.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/localization/alert_message_localizer.dart';
import 'package:viewsense_flutter/platform/warning_haptics.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';
import 'package:viewsense_flutter/speech/proactive_alert_announcer.dart';
import 'package:viewsense_flutter/speech/warning_sounds.dart';
import 'package:viewsense_flutter/widgets/proactive_alert_banner.dart';

final _now = DateTime.utc(2026, 12, 1, 12);

ProactiveAlert _alert(String type, {String? value, String severity = 'warning', int seq = 1, DateTime? at}) =>
    ProactiveAlert(sequence: seq, type: type, value: value, message: '$type message',
        spokenMessage: '$type spoken', timestamp: at ?? _now, capturedAt: at ?? _now,
        announce: true, severity: severity);

class _Playback implements AnswerPlaybackPort {
  bool playing = false;
  Completer<void>? hold;
  int stops = 0;
  final List<String> spoken = [];

  @override
  bool get isPlaying => playing;

  @override
  Future<void> playWav(Uint8List wav) async {}

  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    spoken.add('$languageCode:$text');
    final wait = hold;
    if (wait != null) {
      playing = true;
      await wait.future;
      playing = false;
    }
  }

  @override
  Future<void> stop() async => stops++;
}

class _Haptics implements WarningHaptics {
  final List<WarningVibrationPattern> patterns = [];

  @override
  Future<void> vibrate(WarningVibrationPattern pattern) async => patterns.add(pattern);
}

class _Sounds implements WarningSoundOutput {
  final List<WarningTone> tones = [];

  @override
  Future<void> play(WarningTone tone) async => tones.add(tone);

  @override
  Future<void> stop() async {}
}

void main() {
  group('warning policy (B2)', () {
    test('only camera blocked, wall and closed/unknown door are red warnings', () {
      expect(isRedWarning(_alert('wall')), isTrue);
      expect(isRedWarning(_alert('camera_blocked')), isTrue);
      expect(isRedWarning(_alert('closed_door', value: 'closed door')), isTrue);
      expect(isRedWarning(_alert('closed_door', value: 'door')), isTrue);
      expect(isRedWarning(_alert('closed_door', value: 'open door')), isFalse);
      // An older backend may still send these as "warning".
      for (final type in ['proximity', 'new_object', 'sign', 'new_text', 'scene_change']) {
        expect(isRedWarning(_alert(type, value: 'chair')), isFalse, reason: type);
      }
      expect(isRedWarning(_alert('wall', severity: 'information')), isFalse);
      expect(isRedWarning(_alert('closed_door', value: 'test_warning')), isTrue);
    });

    test('a chair/TV/sign event never vibrates or beeps, but is still spoken', () async {
      final playback = _Playback();
      final haptics = _Haptics();
      final sounds = _Sounds();
      final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics, sounds: sounds, clock: () => _now);
      await announcer.announce([
        _alert('proximity', value: 'chair'),
        _alert('new_object', value: 'tv', seq: 2),
        _alert('sign', value: 'EXIT', seq: 3),
      ], enabled: true, languageCode: 'en');
      expect(haptics.patterns, isEmpty);
      expect(sounds.tones, isEmpty);
      expect(playback.spoken, hasLength(1));
    });

    testWidgets('a "warning" chair from an older backend is shown as information', (tester) async {
      Future<Color?> background(ProactiveAlert alert) async {
        await tester.pumpWidget(MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: ProactiveAlertBanner(alert: alert)),
        ));
        final box = tester.widget<Container>(find.byKey(const Key('automatic-warning-banner')));
        return (box.decoration! as BoxDecoration).color;
      }

      expect(await background(_alert('wall')), const Color(0xFFB71C1C));
      expect(await background(_alert('proximity', value: 'chair')), isNot(const Color(0xFFB71C1C)));
      expect(find.text('Information'), findsOneWidget);
    });
  });

  group('warnings during a question (A6)', () {
    test('vibration is immediate even while an earlier warning is being spoken', () async {
      final playback = _Playback()..hold = Completer<void>();
      final haptics = _Haptics();
      final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics, clock: () => _now);
      final first = announcer.announce([_alert('wall')], enabled: true, languageCode: 'en');
      await Future<void>.delayed(Duration.zero);
      expect(announcer.isAnnouncing, isTrue);
      await announcer.announce([_alert('camera_blocked', seq: 2)], enabled: true, languageCode: 'en');
      expect(haptics.patterns, [
        WarningVibrationPattern.obstacleThreeShort,
        WarningVibrationPattern.obstacleThreeShort,
      ]);
      playback.hold!.complete();
      await first;
      // The second warning is spoken after the first, never dropped.
      expect(playback.spoken, ['en:Wall close ahead.', 'en:Something very close to the camera.']);
    });

    test('a warning during an answer vibrates now and is spoken after it, without cutting it', () async {
      final playback = _Playback()..playing = true; // the answer is being spoken
      final haptics = _Haptics();
      final sounds = _Sounds();
      final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics, sounds: sounds, clock: () => _now);
      await announcer.announce([_alert('closed_door', value: 'closed door')], enabled: true, languageCode: 'en');
      expect(haptics.patterns, [WarningVibrationPattern.doorTwoShort]);
      expect(sounds.tones, isEmpty);
      expect(playback.spoken, isEmpty);
      expect(playback.stops, 0, reason: 'the answer is never stopped by a warning');
      expect(announcer.hasQueued, isTrue);
      await announcer.resume(); // still answering
      expect(playback.spoken, isEmpty);
      playback.playing = false; // answer finished
      await announcer.resume();
      expect(sounds.tones, [WarningTone.door]);
      expect(playback.spoken, ['en:Closed door ahead.']);
      expect(announcer.hasQueued, isFalse);
    });

    test('a warning held while recording waits for the recording too', () async {
      var recording = true;
      final playback = _Playback();
      final haptics = _Haptics();
      final announcer = ProactiveAlertAnnouncer(playback, haptics: haptics, clock: () => _now,
          audioBusy: () => recording);
      await announcer.announce([_alert('wall')], enabled: true, languageCode: 'ar');
      expect(haptics.patterns, hasLength(1));
      expect(playback.spoken, isEmpty);
      recording = false;
      await announcer.resume();
      expect(playback.spoken, ['ar:حائط قريب أمامك.']);
    });

    test('a queued warning that is too old is dropped, not replayed', () async {
      var now = _now;
      final playback = _Playback()..playing = true;
      final announcer = ProactiveAlertAnnouncer(playback, clock: () => now,
          maxQueuedAge: const Duration(seconds: 20));
      await announcer.announce([_alert('wall')], enabled: true, languageCode: 'en');
      now = now.add(const Duration(seconds: 25));
      playback.playing = false;
      await announcer.resume();
      expect(playback.spoken, isEmpty);
      expect(announcer.hasQueued, isFalse);
    });

    test('repeated copies queued behind an answer are spoken once', () async {
      final playback = _Playback()..playing = true;
      final announcer = ProactiveAlertAnnouncer(playback, clock: () => _now);
      for (var seq = 1; seq <= 3; seq++) {
        await announcer.announce([_alert('wall', seq: seq)], enabled: true, languageCode: 'en');
      }
      playback.playing = false;
      await announcer.resume();
      expect(playback.spoken, ['en:Wall close ahead.']);
    });

    test('cancel (session end) drops queued warnings', () async {
      final playback = _Playback()..playing = true;
      final announcer = ProactiveAlertAnnouncer(playback, clock: () => _now);
      await announcer.announce([_alert('wall')], enabled: true, languageCode: 'en');
      announcer.cancel();
      playback.playing = false;
      await announcer.resume();
      expect(playback.spoken, isEmpty);
    });
  });

  group('Arabic alert wording (B6)', () {
    test('sign keywords are spoken in Arabic, not English', () {
      expect(localizedAlertMessage(_alert('sign', value: 'EXIT'), 'ar'), 'لافتة: مخرج');
      expect(localizedAlertMessage(_alert('sign', value: 'NO ENTRY'), 'ar'), 'لافتة: ممنوع الدخول');
      expect(localizedAlertMessage(_alert('sign', value: 'خروج'), 'ar'), 'لافتة: خروج');
      expect(localizedAlertMessage(_alert('sign', value: 'EXIT'), 'en'), 'Text: EXIT');
    });

    test('hazard messages are short Arabic sentences', () {
      final latin = RegExp('[A-Za-z]');
      for (final alert in [_alert('wall'), _alert('camera_blocked'),
          _alert('closed_door', value: 'closed door'), _alert('closed_door', value: 'door')]) {
        final text = localizedAlertMessage(alert, 'ar');
        expect(latin.hasMatch(text), isFalse, reason: text);
        expect(text.endsWith('.'), isTrue, reason: text);
      }
    });
  });
}
