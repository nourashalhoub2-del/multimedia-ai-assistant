import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/app.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/theme/app_theme.dart';
import 'package:viewsense_flutter/widgets/app_logo.dart';

import 'helpers.dart';

/// The asset name shown by the (single) AppLogo under [scope].
String _shownAsset(WidgetTester tester, {Finder? scope}) {
  final image = tester.widget<Image>(
    find.descendant(
      of: scope ?? find.byType(AppLogo),
      matching: find.byType(Image),
    ),
  );
  return (image.image as AssetImage).assetName;
}

Future<void> _pumpLogo(
  WidgetTester tester, {
  required ThemeData theme,
  Locale locale = const Locale('en'),
}) async {
  await tester.pumpWidget(
    MaterialApp(
      theme: theme,
      locale: locale,
      supportedLocales: AppLocalizations.supportedLocales,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      home: const Scaffold(body: Center(child: AppLogo())),
    ),
  );
  await tester.pumpAndSettle();
}

/// Pumps the whole app with the given appearance settings.
Future<void> _pumpApp(
  WidgetTester tester, {
  AppThemeMode themeMode = AppThemeMode.light,
  bool highContrast = false,
  AppTextSize textSize = AppTextSize.normal,
  Locale locale = const Locale('en'),
  Size size = const Size(390, 844),
}) async {
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = size * 3.0;
  addTearDown(tester.view.reset);
  final preferences = AppPreferences()
    ..setThemeMode(themeMode)
    ..setHighContrast(highContrast)
    ..setTextSize(textSize)
    ..setSpeakAnswers(false);
  addTearDown(preferences.dispose);
  // A fresh app each time (several themes may be pumped in one test).
  await tester.pumpWidget(const SizedBox());
  await tester.pumpWidget(
    ViewSenseApp(initialLocale: locale, preferences: preferences),
  );
  await tester.pumpAndSettle();
}

