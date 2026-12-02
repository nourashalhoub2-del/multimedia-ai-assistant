import 'dart:async';

import 'package:flutter/painting.dart';

import '../session/owner_session.dart';

class DetectionBoundingBox {
  const DetectionBoundingBox({
    required this.xMin,
    required this.yMin,
    required this.xMax,
    required this.yMax,
  });

  final double xMin;
  final double yMin;
  final double xMax;
  final double yMax;

  factory DetectionBoundingBox.fromJson(Map<String, Object?> json) {
    return DetectionBoundingBox(
      xMin: (json['x_min']! as num).toDouble(),
      yMin: (json['y_min']! as num).toDouble(),
      xMax: (json['x_max']! as num).toDouble(),
      yMax: (json['y_max']! as num).toDouble(),
    );
  }
}

class LiveDetection {
  const LiveDetection({
    required this.label,
    required this.confidence,
    required this.bbox,
  });

  final String label;
  final double confidence;
  final DetectionBoundingBox bbox;

  factory LiveDetection.fromJson(Map<String, Object?> json) {
    final bbox = json['bbox'];
    if (bbox is! Map<String, Object?>) {
      throw const FormatException('invalid bbox');
    }
    return LiveDetection(
      label: json['label']! as String,
      confidence: (json['confidence']! as num).toDouble(),
      bbox: DetectionBoundingBox.fromJson(bbox),
    );
  }
}

class LiveOcrLine {
  const LiveOcrLine({
    required this.text,
    required this.confidence,
    required this.bbox,
    this.language,
  });

  final String text;
  final double confidence;
  final String? language;
  final DetectionBoundingBox bbox;

  factory LiveOcrLine.fromJson(Map<String, Object?> json) {
    final bbox = json['bbox'];
    if (bbox is! Map<String, Object?>) {
      throw const FormatException('invalid OCR bbox');
    }
    return LiveOcrLine(
      text: json['text']! as String,
      confidence: (json['confidence']! as num).toDouble(),
      language: json['language'] as String?,
      bbox: DetectionBoundingBox.fromJson(bbox),
    );
  }
}

class LiveObservation {
  const LiveObservation({
    required this.observationId,
    required this.capturedAt,
    required this.detections,
    this.ocrLines = const [],
    this.sourceSize = const Size(1280, 720),
  });

  final String observationId;
  final DateTime capturedAt;
  final List<LiveDetection> detections;
  final List<LiveOcrLine> ocrLines;
  final Size sourceSize;

  factory LiveObservation.fromJson(Map<String, Object?> json) {
    final raw = json['detections'];
    if (raw is! List) throw const FormatException('invalid detections');
    final rawOcr = json['ocr_lines'] ?? const <Object?>[];
    if (rawOcr is! List) throw const FormatException('invalid OCR lines');
    return LiveObservation(
      observationId: json['observation_id']! as String,
      capturedAt: DateTime.parse(json['captured_at']! as String).toUtc(),
      sourceSize: Size((json['processed_width'] as num?)?.toDouble() ?? 1280,
          (json['processed_height'] as num?)?.toDouble() ?? 720),
      detections: raw
          .map((item) {
            if (item is! Map<String, Object?>) {
              throw const FormatException('invalid detection');
            }
            return LiveDetection.fromJson(item);
          })
          .toList(growable: false),
      ocrLines: rawOcr
          .map((item) {
            if (item is! Map<String, Object?>) {
              throw const FormatException('invalid OCR line');
            }
            return LiveOcrLine.fromJson(item);
          })
          .toList(growable: false),
    );
  }
}

/// Image occupancy cue only. It is not depth, meters, or navigation clearance.
///
/// Red boxes follow the warning policy: only hazards that can be a red warning
/// (wall, closed or unknown-state door). A large chair, TV or person is drawn
/// in the normal colour.
bool largeInView(LiveDetection detection) {
  const labels = {'wall', 'door', 'closed door'};
  final box = detection.bbox;
  return labels.contains(detection.label.trim().toLowerCase().replaceAll('_', ' ')) &&
      detection.confidence >= 0.6 &&
      (box.xMax-box.xMin)*(box.yMax-box.yMin) >= 0.40;
}

bool freshWarningObservation(LiveObservation observation, DateTime now) {
  final age = now.toUtc().difference(observation.capturedAt.toUtc());
  return !age.isNegative && age <= const Duration(seconds: 5);
}

bool freshCurrentObservation(LiveObservation observation, DateTime now) {
  final age = now.toUtc().difference(observation.capturedAt.toUtc());
  return age >= const Duration(seconds: -5) && age <= const Duration(seconds: 15);
}

/// Boxes and Describe fallbacks must follow the live picture, not old captures.
const liveOverlayMaxAge = Duration(seconds: 3);

/// On-screen boxes stay until a newer result replaces them, and are removed
/// only when no newer result came for this long (no flicker between frames).
const liveBoxHoldAge = Duration(seconds: 5);

bool freshOverlayObservation(LiveObservation observation, DateTime now,
    {Duration maxAge = liveOverlayMaxAge}) {
  final age = now.toUtc().difference(observation.capturedAt.toUtc());
  return age >= const Duration(seconds: -5) && age <= maxAge;
}

/// Which boxes to draw when a poll result arrives: a newer fresh result
/// replaces the current one; an empty, stale or older result keeps the
/// current boxes while they are within [liveBoxHoldAge].
LiveObservation? nextOverlayObservation(
    LiveObservation? current, LiveObservation? incoming, DateTime now) {
  final usable = incoming != null &&
          freshOverlayObservation(incoming, now, maxAge: liveBoxHoldAge)
      ? incoming
      : null;
  final keep = current != null &&
          freshOverlayObservation(current, now, maxAge: liveBoxHoldAge)
      ? current
      : null;
  if (usable == null) return keep;
  if (keep != null && usable.capturedAt.isBefore(keep.capturedAt)) return keep;
  return usable;
}

