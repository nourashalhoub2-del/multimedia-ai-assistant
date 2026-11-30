import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/widgets/screen_layout.dart';

import 'helpers.dart';

const _tabs = ['nav-assist', 'nav-history', 'nav-settings'];

Future<void> _expectGuidelines(WidgetTester tester) async {
  await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
  await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
  await expectLater(tester, meetsGuideline(textContrastGuideline));
}

void main() {
  for (final locale in const [Locale('en'), Locale('ar')]) {
    testWidgets(
      'every screen meets tap-target, label and contrast guidelines (${locale.languageCode})',
      (tester) async {
        final handle = tester.ensureSemantics();
        await pumpApp(tester, locale: locale);

        for (final tab in _tabs) {
          await tapTab(tester, tab);
          await _expectGuidelines(tester);
        }
        handle.dispose();
      },
    );
  }

  testWidgets('screen titles are exposed as headings', (tester) async {
    final handle = tester.ensureSemantics();
    await pumpApp(tester);

    for (final (tab, title) in [
      // Assist's start screen is titled with the app name.
      ('nav-assist', 'ViewSense'),
      ('nav-history', 'History'),
      ('nav-settings', 'Settings'),
    ]) {
      await tapTab(tester, tab);
      // Assist's start screen centres its own title; the others use
      // ScreenHeading. Both must be announced as headings.
      final heading = tab == 'nav-assist'
          ? find.byKey(const Key('assist-title'))
          : find.descendant(
              of: find.byType(ScreenHeading),
              matching: find.text(title),
            );
      expect(
        tester.getSemantics(heading),
        isSemantics(isHeader: true, label: title),
      );
    }
    handle.dispose();
  });

  testWidgets('language options are labelled radio buttons', (tester) async {
    final handle = tester.ensureSemantics();
    await pumpApp(tester);
    await tapTab(tester, 'nav-settings');

    expect(
      tester.getSemantics(find.byKey(const Key('language-en'))),
      isSemantics(
        label: 'English language',
        isInMutuallyExclusiveGroup: true,
        isChecked: true,
      ),
    );
    expect(
      tester.getSemantics(find.byKey(const Key('language-ar'))),
      isSemantics(
        label: 'Arabic language',
        isInMutuallyExclusiveGroup: true,
        isChecked: false,
      ),
    );
    handle.dispose();
  });

  for (final locale in const [Locale('en'), Locale('ar')]) {
    testWidgets(
      'no overflow at 200% text size on a small phone (${locale.languageCode})',
      (tester) async {
        await pumpApp(
          tester,
          locale: locale,
          logicalSize: const Size(320, 640),
          textScale: 2.0,
        );

        for (final tab in _tabs) {
          await tapTab(tester, tab);
          expect(
            tester.takeException(),
            isNull,
            reason: 'layout error on $tab',
          );
        }
      },
    );
  }
}
