import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/widgets/screen_layout.dart';

import 'helpers.dart';

const _tabs = ['nav-home', 'nav-camera', 'nav-history', 'nav-settings'];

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

    expect(
      tester.getSemantics(
        find.bySemanticsLabel('ViewSense. Visual voice assistant.'),
      ),
      isSemantics(isHeader: true),
    );

    for (final (tab, title) in [
      ('nav-camera', 'Camera'),
      ('nav-history', 'History'),
      ('nav-settings', 'Settings'),
    ]) {
      await tapTab(tester, tab);
      final heading = find.descendant(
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

  testWidgets('decorative logo is hidden from screen readers', (tester) async {
    final handle = tester.ensureSemantics();
    await pumpApp(tester);

    expect(
      find.ancestor(
        of: find.byType(Image),
        matching: find.byType(ExcludeSemantics),
      ),
      findsWidgets,
    );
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
