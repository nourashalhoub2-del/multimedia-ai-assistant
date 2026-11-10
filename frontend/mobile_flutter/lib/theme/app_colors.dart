import 'package:flutter/widgets.dart';

/// ViewSense brand palette. Values mirror `frontend/mobile/src/theme.ts`
/// so the Flutter and Expo apps stay visually consistent.
abstract final class AppColors {
  static const Color background = Color(0xFFFEF9F1); // cream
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
