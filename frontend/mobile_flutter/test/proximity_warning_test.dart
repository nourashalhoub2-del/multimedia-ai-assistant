import 'dart:async';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/api/proactive_alert_poller.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/platform/warning_haptics.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';
import 'package:viewsense_flutter/speech/proactive_alert_announcer.dart';
import 'package:viewsense_flutter/speech/warning_sounds.dart';
import 'package:viewsense_flutter/widgets/detection_overlay.dart';

final now = DateTime.utc(2026, 11, 22, 12);
LiveDetection detection({double confidence = 0.9, bool large = true, String label = 'wall'}) =>
    LiveDetection(
      label: label,
      confidence: confidence,
      bbox: DetectionBoundingBox(
        xMin: 0.1,
        yMin: 0.1,
        xMax: large ? 0.9 : 0.4,
        yMax: large ? 0.9 : 0.4,
      ),
    );
ProactiveAlert alert({int seq = 1, int age = 0, String type = 'proximity'}) => ProactiveAlert(
  sequence: seq,
  type: type,
  message: 'Large chair in camera view. Distance unknown.',
  spokenMessage: 'Large chair in view. Distance unknown.',
  value: 'chair',
  timestamp: now.subtract(Duration(seconds: age)),
  announce: true,
);

void main() {
  test('failed sound cannot prevent warning vibration', () async {
    final speech = Playback(); final haptics = Haptics();
    final announcer = ProactiveAlertAnnouncer(speech, sounds: FailedSound(), haptics: haptics, clock: () => now);
    await announcer.announce([alert(type: 'wall')], enabled: true, languageCode: 'en');
    expect(haptics.patterns, hasLength(1));
    expect(speech.words, hasLength(1));
  });

  test('failed vibration cannot prevent warning sound', () async {
    final sounds = Sounds();
    final announcer = ProactiveAlertAnnouncer(Playback(), sounds: sounds, haptics: FailedHaptics(), clock: () => now);
    await announcer.announce([alert(type: 'wall')], enabled: true, languageCode: 'en');
    expect(sounds.tones, [WarningTone.wall]);
  });
  test('Arabic proximity speech explicitly leaves distance unknown', () async {
    final speech = Playback();
    final announcer = ProactiveAlertAnnouncer(
      speech,
      clock: () => now,
      translateLabel: (label, language) => label == 'chair' ? 'كرسي' : label,
    );
    await announcer.announce([alert()], enabled: true, languageCode: 'ar');
    expect(speech.words.single, contains('كرسي'));
    expect(speech.words.single, contains('المسافة غير معروفة'));
  });

  test('server-disabled alert batches are consumed without output', () async {
    final delivered = <ProactiveAlert>[];
    final poller = ProactiveAlertPoller(
      (session, {int afterSequence = 0}) async => ProactiveAlertBatch(
        alerts: [alert()],
        nextSequence: 1,
        enabled: false,
      ),
      delivered.addAll,
      schedule: (_, _) => Handle(),
    );
    final owner = OwnerSession(
      sessionId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      accessToken: 'test-only',
      expiresAt: DateTime.utc(2030),
      consent: const SessionConsent(
        camera: true,
        microphone: false,
        liveStream: true,
      ),
    );
    poller.start(owner);
    await Future<void>.delayed(Duration.zero);
    poller.stop();
    expect(delivered, isEmpty);
  });
  test('normal uncertain and stale inputs are not red warning cues', () {
    expect(largeInView(detection(large: false)), isFalse);
    expect(largeInView(detection(confidence: 0.45)), isFalse);
    expect(largeInView(detection()), isTrue);
    expect(largeInView(detection(label: 'door')), isTrue);
    // Warning policy: a large chair, TV or person is never a red cue.
    for (final label in ['chair', 'tv', 'person', 'couch', 'bed', 'laptop', 'open door']) {
      expect(largeInView(detection(label: label)), isFalse, reason: label);
    }
    for (final seconds in [6, -1]) {
      expect(
        freshWarningObservation(
          LiveObservation(
            observationId: 'old',
            capturedAt: now.subtract(Duration(seconds: seconds)),
            detections: [detection()],
          ),
          now,
        ),
        isFalse,
      );
    }
  });

  testWidgets('large confident box is painted red only with warnings enabled', (
    tester,
  ) async {
    final key = GlobalKey();
    Future<Color> paint(bool enabled, {double confidence = 0.9}) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Center(
            child: RepaintBoundary(
              key: key,
              child: SizedBox(
                width: 200,
                height: 200,
                child: DetectionOverlay(
                  detections: [detection(confidence: confidence)],
                  sourceSize: const Size(200, 200),
                  warnLargeObjects: enabled,
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      final boundary =
          key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
      return (await tester.runAsync(() async {
        final image = await boundary.toImage(pixelRatio: 1);
        final data = (await image.toByteData(
          format: ui.ImageByteFormat.rawRgba,
        ))!;
        final offset = (100 * image.width + 20) * 4;
        final color = Color.fromARGB(
          data.getUint8(offset + 3),
          data.getUint8(offset),
          data.getUint8(offset + 1),
          data.getUint8(offset + 2),
        );
        image.dispose();
        return color;
      }))!;
    }

    expect(await paint(false), const Color(0xff35e0c1));
    expect(await paint(true), const Color(0xffff5252));
    expect(await paint(true, confidence: 0.45), const Color(0xff35e0c1));
  });

  test('fresh chair proximity is spoken information once: no tone, no vibration', () async {
    final speech = Playback();
    final sounds = Sounds();
    final haptics = Haptics();
    final announcer = ProactiveAlertAnnouncer(
      speech,
      sounds: sounds,
      haptics: haptics,
      clock: () => now,
    );
    await announcer.announce([alert()], enabled: true, languageCode: 'en');
    await announcer.announce(
      [alert(), alert(seq: 2, age: 6)],
      enabled: true,
      languageCode: 'en',
    );
    expect(sounds.tones, isEmpty);
    expect(haptics.patterns, isEmpty);
    expect(speech.words, ['Large chair in view. Distance unknown.']);
  });

  test(
    'voice answer busy blocks warning audio while preserving vibration',
    () async {
      final speech = Playback();
      final sounds = Sounds();
      final haptics = Haptics();
      final announcer = ProactiveAlertAnnouncer(
        speech,
        sounds: sounds,
        haptics: haptics,
        clock: () => now,
        audioBusy: () => true,
      );
      await announcer.announce([alert(type: 'wall')], enabled: true, languageCode: 'en');
      expect(speech.words, isEmpty);
      expect(sounds.tones, isEmpty);
      expect(haptics.patterns, hasLength(1));
    },
  );

  test(
    'session cancellation during a tone prevents later vibration or speech',
    () async {
      final speech = Playback();
      final sounds = Sounds(pending: Completer<void>());
      final haptics = Haptics();
      final announcer = ProactiveAlertAnnouncer(
        speech,
        sounds: sounds,
        haptics: haptics,
        clock: () => now,
      );
      final pending = announcer.announce(
        [alert(type: 'wall')],
        enabled: true,
        languageCode: 'en',
      );
      announcer.cancel();
      await sounds.stop();
      await pending;
      expect(speech.words, isEmpty);
      expect(haptics.patterns, hasLength(1)); // already delivered before sound
    },
  );

  test(
    'native haptic pulses can be cancelled before subsequent pulses',
    () async {
      final methods = <String>[];
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(SystemWarningHaptics.channel, (call) async {
            methods.add(call.method);
            return null;
          });
      final haptics = SystemWarningHaptics();
      final pending = haptics.vibrate(
        WarningVibrationPattern.obstacleThreeShort,
      );
      haptics.cancel();
      await pending;
      expect(
        methods,
        ['vibrate', 'cancel'],
      );
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(SystemWarningHaptics.channel, null);
    },
  );

  test(
    'poll completion after stop is ignored and the interval is two seconds',
    () async {
      final completion = Completer<ProactiveAlertBatch>();
      final delivered = <ProactiveAlert>[];
      final poller = ProactiveAlertPoller(
        (session, {int afterSequence = 0}) => completion.future,
        delivered.addAll,
        schedule: (interval, callback) {
          expect(interval, const Duration(seconds: 2));
          return Handle();
        },
      );
      final owner = OwnerSession(
        sessionId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        accessToken: 'test-only',
        expiresAt: DateTime.utc(2030),
        consent: const SessionConsent(
          camera: true,
          microphone: false,
          liveStream: true,
        ),
      );
      poller.start(owner);
      poller.stop();
      completion.complete(
        ProactiveAlertBatch(alerts: [alert()], nextSequence: 1, enabled: true),
      );
      await Future<void>.delayed(Duration.zero);
      expect(delivered, isEmpty);
    },
  );
}

class Handle implements PollingHandle {
  @override
  void cancel() {}
}

class Playback implements AnswerPlaybackPort {
  final words = <String>[];
  @override
  bool get isPlaying => false;
  @override
  Future<void> playWav(Uint8List wav) async {}
  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    words.add(text);
  }

  @override
  Future<void> stop() async {}
}

class Sounds implements WarningSoundOutput {
  Sounds({this.pending});
  final Completer<void>? pending;
  final tones = <WarningTone>[];
  @override
  Future<void> play(WarningTone tone) async {
    tones.add(tone);
    await pending?.future;
  }

  @override
  Future<void> stop() async {
    if (pending != null && !pending!.isCompleted) pending!.complete();
  }
}

class Haptics implements WarningHaptics {
  final patterns = <WarningVibrationPattern>[];
  @override
  Future<void> vibrate(WarningVibrationPattern pattern) async {
    patterns.add(pattern);
  }
}

class FailedSound extends Sounds {
  @override Future<void> play(WarningTone tone) async => throw PlatformException(code: 'test_sound_failed');
}
class FailedHaptics extends Haptics {
  @override Future<void> vibrate(WarningVibrationPattern pattern) async => throw PlatformException(code: 'test_vibration_failed');
}
