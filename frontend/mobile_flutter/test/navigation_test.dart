import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'helpers.dart';

void main() {
  testWidgets(
    'starts on Home with branding and an honest assistant placeholder',
    (tester) async {
      await pumpApp(tester);

      expect(find.text('ViewSense'), findsOneWidget);
      expect(find.text('Visual voice assistant'), findsOneWidget);
      expect(find.text('Assistant not connected yet'), findsOneWidget);
      expect(find.text('NOT AVAILABLE YET'), findsOneWidget);
      expect(find.byType(Image), findsOneWidget);
    },
  );

  testWidgets('bottom navigation switches between all four screens', (
    tester,
  ) async {
    await pumpApp(tester);

    await tapTab(tester, 'nav-camera');
    expect(find.text('Before using the camera'), findsOneWidget);
    expect(find.text('Assistant not connected yet'), findsNothing);

    await tapTab(tester, 'nav-history');
    expect(find.text('History not connected yet'), findsOneWidget);
    expect(find.text('Before using the camera'), findsNothing);

    await tapTab(tester, 'nav-settings');
    expect(find.text('Language'), findsOneWidget);
    expect(find.text('com.viewsense.flutterdev'), findsOneWidget);

    await tapTab(tester, 'nav-home');
    expect(find.text('Assistant not connected yet'), findsOneWidget);
  });

  testWidgets('Home quick actions open the matching tab', (tester) async {
    await pumpApp(tester);

    await scrollAndTap(tester, find.byKey(const Key('home-open-camera')));
    expect(find.text('Before using the camera'), findsOneWidget);
    expect(_selectedIndex(tester), 1);

    await tapTab(tester, 'nav-home');
    await scrollAndTap(tester, find.byKey(const Key('home-open-history')));
    expect(find.text('History not connected yet'), findsOneWidget);
    expect(_selectedIndex(tester), 2);

    await tapTab(tester, 'nav-home');
    await scrollAndTap(tester, find.byKey(const Key('home-open-settings')));
    expect(find.text('Language'), findsOneWidget);
    expect(_selectedIndex(tester), 3);
  });

  testWidgets('camera consent accurately states local-only boundaries', (
    tester,
  ) async {
    await pumpApp(tester);

    await tapTab(tester, 'nav-camera');
    expect(
      find.text('Nothing is uploaded, streamed, or sent to the backend.'),
      findsOneWidget,
    );
    expect(
      find.text('No photos or videos are captured or saved.'),
      findsOneWidget,
    );
    expect(find.text('The microphone is not used.'), findsOneWidget);

    await tapTab(tester, 'nav-settings');
    // The connection check exists but never runs on its own.
    expect(find.text('Backend features'), findsOneWidget);
    expect(find.byKey(const Key('check-connection')), findsOneWidget);
    expect(find.byKey(const Key('connection-status')), findsNothing);
  });
}

int _selectedIndex(WidgetTester tester) =>
    tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex;
