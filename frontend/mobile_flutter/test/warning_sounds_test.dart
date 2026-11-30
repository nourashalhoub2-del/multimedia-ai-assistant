import 'dart:math' as math;
import 'dart:typed_data';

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
  test('proximity cue has sustained midrange energy without clipping', () {
    final bytes = synthesizeWarningWav(WarningTone.obstacle);
    final pcm = ByteData.sublistView(bytes);
    final rate = pcm.getUint32(24, Endian.little);
    final count = (bytes.length - 44) ~/ 2;
    var peak = 0;
    var crossings = 0;
    var previous = 0;
    for (var index = 0; index < count; index++) {
      final sample = pcm.getInt16(44 + index * 2, Endian.little);
      peak = math.max(peak, sample.abs());
      if (previous <= 0 && sample > 0) crossings++;
      previous = sample;
    }
    final seconds = count / rate;
    expect(seconds, inInclusiveRange(0.3, 0.6));
    expect(crossings / seconds, inInclusiveRange(600, 1200));
    expect(peak, inInclusiveRange(4000, 10000));
  });

  test('door tone requires the stable door-size gate then scales with area', () {
    expect(selectParkingTone([detection('closed door', 0.10)]), isNull);
    final tallDoor = LiveDetection(
      label: 'closed door', confidence: 0.9,
      bbox: DetectionBoundingBox(xMin: 0.4, yMin: 0.1, xMax: 0.5, yMax: 0.9),
    );
    expect(selectParkingTone([tallDoor])!.interval, const Duration(milliseconds: 1600));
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
