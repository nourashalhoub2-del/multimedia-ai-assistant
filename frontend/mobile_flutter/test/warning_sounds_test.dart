import 'dart:math' as math;

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/speech/warning_sounds.dart';

LiveDetection detection(String label, double area) {
  final side = area <= 0 ? 0.01 : math.sqrt(area);
  return LiveDetection(
    label: label,
    confidence: 0.9,
    bbox: DetectionBoundingBox(xMin: 0, yMin: 0, xMax: side, yMax: side),
  );
}

void main() {
  test('door repeat cadence increases across box-area bands', () {
    expect(selectParkingTone([detection('closed door', 0.10)])!.interval, const Duration(milliseconds: 1600));
    expect(selectParkingTone([detection('closed door', 0.25)])!.interval, const Duration(milliseconds: 900));
    expect(selectParkingTone([detection('closed door', 0.50)])!.interval, const Duration(milliseconds: 450));
  });

  test('wall starts at its threshold and uses medium or fast cadence', () {
    expect(selectParkingTone([detection('wall', 0.39)]), isNull);
    expect(selectParkingTone([detection('wall', 0.50)])!.interval, const Duration(milliseconds: 900));
    expect(selectParkingTone([detection('wall', 0.70)])!.interval, const Duration(milliseconds: 450));
  });

  test('larger eligible box selects the tone when both labels are visible', () {
    expect(
      selectParkingTone([detection('closed door', 0.30), detection('wall', 0.55)])!.tone,
      WarningTone.wall,
    );
  });

  test('runtime WAV synthesis creates distinct valid PCM payloads', () {
    final payloads = WarningTone.values.map(synthesizeWarningWav).toList();
    for (final bytes in payloads) {
      expect(String.fromCharCodes(bytes.take(4)), 'RIFF');
      expect(String.fromCharCodes(bytes.skip(8).take(4)), 'WAVE');
      expect(bytes.length, greaterThan(44));
    }
    expect(payloads.map((bytes) => bytes.length).toSet(), hasLength(4));
  });
}