void main() {
  group('AppLogo widget', () {
    testWidgets('light theme shows logo_light', (tester) async {
      await _pumpLogo(tester, theme: buildAppTheme());
      expect(_shownAsset(tester), AppLogo.lightAsset);
    });

    testWidgets('dark theme shows logo_dark', (tester) async {
      await _pumpLogo(
        tester,
        theme: buildAppTheme(brightness: Brightness.dark),
      );
      expect(_shownAsset(tester), AppLogo.darkAsset);
    });

    testWidgets('high contrast dark shows logo_dark, light shows logo_light', (
      tester,
    ) async {
      await _pumpLogo(
        tester,
        theme: buildAppTheme(brightness: Brightness.dark, highContrast: true),
      );
      expect(_shownAsset(tester), AppLogo.darkAsset);
      await _pumpLogo(tester, theme: buildAppTheme(highContrast: true));
      expect(_shownAsset(tester), AppLogo.lightAsset);
    });

    testWidgets('size parameter sets width and keeps the aspect ratio', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Center(child: AppLogo(width: 150)),
        ),
      );
      await tester.pumpAndSettle();
      final size = tester.getSize(find.byType(Image));
      expect(size.width, 150);
      expect(size.height, closeTo(150 / AppLogo.aspectRatio, 0.01));
    });

    for (final (locale, label) in const [
      (Locale('en'), 'ViewSense logo'),
      (Locale('ar'), 'شعار ViewSense'),
    ]) {
      testWidgets('semantics label in ${locale.languageCode}', (tester) async {
        final handle = tester.ensureSemantics();
        await _pumpLogo(tester, theme: buildAppTheme(), locale: locale);
        expect(
          tester.getSemantics(find.byType(AppLogo)),
          matchesSemantics(label: label, isImage: true),
        );
        handle.dispose();
      });
    }

    testWidgets('logo is not mirrored in Arabic', (tester) async {
      await _pumpLogo(
        tester,
        theme: buildAppTheme(),
        locale: const Locale('ar'),
      );
      final image = tester.widget<Image>(find.byType(Image));
      expect(image.matchTextDirection, isFalse);
    });
  });

  group('AppLogo in the app', () {
    testWidgets('start screen follows the chosen theme', (tester) async {
      await _pumpApp(tester, themeMode: AppThemeMode.light);
      final start = find.descendant(
        of: assistStartScreen,
        matching: find.byType(AppLogo),
      );
      expect(start, findsOneWidget);
      expect(_shownAsset(tester, scope: start), AppLogo.lightAsset);

      await _pumpApp(tester, themeMode: AppThemeMode.dark);
      expect(_shownAsset(tester, scope: start), AppLogo.darkAsset);

      await _pumpApp(
        tester,
        themeMode: AppThemeMode.dark,
        highContrast: true,
      );
      expect(_shownAsset(tester, scope: start), AppLogo.darkAsset);
    });

    testWidgets('Help screen header shows the logo', (tester) async {
      await _pumpApp(tester, themeMode: AppThemeMode.dark);
      await tapTab(tester, 'nav-settings');
      await scrollAndTap(tester, find.byKey(const Key('settings-help-row')));
      final help = find.byKey(const Key('help-logo'));
      expect(help, findsOneWidget);
      expect(_shownAsset(tester, scope: help), AppLogo.darkAsset);
    });

    testWidgets('Help logo aligns to the start edge in Arabic', (tester) async {
      await _pumpApp(tester, locale: const Locale('ar'));
      await tapTab(tester, 'nav-settings');
      await scrollAndTap(tester, find.byKey(const Key('settings-help-row')));
      final logo = tester.getRect(find.byKey(const Key('help-logo')));
      final screenWidth = tester.view.physicalSize.width / 3.0;
      // RTL: start is the right edge.
      expect(logo.center.dx, greaterThan(screenWidth / 2));
    });

    for (final (locale, tab) in const [
      (Locale('en'), 'Assist'),
      (Locale('ar'), 'المساعدة'),
    ]) {
      testWidgets(
        'start screen title is "ViewSense" under the logo, tab stays $tab',
        (tester) async {
          await _pumpApp(tester, locale: locale);
          final title = find.byKey(const Key('assist-title'));
          expect(tester.widget<Text>(title).data, 'ViewSense');
          expect(
            tester.getRect(title).top,
            greaterThanOrEqualTo(
              tester
                  .getRect(
                    find.descendant(
                      of: assistStartScreen,
                      matching: find.byType(AppLogo),
                    ),
                  )
                  .bottom,
            ),
          );
          expect(
            find.descendant(
              of: find.byType(NavigationBar),
              matching: find.text(tab),
            ),
            findsOneWidget,
          );
        },
      );
    }

    for (final locale in const [Locale('en'), Locale('ar')]) {
      for (final entry in const {
        'small phone': Size(320, 640),
        'phone': Size(390, 844),
      }.entries) {
        testWidgets(
          'start screen does not overflow at Extra large: '
          '${locale.languageCode}, ${entry.key}',
          (tester) async {
            await _pumpApp(
              tester,
              locale: locale,
              size: entry.value,
              textSize: AppTextSize.extraLarge,
            );
            expect(tester.takeException(), isNull);
            final logo = find.descendant(
              of: assistStartScreen,
              matching: find.byType(AppLogo),
            );
            expect(logo, findsOneWidget);
            // Logo is horizontally centred on the start screen.
            final rect = tester.getRect(logo);
            expect(rect.center.dx, closeTo(entry.value.width / 2, 1));
            // Start stays reachable below it.
            final start = find.byKey(const Key('camera-start'));
            await tester.ensureVisible(start);
            await tester.pumpAndSettle();
            expect(tester.takeException(), isNull);
            expect(
              tester.getRect(start).top,
              greaterThan(tester.getRect(logo).bottom),
            );
          },
        );
      }
    }
  });
}
