import 'package:flutter/widgets.dart';

/// ViewSense brand palette. Values mirror `frontend/mobile/src/theme.ts`
/// so the Flutter and Expo apps stay visually consistent.
///
/// These constants are the light palette. New UI should read colours from
/// [AppPalette] (via `Theme.of(context).colorScheme`) so dark mode and the
/// high-contrast option apply automatically.
abstract final class AppColors {
  static const Color background = Color(0xFFF7F9FC);
  static const Color surface = Color(0xFF08234F); // navy
  static const Color raised = Color(0xFFFFFFFF);
  static const Color border = Color(0xFFD5DEE5);
  static const Color text = Color(0xFF061B45);
  static const Color textMuted = Color(0xFF40556F);
  static const Color textOnDark = Color(0xFFF7FAFC);
  static const Color textMutedOnDark = Color(0xFFC9D5E5);
  static const Color accent = Color(0xFF20C4A8); // teal (decorative / on navy)
  static const Color accentSoft = Color(0xFFDDF8F2);
  static const Color accentText = Color(
    0xFF087565,
  ); // teal with AA contrast on cream
}

/// One complete set of theme tokens. Red ([danger]) is reserved for Stop and
/// warnings; information uses the neutral tokens.
class AppPalette {
  const AppPalette({
    required this.brightness,
    required this.background,
    required this.card,
    required this.border,
    required this.text,
    required this.textMuted,
    required this.primary,
    required this.onPrimary,
    required this.primarySoft,
    required this.onPrimarySoft,
    required this.navy,
    required this.onNavy,
    required this.danger,
    required this.onDanger,
  });

  final Brightness brightness;
  final Color background;
  final Color card;
  final Color border;
  final Color text;
  final Color textMuted;
  final Color primary;
  final Color onPrimary;
  final Color primarySoft;
  final Color onPrimarySoft;
  final Color navy;
  final Color onNavy;
  final Color danger;
  final Color onDanger;

  static const AppPalette light = AppPalette(
    brightness: Brightness.light,
    background: AppColors.background,
    card: AppColors.raised,
    border: AppColors.border,
    text: AppColors.text,
    textMuted: AppColors.textMuted,
    primary: AppColors.accentText,
    onPrimary: AppColors.raised,
    primarySoft: AppColors.accentSoft,
    onPrimarySoft: AppColors.text,
    navy: AppColors.surface,
    onNavy: AppColors.textOnDark,
    danger: Color(0xFFB3261E),
    onDanger: Color(0xFFFFFFFF),
  );

  static const AppPalette dark = AppPalette(
    brightness: Brightness.dark,
    background: Color(0xFF0B1626),
    card: Color(0xFF14243A),
    border: Color(0xFF2B3E58),
    text: Color(0xFFEAF1F8),
    textMuted: Color(0xFFAFBDD0),
    primary: AppColors.accent,
    onPrimary: Color(0xFF00201B),
    primarySoft: Color(0xFF0F4A41),
    onPrimarySoft: Color(0xFFDDF8F2),
    navy: Color(0xFF1E3A66),
    onNavy: AppColors.textOnDark,
    danger: Color(0xFFCF3A33),
    onDanger: Color(0xFFFFFFFF),
  );

  static const AppPalette lightHighContrast = AppPalette(
    brightness: Brightness.light,
    background: Color(0xFFFFFFFF),
    card: Color(0xFFFFFFFF),
    border: Color(0xFF000000),
    text: Color(0xFF000000),
    textMuted: Color(0xFF1A1A1A),
    primary: Color(0xFF00473D),
    onPrimary: Color(0xFFFFFFFF),
    primarySoft: Color(0xFFC8F2E9),
    onPrimarySoft: Color(0xFF000000),
    navy: Color(0xFF000000),
    onNavy: Color(0xFFFFFFFF),
    danger: Color(0xFF9B0000),
    onDanger: Color(0xFFFFFFFF),
  );

  static const AppPalette darkHighContrast = AppPalette(
    brightness: Brightness.dark,
    background: Color(0xFF000000),
    card: Color(0xFF000000),
    border: Color(0xFFFFFFFF),
    text: Color(0xFFFFFFFF),
    textMuted: Color(0xFFF0F0F0),
    primary: Color(0xFF6FF2DC),
    onPrimary: Color(0xFF000000),
    primarySoft: Color(0xFF003D35),
    onPrimarySoft: Color(0xFFFFFFFF),
    navy: Color(0xFFFFFFFF),
    onNavy: Color(0xFF000000),
    danger: Color(0xFFFF8A80),
    onDanger: Color(0xFF000000),
  );

  static AppPalette of(Brightness brightness, {bool highContrast = false}) =>
      switch ((brightness, highContrast)) {
        (Brightness.light, false) => light,
        (Brightness.dark, false) => dark,
        (Brightness.light, true) => lightHighContrast,
        (Brightness.dark, true) => darkHighContrast,
      };
}

/// Spacing scale (dp). Use these instead of ad-hoc values in new UI.
abstract final class AppSpace {
  static const double s = 8;
  static const double m = 16;
  static const double l = 24;
}

/// Card corner radius (dp).
const double kCardRadius = 16;

/// Translucent backdrop for controls floating over the camera image.
const Color kOverlayScrim = Color(0xCC0B1626);
