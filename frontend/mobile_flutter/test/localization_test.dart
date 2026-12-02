import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/localization/locale_controller.dart';

import 'helpers.dart';

Map<String, dynamic> _readArb(String name) =>
    jsonDecode(File('lib/l10n/$name').readAsStringSync())
        as Map<String, dynamic>;

Set<String> _messageKeys(Map<String, dynamic> arb) =>
    arb.keys.where((k) => !k.startsWith('@')).toSet();

void main() {
  group('ARB files', () {
    test('English and Arabic define exactly the same message keys', () {
      final en = _messageKeys(_readArb('app_en.arb'));
      final ar = _messageKeys(_readArb('app_ar.arb'));
      expect(
        ar.difference(en),
        isEmpty,
        reason: 'Arabic keys missing from English',
      );
      expect(
        en.difference(ar),
        isEmpty,
        reason: 'English keys missing from Arabic',
      );
    });

    test('no message is empty', () {
      for (final file in ['app_en.arb', 'app_ar.arb']) {
        final arb = _readArb(file);
        for (final key in _messageKeys(arb)) {
          expect((arb[key] as String).trim(), isNotEmpty, reason: '$file:$key');
        }
      }
    });
  });

  group('resolveAppLocale', () {
    const supported = AppLocalizations.supportedLocales;

    test('uses Arabic for any Arabic device locale', () {
      expect(
        resolveAppLocale(const [Locale('ar', 'LB')], supported),
        const Locale('ar'),
      );
    });

    test('falls back to English for unsupported or missing locales', () {
      expect(
        resolveAppLocale(const [Locale('fr')], supported),
        const Locale('en'),
      );
      expect(resolveAppLocale(null, supported), const Locale('en'));
    });

    test('honours device preference order', () {
      expect(
        resolveAppLocale(const [
          Locale('fr'),
          Locale('ar'),
          Locale('en'),
        ], supported),
        const Locale('ar'),
      );
    });
  });

  testWidgets('starting in Arabic renders Arabic copy in RTL', (tester) async {
    await pumpApp(tester, locale: const Locale('ar'));

    expect(find.text('المساعدة'), findsWidgets);
    expect(find.text('الإعدادات'), findsOneWidget);
    expect(
      Directionality.of(tester.element(find.text('المساعدة').first)),
      TextDirection.rtl,
    );
  });

  testWidgets(
    'switching language in Settings updates all screens and direction',
    (tester) async {
      await pumpApp(tester);
      await tapTab(tester, 'nav-settings');

      await scrollAndTap(tester, find.byKey(const Key('language-ar')));

      expect(find.text('اللغة'), findsOneWidget);
      expect(
        Directionality.of(tester.element(find.text('اللغة'))),
        TextDirection.rtl,
      );

      // Navigation labels are localized too.
      await tapTab(tester, 'nav-assist');
      expect(find.text('بدء'), findsOneWidget);
      expect(find.text('وجّه الكاميرا واسأل عمّا أمامك.'), findsOneWidget);

      // In RTL the first destination is on the right.
      final assist = tester.getCenter(find.byKey(const Key('nav-assist')));
      final settings = tester.getCenter(find.byKey(const Key('nav-settings')));
      expect(assist.dx, greaterThan(settings.dx));

      // Switch back to English.
      await tapTab(tester, 'nav-settings');
      await scrollAndTap(tester, find.byKey(const Key('language-en')));
      expect(find.text('Language'), findsOneWidget);
      expect(
        Directionality.of(tester.element(find.text('Language'))),
        TextDirection.ltr,
      );
    },
  );

  testWidgets('selected language radio reflects the active locale', (
    tester,
  ) async {
    await pumpApp(tester, locale: const Locale('ar'));
    await tapTab(tester, 'nav-settings');

    final arTile = tester.widget<RadioListTile<String>>(
      find.descendant(
        of: find.byKey(const Key('language-ar')),
        matching: find.byType(RadioListTile<String>),
      ),
    );
    final group = tester.widget<RadioGroup<String>>(
      find.ancestor(
        of: find.byKey(const Key('language-ar')),
        matching: find.byType(RadioGroup<String>),
      ),
    );
    expect(group.groupValue, arTile.value);
  });
}
