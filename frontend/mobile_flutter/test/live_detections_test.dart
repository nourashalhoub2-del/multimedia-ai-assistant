import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/widgets/detection_overlay.dart';

final _owner = OwnerSession(
  sessionId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  accessToken: 'owner-token-in-memory',
  expiresAt: DateTime.utc(2030),
  consent: const SessionConsent(
    camera: true,
    microphone: false,
    liveStream: true,
  ),
);

class _ManualHandle implements PollingHandle {
  _ManualHandle(this.callback);

  final void Function() callback;
  bool cancelled = false;

  void fire() {
    if (!cancelled) callback();
  }

  @override
  void cancel() => cancelled = true;
}

void main() {
  testWidgets('Arabic OCR survives JSON parsing and paints in both UI directions', (tester) async {
    final line = LiveOcrLine.fromJson({
      'text': 'الباب مغلق', 'confidence': 0.96, 'language': 'ar',
      'bbox': {'x_min': 0.1, 'y_min': 0.2, 'x_max': 0.8, 'y_max': 0.4},
    });
    expect(line.text, 'الباب مغلق');
    expect(line.language, 'ar');
    expect(line.bbox.xMax, 0.8);
    for (final direction in TextDirection.values) {
      await tester.pumpWidget(Directionality(
        textDirection: direction,
        child: SizedBox(width: 320, height: 600, child: DetectionOverlay(
          detections: const [], ocrLines: [line], languageCode: 'ar',
        )),
      ));
      expect(find.byKey(const Key('camera-detection-boxes')), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
  });
  test('portrait frame dimensions drive cover crop coordinates', () {
    final observation = LiveObservation.fromJson({
      'observation_id': 'portrait', 'captured_at': '2026-11-26T12:00:00Z',
      'processed_width': 720, 'processed_height': 960, 'detections': <Object?>[],
    });
    expect(observation.sourceSize, const Size(720, 960));
    final rect = scaleDetectionBox(const DetectionBoundingBox(
      xMin: .25, yMin: .25, xMax: .75, yMax: .75),
      sourceSize: observation.sourceSize, viewportSize: const Size(300, 600));
    expect(rect, const Rect.fromLTRB(37.5, 150, 262.5, 450));
  });
  test('current overlays expire by capture time, not receipt time', () {
    final capture = DateTime.utc(2026, 11, 26);
    final frame = LiveObservation(observationId: 'capture', capturedAt: capture, detections: const []);
    expect(freshCurrentObservation(frame, capture.add(const Duration(seconds: 14))), isTrue);
    expect(freshCurrentObservation(frame, capture.add(const Duration(seconds: 16))), isFalse);
    expect(freshCurrentObservation(frame, capture.subtract(const Duration(seconds: 6))), isFalse);
  });
  test('parses OCR text and its normalized box from a live observation', () {
    final observation = LiveObservation.fromJson({
      'observation_id': 'frame-with-text',
      'captured_at': '2026-11-19T10:00:00Z',
      'detections': <Object?>[],
      'ocr_lines': [
        {
          'text': 'EXIT',
          'confidence': 0.91,
          'language': 'en',
          'bbox': {'x_min': 0.1, 'y_min': 0.2, 'x_max': 0.6, 'y_max': 0.4},
        },
      ],
    });
    expect(observation.ocrLines.single.text, 'EXIT');
    expect(observation.ocrLines.single.bbox.xMax, 0.6);
  });

  test('cover scaling accounts for the cropped sides of a 16:9 preview', () {
    final rect = scaleDetectionBox(
      const DetectionBoundingBox(
        xMin: 0.25,
        yMin: 0.25,
        xMax: 0.75,
        yMax: 0.75,
      ),
      sourceSize: const Size(1280, 720),
      viewportSize: const Size(300, 600),
    );
    expect(rect.left, closeTo(-116.67, 0.02));
    expect(rect.top, 150);
    expect(rect.width, closeTo(533.33, 0.02));
    expect(rect.height, 300);
  });

  test(
    'poller starts immediately, uses a two-second interval, and stops cleanly',
    () async {
      var calls = 0;
      var interval = Duration.zero;
      _ManualHandle? handle;
      final received = <LiveObservation?>[];
      final poller = LiveDetectionPoller(
        (_) async {
          calls += 1;
          return LiveObservation(
            observationId: 'frame-1',
            capturedAt: DateTime.utc(2026, 11, 19),
            detections: const [],
          );
        },
        received.add,
        schedule: (duration, callback) {
          interval = duration;
          return handle = _ManualHandle(callback);
        },
      );

      poller.start(_owner);
      await Future<void>.delayed(Duration.zero);
      expect(interval, const Duration(seconds: 2));
      expect(calls, 1);
      expect(received.single?.observationId, 'frame-1');

      handle!.fire();
      await Future<void>.delayed(Duration.zero);
      expect(calls, 2);

      poller.stop();
      handle!.fire();
      await Future<void>.delayed(Duration.zero);
      expect(calls, 2);
      expect(received.last, isNull);
    },
  );

  test('announcements de-duplicate labels for ten seconds', () {
    final dedupe = ObjectAnnouncementDeduplicator();
    final start = DateTime.utc(2026, 11, 19, 10);
    expect(dedupe.newLabels(['bottle', 'Bottle', 'laptop'], start), [
      'bottle',
      'laptop',
    ]);
    expect(
      dedupe.newLabels([
        'bottle',
        'laptop',
      ], start.add(const Duration(seconds: 9))),
      isEmpty,
    );
    expect(
      dedupe.newLabels(['bottle'], start.add(const Duration(seconds: 10))),
      ['bottle'],
    );
  });
}
