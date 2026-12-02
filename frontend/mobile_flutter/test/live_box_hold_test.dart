import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/session/scene_description.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/api/live_detections.dart';

final _owner = OwnerSession(sessionId: 'test-session', accessToken: 'test-only',
    expiresAt: DateTime.utc(2100), consent: const SessionConsent(camera: true, microphone: false, liveStream: true));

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

  group('Describe uses a finished OCR result', () {
    const exit = LiveOcrLine(text: 'EXIT', confidence: 0.95,
        bbox: DetectionBoundingBox(xMin: 0.2, yMin: 0.3, xMax: 0.6, yMax: 0.4), language: 'en');
    final en = lookupAppLocalizations(const Locale('en'));
    SceneDescriber describer(List<LiveOcrLine> live) => SceneDescriber(
        ask: (_, _, _) async => 'A sign is ahead.',
        readText: (_) async => live,
        appearance: (_) async => throw StateError('unavailable'));

    test('when the newest frame has no OCR yet, the recent result is read out', () async {
      final text = await describer(const []).describe(_owner, l10n: en, language: 'en',
          recentOcrLines: const [exit]);
      expect(text, contains('EXIT'));
    });

    test('the newest frame text wins when it has some', () async {
      const live = LiveOcrLine(text: 'ROOM 204', confidence: 0.95,
          bbox: DetectionBoundingBox(xMin: 0.2, yMin: 0.5, xMax: 0.6, yMax: 0.6), language: 'en');
      final text = await describer(const [live]).describe(_owner, l10n: en, language: 'en',
          recentOcrLines: const [exit]);
      expect(text, contains('ROOM 204'));
      expect(text, isNot(contains('EXIT')));
    });

    test('Describe forgets OCR after 10 s', () {
      expect(recentOcrMaxAge, const Duration(seconds: 10));
    });
  });
}

