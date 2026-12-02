import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/live_detections.dart';

LiveObservation _obs(String id, DateTime capturedAt) => LiveObservation(
      observationId: id,
      capturedAt: capturedAt,
      detections: const [],
    );

void main() {
  final now = DateTime.utc(2026, 12, 2, 12);

  group('live boxes do not flicker', () {
    test('an empty poll keeps the current boxes', () {
      final current = _obs('a', now.subtract(const Duration(seconds: 2)));
      expect(nextOverlayObservation(current, null, now), same(current));
    });

    test('boxes older than the usual 3 s stay until about 5 s', () {
      final current = _obs('a', now.subtract(const Duration(milliseconds: 4500)));
      expect(nextOverlayObservation(current, null, now), same(current));
    });

    test('boxes go away after about 5 s with no newer result', () {
      final current = _obs('a', now.subtract(const Duration(milliseconds: 5100)));
      expect(nextOverlayObservation(current, null, now), isNull);
    });

    test('a newer result replaces the current boxes at once', () {
      final current = _obs('a', now.subtract(const Duration(seconds: 2)));
      final newer = _obs('b', now.subtract(const Duration(milliseconds: 300)));
      expect(nextOverlayObservation(current, newer, now), same(newer));
    });

    test('an older (out of order) result never replaces newer boxes', () {
      final current = _obs('a', now.subtract(const Duration(seconds: 1)));
      final older = _obs('b', now.subtract(const Duration(seconds: 2)));
      expect(nextOverlayObservation(current, older, now), same(current));
    });

    test('a stale incoming result is ignored', () {
      final stale = _obs('b', now.subtract(const Duration(seconds: 8)));
      expect(nextOverlayObservation(null, stale, now), isNull);
    });
  });

  test('Read text gives a final answer within a fixed phone budget', () {
    // Longer than one real OCR run on a sign (~5-8 s on the demo laptop).
    expect(readTextPhoneBudget, const Duration(seconds: 17));
  });
}
