import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'helpers.dart';

void main() {
  testWidgets('starts on Assist with three organised tabs', (tester) async {
    await pumpApp(tester);

    expect(find.text('Assist'), findsWidgets);
    expect(assistStartScreen, findsOneWidget);
    expect(find.byKey(const Key('camera-start')), findsOneWidget);
    expect(find.byType(NavigationDestination), findsNWidgets(3));
    expect(_selectedIndex(tester), 0);
    expect(find.text('Assistant not connected yet'), findsNothing);
  });

  testWidgets('bottom navigation switches between three screens', (
    tester,
  ) async {
    await pumpApp(tester);

    await tapTab(tester, 'nav-history');
    expect(find.text('No activity yet'), findsOneWidget);
    await tester.tap(find.byKey(const Key('history-open-assist')));
    await tester.pumpAndSettle();
    expect(_selectedIndex(tester), 0);

    await tapTab(tester, 'nav-settings');
    await scrollAndTap(tester, find.byKey(const Key('settings-help')));
    expect(find.text('How to use ViewSense'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tapTab(tester, 'nav-settings');
    expect(find.text('Language'), findsOneWidget);
    // Speech options live in the collapsed "More settings".
    expect(find.text('Announce objects'), findsNothing);
    await openMoreSettings(tester);
    expect(find.text('Announce objects'), findsOneWidget);
    expect(find.text('Speak answers'), findsOneWidget);
    expect(
      tester
          .widget<SwitchListTile>(
            find.byKey(const Key('settings-speak-answers')),
          )
          .value,
      isTrue,
    );

    await tapTab(tester, 'nav-assist');
    expect(assistStartScreen, findsOneWidget);
  });

  testWidgets('advanced backend status is collapsed by default', (
    tester,
  ) async {
    await pumpApp(tester);
    await tapTab(tester, 'nav-settings');
    await openMoreSettings(tester);

    expect(find.text('Advanced / backend status'), findsOneWidget);
    expect(find.byKey(const Key('check-connection')), findsNothing);
    await scrollAndTap(tester, find.byKey(const Key('settings-advanced')));
    expect(find.byKey(const Key('check-connection')), findsOneWidget);
    expect(find.byKey(const Key('connection-status')), findsNothing);
  });

  testWidgets('Arabic uses RTL across all three tabs', (tester) async {
    await pumpApp(tester, locale: const Locale('ar'));
    for (final tab in const ['nav-assist', 'nav-history', 'nav-settings']) {
      await tapTab(tester, tab);
      expect(
        Directionality.of(tester.element(find.byType(Scaffold).first)),
        TextDirection.rtl,
      );
    }
  });
}

int _selectedIndex(WidgetTester tester) =>
    tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex;
