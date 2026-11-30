import 'dart:async';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:audioplayers/audioplayers.dart';

import '../api/live_detections.dart';
import '../api/session_data_client.dart';
import '../diagnostics/warning_diagnostics.dart';

enum WarningTone { door, wall, sign, obstacle }

WarningTone? warningToneForAlert(ProactiveAlert alert) => switch (alert.type) {
  'closed_door' => WarningTone.door,
  'camera_blocked' => WarningTone.door,
  'wall' => WarningTone.wall,
  'sign' => WarningTone.sign,
  'new_object' => WarningTone.obstacle,
  'proximity' => WarningTone.obstacle,
  _ => null,
};

class ParkingToneSelection {
  const ParkingToneSelection({required this.tone, required this.area, required this.interval});

  final WarningTone tone;
  final double area;
  final Duration interval;
}

ParkingToneSelection? selectParkingTone(Iterable<LiveDetection> detections) {
  ParkingToneSelection? selected;
  for (final detection in detections) {
    final label = detection.label.trim().toLowerCase().replaceAll('_', ' ');
    final area = ((detection.bbox.xMax - detection.bbox.xMin) *
            (detection.bbox.yMax - detection.bbox.yMin))
        .clamp(0.0, 1.0);
    final WarningTone tone;
    final Duration interval;
    if ((label == 'closed door' || label == 'door') && detection.confidence >= 0.35) {
      // Match the stable launcher's door-size gate for the repeating tone too.
      final height = detection.bbox.yMax - detection.bbox.yMin;
      if (area < 0.25 && height < 0.7) continue;
      tone = WarningTone.door;
      interval = area < 0.15
          ? const Duration(milliseconds: 1600)
          : area <= 0.35
          ? const Duration(milliseconds: 900)
          : const Duration(milliseconds: 450);
    } else if (label == 'wall' && area >= 0.40) {
      tone = WarningTone.wall;
      interval = area <= 0.60
          ? const Duration(milliseconds: 900)
          : const Duration(milliseconds: 450);
    } else {
      continue;
    }
    final candidate = ParkingToneSelection(tone: tone, area: area, interval: interval);
    if (selected == null || candidate.area > selected.area) selected = candidate;
  }
  return selected;
}

Uint8List synthesizeWarningWav(WarningTone tone, {int sampleRate = 16000}) {
  final parts = switch (tone) {
    WarningTone.door => const [(880.0, 0.16), (0.0, 0.07), (660.0, 0.20)],
    WarningTone.wall => const [(1050.0, 0.045)],
    WarningTone.sign => const [(760.0, 0.18)],
    // Keep the one-shot cue audible on small phone speakers.
    WarningTone.obstacle => const [(880.0, 0.40)],
  };
  final samples = <int>[];
  for (final (frequency, seconds) in parts) {
    final count = (sampleRate * seconds).round();
    for (var index = 0; index < count; index++) {
      if (frequency == 0) {
        samples.add(0);
        continue;
      }
      final envelope = math.sin(math.pi * index / math.max(1, count - 1));
      samples.add((math.sin(2 * math.pi * frequency * index / sampleRate) * envelope * 5200).round());
    }
  }
  final dataLength = samples.length * 2;
  final bytes = ByteData(44 + dataLength);
  void ascii(int offset, String value) {
    for (var index = 0; index < value.length; index++) {
      bytes.setUint8(offset + index, value.codeUnitAt(index));
    }
  }
  ascii(0, 'RIFF');
  bytes.setUint32(4, 36 + dataLength, Endian.little);
  ascii(8, 'WAVE');
  ascii(12, 'fmt ');
  bytes.setUint32(16, 16, Endian.little);
  bytes.setUint16(20, 1, Endian.little);
  bytes.setUint16(22, 1, Endian.little);
  bytes.setUint32(24, sampleRate, Endian.little);
  bytes.setUint32(28, sampleRate * 2, Endian.little);
  bytes.setUint16(32, 2, Endian.little);
  bytes.setUint16(34, 16, Endian.little);
  ascii(36, 'data');
  bytes.setUint32(40, dataLength, Endian.little);
  for (var index = 0; index < samples.length; index++) {
    bytes.setInt16(44 + index * 2, samples[index], Endian.little);
  }
  return bytes.buffer.asUint8List();
}

abstract interface class WarningSoundOutput {
  Future<void> play(WarningTone tone);
  Future<void> stop();
}

class SystemWarningSoundOutput implements WarningSoundOutput {
  AudioPlayer? _player;
  Completer<void>? _cancelled;
  int _generation = 0;

  @override
  Future<void> play(WarningTone tone) async {
    final generation = _generation + 1;
    await stop();
    if (generation != _generation) return;
    final player = _player ??= AudioPlayer();
    final completed = Completer<void>();
    _cancelled = completed;
    final subscription = player.onPlayerComplete.listen((_) {
      if (!completed.isCompleted) completed.complete();
    });
    final states = player.onPlayerStateChanged.listen((state) {
      warningDiagnostic('sound_platform_state ${state.name}');
    });
    try {
      await player.play(BytesSource(synthesizeWarningWav(tone)));
      if (generation != _generation) await player.stop();
      await completed.future;
    } finally {
      await subscription.cancel();
      await states.cancel();
      if (identical(_cancelled, completed)) _cancelled = null;
    }
  }

  @override
  Future<void> stop() async {
    _generation++;
    final cancelled = _cancelled;
    if (cancelled != null && !cancelled.isCompleted) cancelled.complete();
    await _player?.stop();
  }

  Future<void> dispose() async {
    await stop();
    await _player?.dispose();
  }
}

typedef ParkingTimerFactory = Timer Function(Duration interval, void Function() callback);

class WarningToneRepeater {
  WarningToneRepeater(
    this._play, {
    ParkingTimerFactory? timerFactory,
    DateTime Function()? clock,
  }) : _timerFactory = timerFactory ?? ((interval, callback) => Timer.periodic(interval, (_) => callback())),
       _clock = clock ?? DateTime.now;

  final Future<void> Function(WarningTone tone) _play;
  final ParkingTimerFactory _timerFactory;
  final DateTime Function() _clock;
  Timer? _timer;
  ParkingToneSelection? _selection;
  DateTime? _startedAt;

  void observe(LiveObservation? observation, {required bool enabled}) {
    final next = enabled && observation != null ? selectParkingTone(observation.detections) : null;
    if (next == null) {
      stop();
      return;
    }
    if (_selection?.tone == next.tone && _selection?.interval == next.interval && _timer != null) return;
    stop();
    _selection = next;
    _startedAt = _clock();
    unawaited(_play(next.tone));
    _timer = _timerFactory(next.interval, _tick);
  }

  void _tick() {
    final selection = _selection;
    final started = _startedAt;
    if (selection == null || started == null || _clock().difference(started) >= const Duration(seconds: 10)) {
      stop();
      return;
    }
    unawaited(_play(selection.tone));
  }

  void stop() {
    _timer?.cancel();
    _timer = null;
    _selection = null;
    _startedAt = null;
  }
}