/// Read text: the backend answers within 14 s (it waits for busy OCR itself;
/// one OCR run on a sign takes ~5-8 s on the demo laptop). The phone allows a
/// little more for the network, then gives a final answer.
const readTextPhoneBudget = Duration(seconds: 17);

/// Describe may use a finished OCR result this recent when the newest live
/// frame has no OCR yet (OCR is slower than detection).
const recentOcrMaxAge = Duration(seconds: 10);

class LiveTextReading {
  const LiveTextReading({required this.lines, required this.refreshed, this.reasonCode});

  final List<LiveOcrLine> lines;
  final bool refreshed;
  final String? reasonCode;
  bool get isPending => const {'ocr_busy', 'ocr_not_available', 'ocr_expired',
      'frame_changed', 'no_recent_ocr_input', 'no_current_frame'}.contains(reasonCode);

  factory LiveTextReading.fromJson(Map<String, Object?> json) {
    final raw = json['ocr_lines'];
    if (raw is! List || json['refreshed'] is! bool) {
      throw const FormatException('invalid text reading');
    }
    return LiveTextReading(
      lines: raw.map((item) {
        if (item is! Map<String, Object?>) {
          throw const FormatException('invalid OCR line');
        }
        return LiveOcrLine.fromJson(item);
      }).toList(growable: false),
      refreshed: json['refreshed']! as bool,
      reasonCode: json['reason_code'] as String?,
    );
  }
}

typedef LiveDetectionFetcher = Future<LiveObservation?> Function(
  OwnerSession session,
);
typedef PeriodicSchedule = PollingHandle Function(
  Duration interval,
  void Function() callback,
);

abstract interface class PollingHandle {
  void cancel();
}

class _TimerPollingHandle implements PollingHandle {
  _TimerPollingHandle(Duration interval, void Function() callback)
    : _timer = Timer.periodic(interval, (_) => callback());

  final Timer _timer;

  @override
  void cancel() => _timer.cancel();
}

/// Owner-authenticated, bounded polling for the newest derived observation.
class LiveDetectionPoller {
  LiveDetectionPoller(
    this._fetch,
    this._onObservation, {
    Duration interval = const Duration(seconds: 1),
    PeriodicSchedule? schedule,
  }) : assert(interval >= const Duration(seconds: 1)),
       _interval = interval,
       _schedule =
           schedule ??
           ((duration, callback) => _TimerPollingHandle(duration, callback));

  final LiveDetectionFetcher _fetch;
  final void Function(LiveObservation? observation) _onObservation;
  final Duration _interval;
  final PeriodicSchedule _schedule;
  PollingHandle? _handle;
  OwnerSession? _session;
  int _generation = 0;
  bool _inFlight = false;

  bool get isRunning => _handle != null;

  void start(OwnerSession session) {
    stop(clear: false);
    _session = session;
    final generation = ++_generation;
    _handle = _schedule(_interval, () => unawaited(_poll(generation)));
    unawaited(_poll(generation));
  }

  void stop({bool clear = true}) {
    _generation += 1;
    _handle?.cancel();
    _handle = null;
    _session = null;
    _inFlight = false;
    if (clear) _onObservation(null);
  }

  Future<void> _poll(int generation) async {
    final session = _session;
    if (session == null || generation != _generation || _inFlight) return;
    _inFlight = true;
    try {
      final observation = await _fetch(session);
      if (generation == _generation && _session != null) {
        _onObservation(observation);
      }
    } on Object {
      if (generation == _generation && _session != null) {
        _onObservation(null);
      }
    } finally {
      if (generation == _generation) _inFlight = false;
    }
  }
}

class ObjectAnnouncementDeduplicator {
  ObjectAnnouncementDeduplicator({this.window = const Duration(seconds: 10)});

  final Duration window;
  final Map<String, DateTime> _lastAnnounced = {};

  List<String> newLabels(Iterable<String> labels, DateTime now) {
    _lastAnnounced.removeWhere((_, seen) => now.difference(seen) >= window);
    final displayByKey = <String, String>{};
    for (final label in labels) {
      final display = label.trim();
      if (display.isNotEmpty) {
        displayByKey.putIfAbsent(display.toLowerCase(), () => display);
      }
    }
    final fresh = <String>[];
    for (final entry in displayByKey.entries) {
      final seen = _lastAnnounced[entry.key];
      if (seen != null && now.difference(seen) < window) continue;
      _lastAnnounced[entry.key] = now;
      fresh.add(entry.value);
    }
    return fresh;
  }

  void clear() => _lastAnnounced.clear();
}

/// Maps a normalized model box through the same fit/crop used by the preview.
Rect scaleDetectionBox(
  DetectionBoundingBox box, {
  required Size sourceSize,
  required Size viewportSize,
  BoxFit fit = BoxFit.cover,
}) {
  final fitted = applyBoxFit(fit, sourceSize, viewportSize);
  final source = Alignment.center.inscribe(
    fitted.source,
    Offset.zero & sourceSize,
  );
  final destination = Alignment.center.inscribe(
    fitted.destination,
    Offset.zero & viewportSize,
  );
  double mapX(double normalized) =>
      destination.left +
      ((normalized * sourceSize.width - source.left) / source.width) *
          destination.width;
  double mapY(double normalized) =>
      destination.top +
      ((normalized * sourceSize.height - source.top) / source.height) *
          destination.height;
  return Rect.fromLTRB(
    mapX(box.xMin),
    mapY(box.yMin),
    mapX(box.xMax),
    mapY(box.yMax),
  );
}
