import 'package:flutter/material.dart';

/// The eye mark from the existing ViewSense logo (assets/images/viewsense_logo.png).
///
/// The source image is the full lockup (mark + wordmark), so it is cropped to
/// the eye here, matching the Expo Home header. Decorative: excluded from
/// semantics because the adjacent heading already names the app.
class ViewSenseLogoMark extends StatelessWidget {
  const ViewSenseLogoMark({super.key, this.width = 80});

  static const String assetPath = 'assets/images/viewsense_logo.png';

  final double width;

  // Eye region of the 1254x1254 source, as fractions of its size.
  static const double _left = 240 / 1254;
  static const double _top = 165 / 1254;
  static const double _eyeWidth = 775 / 1254;
  static const double _eyeHeight = 545 / 1254;

  @override
  Widget build(BuildContext context) {
    final imageSize = width / _eyeWidth;
    final height = imageSize * _eyeHeight;
    return ExcludeSemantics(
      child: SizedBox(
        width: width,
        height: height,
        child: ClipRect(
          child: OverflowBox(
            // Absolute (not directional): the crop offset below is absolute too.
            alignment: Alignment.topLeft,
            minWidth: imageSize,
            maxWidth: imageSize,
            minHeight: imageSize,
            maxHeight: imageSize,
            child: Transform.translate(
              // The mark itself must not mirror in RTL, so use absolute offsets.
              offset: Offset(-imageSize * _left, -imageSize * _top),
              child: Directionality(
                textDirection: TextDirection.ltr,
                child: Image.asset(
                  assetPath,
                  width: imageSize,
                  height: imageSize,
                  fit: BoxFit.contain,
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
