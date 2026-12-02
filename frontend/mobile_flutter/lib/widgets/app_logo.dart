import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';

/// The ViewSense logo (eye with play button and sound waves).
///
/// Picks the variant from the current theme brightness: the navy mark on
/// light themes, the white mark on dark themes (including high contrast
/// dark). The image is never mirrored in RTL.
class AppLogo extends StatelessWidget {
  const AppLogo({super.key, this.width = 96});

  static const String lightAsset = 'assets/brand/logo_light.png';
  static const String darkAsset = 'assets/brand/logo_dark.png';

  /// Source images are about 829x708; height follows this ratio.
  static const double aspectRatio = 829 / 708;

  final double width;

  static String assetFor(Brightness brightness) =>
      brightness == Brightness.dark ? darkAsset : lightAsset;

  @override
  Widget build(BuildContext context) {
    final asset = assetFor(Theme.of(context).brightness);
    return Semantics(
      image: true,
      label: AppLocalizations.of(context).appLogoSemantics,
      child: ExcludeSemantics(
        child: Image.asset(
          asset,
          key: ValueKey(asset),
          width: width,
          height: width / aspectRatio,
          fit: BoxFit.contain,
          // Explicit: the brand mark keeps its orientation in Arabic.
          matchTextDirection: false,
        ),
      ),
    );
  }
}
