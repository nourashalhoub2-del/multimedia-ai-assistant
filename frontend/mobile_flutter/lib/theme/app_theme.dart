import 'package:flutter/material.dart';

import 'app_colors.dart';

/// Minimum interactive size used across the app (Android accessibility guideline).
const double kMinTouchTarget = 56;

/// Builds the app theme from one [AppPalette]. Light is the default so
/// existing callers keep the original look.
ThemeData buildAppTheme({
  Brightness brightness = Brightness.light,
  bool highContrast = false,
}) {
  final p = AppPalette.of(brightness, highContrast: highContrast);
  final colorScheme = ColorScheme(
    brightness: p.brightness,
    primary: p.primary,
    onPrimary: p.onPrimary,
    primaryContainer: p.primarySoft,
    onPrimaryContainer: p.onPrimarySoft,
    secondary: p.navy,
    onSecondary: p.onNavy,
    error: p.danger,
    onError: p.onDanger,
    surface: p.background,
    onSurface: p.text,
    onSurfaceVariant: p.textMuted,
    surfaceContainer: p.card,
    surfaceContainerHighest: p.primarySoft,
    outline: p.border,
  );

  final base = ThemeData(useMaterial3: true, colorScheme: colorScheme);
  final textTheme = base.textTheme.apply(
    bodyColor: p.text,
    displayColor: p.text,
  );
  final cardShape = RoundedRectangleBorder(
    borderRadius: BorderRadius.circular(kCardRadius),
    side: BorderSide(color: p.border, width: highContrast ? 2 : 1),
  );

  return base.copyWith(
    scaffoldBackgroundColor: p.background,
    // Clear hierarchy: headline (screen title), title (section), body, caption.
    textTheme: textTheme.copyWith(
      headlineMedium: textTheme.headlineMedium?.copyWith(
        fontWeight: FontWeight.w800,
      ),
      titleLarge: textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
      titleMedium: textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600),
      bodyLarge: textTheme.bodyLarge?.copyWith(height: 1.45),
      bodyMedium: textTheme.bodyMedium?.copyWith(
        fontSize: 16,
        color: p.textMuted,
        height: 1.45,
      ),
      bodySmall: textTheme.bodySmall?.copyWith(
        fontSize: 14,
        color: p.textMuted,
      ),
    ),
    cardTheme: CardThemeData(
      color: p.card,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: cardShape,
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: p.card,
      modalBackgroundColor: p.card,
      showDragHandle: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: p.card,
      indicatorColor: p.primarySoft,
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
      iconTheme: WidgetStateProperty.resolveWith(
        (states) => IconThemeData(
          color: states.contains(WidgetState.selected)
              ? p.primary
              : p.textMuted,
        ),
      ),
      labelTextStyle: WidgetStateProperty.resolveWith(
        (states) => TextStyle(
          fontSize: 16,
          fontWeight: states.contains(WidgetState.selected)
              ? FontWeight.w700
              : FontWeight.w500,
          color: states.contains(WidgetState.selected)
              ? p.primary
              : p.textMuted,
        ),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(kMinTouchTarget, 56),
        backgroundColor: p.primary,
        foregroundColor: p.onPrimary,
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(kCardRadius),
        ),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(kMinTouchTarget, 56),
        foregroundColor: p.primary,
        side: BorderSide(color: p.border, width: highContrast ? 2 : 1),
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(kCardRadius),
        ),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        minimumSize: const Size(kMinTouchTarget, 48),
        foregroundColor: p.primary,
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
      ),
    ),
    dividerTheme: DividerThemeData(color: p.border, space: 1),
  );
}
