import 'package:flutter/material.dart';

import '../api/live_detections.dart';

class DetectionOverlay extends StatelessWidget {
  const DetectionOverlay({
    super.key,
    required this.detections,
    this.ocrLines = const [],
    this.sourceSize = const Size(1280, 720),
    this.labelTranslations = const {},
    this.languageCode = 'en',
    this.warnLargeObjects = false,
    this.safePadding = EdgeInsets.zero,
  });

  /// Status bar / display cutout insets: labels are kept inside this area.
  final EdgeInsets safePadding;
  final List<LiveDetection> detections;
  final List<LiveOcrLine> ocrLines;
  final Size sourceSize;
  final Map<String, String> labelTranslations;
  final String languageCode;
  final bool warnLargeObjects;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: ExcludeSemantics(
        child: CustomPaint(
          key: const Key('camera-detection-boxes'),
          painter: _DetectionPainter(
            detections: detections,
            ocrLines: ocrLines,
            sourceSize: sourceSize,
            textDirection: Directionality.of(context),
            labelTranslations: labelTranslations,
            languageCode: languageCode,
            warnLargeObjects: warnLargeObjects,
            safePadding: safePadding,
          ),
        ),
      ),
    );
  }
}

/// Where a box label goes: above the box, or inside it when the box touches
/// the top; always below the status bar and inside the safe area.
Rect detectionLabelRect(Rect box, Size label, Size viewport, EdgeInsets safe) {
  final minTop = safe.top;
  final maxTop = (viewport.height - safe.bottom - label.height).clamp(minTop, double.infinity);
  var top = box.top - label.height;
  if (top < minTop) top = box.top < minTop ? minTop : box.top; // inside the box
  top = top.clamp(minTop, maxTop).toDouble();
  final minLeft = safe.left;
  final maxLeft = (viewport.width - safe.right - label.width).clamp(minLeft, double.infinity);
  final left = box.left.clamp(minLeft, maxLeft).toDouble();
  return Rect.fromLTWH(left, top, label.width, label.height);
}

class _DetectionPainter extends CustomPainter {
  _DetectionPainter({
    required this.detections,
    required this.ocrLines,
    required this.sourceSize,
    required this.textDirection,
    required this.labelTranslations,
    required this.languageCode,
    required this.warnLargeObjects,
    required this.safePadding,
  });

  final EdgeInsets safePadding;

  final List<LiveDetection> detections;
  final List<LiveOcrLine> ocrLines;
  final Size sourceSize;
  final TextDirection textDirection;
  final Map<String, String> labelTranslations;
  final String languageCode;
  final bool warnLargeObjects;

  @override
  void paint(Canvas canvas, Size size) {
    final outline = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..color = const Color(0xff35e0c1);
    final labelBackground = Paint()..color = const Color(0xee35e0c1);
    for (final detection in detections) {
      final color = warnLargeObjects && largeInView(detection)
          ? const Color(0xffff5252) : const Color(0xff35e0c1);
      outline.color = color;
      labelBackground.color = color.withAlpha(238);
      final rect = scaleDetectionBox(
        detection.bbox,
        sourceSize: sourceSize,
        viewportSize: size,
      );
      canvas.drawRect(rect, outline);
      final translated = languageCode.startsWith('ar')
          ? labelTranslations[detection.label.trim().toLowerCase()] ?? detection.label
          : detection.label;
      final label = '$translated ${detection.confidence.toStringAsFixed(2)}';
      final text = TextPainter(
        text: TextSpan(
          text: label,
          style: const TextStyle(
            color: Color(0xff07142d),
            fontSize: 13,
            fontWeight: FontWeight.w700,
          ),
        ),
        maxLines: 1,
        ellipsis: '…',
        textDirection: textDirection,
      )..layout(maxWidth: size.width.clamp(80, 180));
      const padding = 4.0;
      final labelRect = detectionLabelRect(
        rect,
        Size(text.width + padding * 2, text.height + padding * 2),
        size,
        safePadding,
      );
      canvas.drawRect(labelRect, labelBackground);
      text.paint(
        canvas,
        Offset(labelRect.left + padding, labelRect.top + padding),
      );
    }
    for (final line in ocrLines) {
      _paintBox(
        canvas,
        size,
        line.bbox,
        'Text: ${line.text}',
        const Color(0xffffd166),
      );
    }
  }

  void _paintBox(
    Canvas canvas,
    Size size,
    DetectionBoundingBox bbox,
    String label,
    Color color,
  ) {
    final rect = scaleDetectionBox(
      bbox,
      sourceSize: sourceSize,
      viewportSize: size,
    );
    final outline = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..color = color;
    canvas.drawRect(rect, outline);
    final text = TextPainter(
      text: TextSpan(
        text: label,
        style: const TextStyle(
          color: Color(0xff07142d),
          fontSize: 13,
          fontWeight: FontWeight.w700,
        ),
      ),
      maxLines: 1,
      ellipsis: '…',
      textDirection: textDirection,
    )..layout(maxWidth: size.width.clamp(80, 220));
    const padding = 4.0;
    final labelRect = detectionLabelRect(
      rect,
      Size(text.width + padding * 2, text.height + padding * 2),
      size,
      safePadding,
    );
    canvas.drawRect(labelRect, Paint()..color = color.withAlpha(238));
    text.paint(canvas, Offset(labelRect.left + padding, labelRect.top + padding));
  }

  @override
  bool shouldRepaint(covariant _DetectionPainter oldDelegate) {
    return oldDelegate.detections != detections ||
        oldDelegate.ocrLines != ocrLines ||
        oldDelegate.sourceSize != sourceSize ||
        oldDelegate.textDirection != textDirection ||
        oldDelegate.labelTranslations != labelTranslations ||
        oldDelegate.languageCode != languageCode ||
        oldDelegate.warnLargeObjects != warnLargeObjects ||
        oldDelegate.safePadding != safePadding;
  }
}
