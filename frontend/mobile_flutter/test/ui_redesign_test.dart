import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/live_detections.dart';
import 'package:viewsense_flutter/app.dart';
import 'package:viewsense_flutter/api/session_data_client.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/session/scene_description.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/settings/session_permissions.dart';
import 'package:viewsense_flutter/theme/app_colors.dart';

import 'helpers.dart';

LiveOcrLine _line(String text, {double confidence = 0.9}) => LiveOcrLine(
  text: text,
  confidence: confidence,
  bbox: const DetectionBoundingBox(xMin: 0, yMin: 0, xMax: 1, yMax: 1),
);

final _session = OwnerSession(
  sessionId: 'session-1',
  accessToken: 'kept-in-memory',
  expiresAt: DateTime.utc(2100),
  consent: const SessionConsent(
    camera: true,
    microphone: false,
    liveStream: true,
  ),
);

Future<void> _openSettings(WidgetTester tester) =>
    tapTab(tester, 'nav-settings');

Brightness _brightness(WidgetTester tester) =>
    Theme.of(tester.element(find.byKey(const Key('nav-settings')))).brightness;

void main() {
  group('Describe composition', () {
    final en = lookupAppLocalizations(const Locale('en'));
    final ar = lookupAppLocalizations(const Locale('ar'));

    test('joins the grounded answer, readable text and main colours', () {
      expect(
        composeSceneDescription(
          en,
          sceneAnswer: 'A chair is on the left',
          ocrLines: [
            _line('EXIT'),
            _line('x'),
            _line('blurry', confidence: 0.2),
          ],
          appearance: const SceneAppearance(
            primaryColour: 'blue',
            secondaryColour: 'white',
          ),
        ),
        'A chair is on the left. Text: EXIT. Main colours: blue and white.',
      );
    });

    test('Arabic uses Arabic colour names and wording', () {
      expect(
        composeSceneDescription(
          ar,
          sceneAnswer: 'أرى كرسياً على اليسار.',
          appearance: const SceneAppearance(primaryColour: 'green'),
        ),
        'أرى كرسياً على اليسار. اللون الرئيسي: أخضر.',
      );
      expect(ar.describeQuestion, 'صف ما أمامي.');
    });

    test('text already in the answer is not repeated; nothing gives null', () {
      expect(
        composeSceneDescription(
          en,
          sceneAnswer: 'A sign says EXIT.',
          ocrLines: [_line('EXIT')],
        ),
        'A sign says EXIT.',
      );
      expect(composeSceneDescription(en), isNull);
    });

    test('a failed part is skipped; all parts failing gives null', () async {
      Never fail() =>
          throw const SessionDataException(SessionDataFailure.unavailable);
      final partial = SceneDescriber(
        ask: (_, _, _) async => fail(),
        readText: (_) async => [_line('OPEN')],
        appearance: (_) async => fail(),
      );
      expect(
        await partial.describe(_session, l10n: en, language: 'en'),
        'Text: OPEN.',
      );
      final none = SceneDescriber(
        ask: (_, _, _) async => fail(),
        readText: (_) async => fail(),
        appearance: (_) async => fail(),
      );
      expect(await none.describe(_session, l10n: en, language: 'en'), isNull);
    });
  });

  group('Display & accessibility settings', () {
    testWidgets('theme follows System / Light / Dark', (tester) async {
      await pumpApp(tester);
      await _openSettings(tester);
      expect(_brightness(tester), Brightness.light); // test platform is light

      await scrollAndTap(tester, find.byKey(const Key('theme-dark')));
      expect(_brightness(tester), Brightness.dark);
      expect(
        Theme.of(tester.element(find.byKey(const Key('nav-settings'))))
            .scaffoldBackgroundColor,
        AppPalette.dark.background,
      );

      await scrollAndTap(tester, find.byKey(const Key('theme-light')));
      expect(_brightness(tester), Brightness.light);
    });

    testWidgets('high contrast uses the high-contrast palette', (tester) async {
      await pumpApp(tester);
      await _openSettings(tester);
      await openMoreSettings(tester);
      await scrollAndTap(
        tester,
        find.byKey(const Key('settings-high-contrast')),
      );
      final theme = Theme.of(
        tester.element(find.byKey(const Key('nav-settings'))),
      );
      expect(theme.colorScheme.onSurface, AppPalette.lightHighContrast.text);
      expect(theme.colorScheme.primary, AppPalette.lightHighContrast.primary);
    });

    testWidgets('text size multiplies the system text scale', (tester) async {
      await pumpApp(tester, textScale: 1.5);
      await _openSettings(tester);
      double scale() => MediaQuery.textScalerOf(
        tester.element(find.byKey(const Key('nav-settings'))),
      ).scale(10);
      expect(scale(), closeTo(15, 0.01));
      await scrollAndTap(tester, find.byKey(const Key('text-size-extraLarge')));
      // 1.5 × 1.5 = 2.25 is capped at the 2.0 maximum.
      expect(scale(), closeTo(20, 0.01));
      await scrollAndTap(tester, find.byKey(const Key('text-size-normal')));
      expect(scale(), closeTo(15, 0.01));
    });

    testWidgets('easy mode can be turned on from the start screen', (
      tester,
    ) async {
      final preferences = AppPreferences();
      addTearDown(preferences.dispose);
      tester.view.devicePixelRatio = 3.0;
      tester.view.physicalSize = const Size(390, 844) * 3.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ViewSenseApp(
          initialLocale: const Locale('en'),
          preferences: preferences,
        ),
      );
      await tester.pumpAndSettle();
      final before = tester
          .getSize(find.byKey(const Key('camera-start')))
          .height;

      await scrollAndTap(tester, find.byKey(const Key('start-easy-mode')));
      expect(preferences.easyMode, isTrue);
      expect(
        tester.getSize(find.byKey(const Key('camera-start'))).height,
        greaterThan(before),
      );
      // Easy mode leaves the chosen text size exactly as selected.
      expect(preferences.textScaleFactor, AppTextSize.normal.factor);

      await _openSettings(tester);
      expect(
        tester
            .widget<SwitchListTile>(find.byKey(const Key('settings-easy-mode')))
            .value,
        isTrue,
      );
    });

    for (final (brightness, contrast) in [
      (AppThemeMode.dark, false),
      (AppThemeMode.light, true),
      (AppThemeMode.dark, true),
    ]) {
      testWidgets('every tab meets tap-target, label and contrast guidelines '
          '(${brightness.name}${contrast ? ', high contrast' : ''})', (
        tester,
      ) async {
        final handle = tester.ensureSemantics();
        final preferences = AppPreferences()
          ..setThemeMode(brightness)
          ..setHighContrast(contrast);
        addTearDown(preferences.dispose);
        tester.view.devicePixelRatio = 3.0;
        tester.view.physicalSize = const Size(390, 844) * 3.0;
        addTearDown(tester.view.reset);
        await tester.pumpWidget(
          ViewSenseApp(
            initialLocale: const Locale('en'),
            preferences: preferences,
          ),
        );
        await tester.pumpAndSettle();
        for (final tab in ['nav-assist', 'nav-history', 'nav-settings']) {
          await tapTab(tester, tab);
          await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
          await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
          await expectLater(tester, meetsGuideline(textContrastGuideline));
        }
        handle.dispose();
      });
    }
  });

  group('Settings sections', () {
    for (final (locale, titles) in [
      (
        const Locale('en'),
        [
          'Language',
          'Display & accessibility',
          'Warnings',
          'Help',
          'More settings',
          'Screen and speech',
          'Warning options',
          'Voice',
          'Privacy and consent',
          'Connection',
        ],
      ),
      (
        const Locale('ar'),
        [
          'اللغة',
          'العرض وسهولة الاستخدام',
          'التنبيهات',
          'الإرشادات',
          'إعدادات إضافية',
          'الشاشة والكلام',
          'خيارات التنبيهات',
          'الصوت',
          'الخصوصية والموافقة',
          'الاتصال',
        ],
      ),
    ]) {
      testWidgets('grouped as headings (${locale.languageCode})', (
        tester,
      ) async {
        final handle = tester.ensureSemantics();
        await pumpApp(tester, locale: locale);
        await _openSettings(tester);
        await openMoreSettings(tester);
        for (final title in titles) {
          final finder = find.text(title);
          await tester.ensureVisible(finder.first);
          await tester.pumpAndSettle();
          expect(
            tester.getSemantics(finder.first),
            isSemantics(isHeader: true, label: title),
            reason: title,
          );
        }
        expect(
          Directionality.of(tester.element(find.text(titles.first).first)),
          locale.languageCode == 'ar' ? TextDirection.rtl : TextDirection.ltr,
        );
        handle.dispose();
      });
    }

    testWidgets('Privacy image storage applies live through the session', (
      tester,
    ) async {
      final permissions = SessionPermissions()
        ..setAvailability(liveStream: true, imageStorage: true)
        ..confirm(microphone: false, liveStream: true, imageStorage: true);
      addTearDown(permissions.dispose);
      final requested = <bool>[];
      permissions.activeImageStorageHandler = (value) async {
        requested.add(value);
        permissions.setImageStorage(value, status: ImageStorageStatus.revoked);
      };
      tester.view.devicePixelRatio = 3.0;
      tester.view.physicalSize = const Size(390, 844) * 3.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ViewSenseApp(
          initialLocale: const Locale('en'),
          permissions: permissions,
        ),
      );
      await tester.pumpAndSettle();
      await _openSettings(tester);
      await openMoreSettings(tester);

      await scrollAndTap(
        tester,
        find.byKey(const Key('settings-image-storage')),
      );
      expect(requested, [false]);
      expect(
        find.text(
          'Image-storage consent withdrawn. Stored images have been deleted.',
        ),
        findsOneWidget,
      );

      // "Ask me again" brings the permission sheet back at the next Start.
      await scrollAndTap(
        tester,
        find.byKey(const Key('settings-review-permissions')),
      );
      expect(permissions.confirmed, isFalse);
    });

    testWidgets('share with dashboard waits for an active session', (
      tester,
    ) async {
      await pumpApp(tester);
      await _openSettings(tester);
      await openMoreSettings(tester);
      final share = find.byKey(const Key('settings-share-dashboard'));
      await tester.ensureVisible(share);
      expect(tester.widget<OutlinedButton>(share).onPressed, isNull);
      expect(
        find.text('Start a session in Assist to share it with the dashboard.'),
        findsOneWidget,
      );
    });
  });
}
