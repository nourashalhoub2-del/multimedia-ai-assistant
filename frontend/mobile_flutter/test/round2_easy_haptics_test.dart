// Round 2 (A5): every Easy mode button press gives a haptic tick (system click
// plus a ~20 ms vibration fallback). Whether it is felt needs a phone test.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/app.dart';
import 'package:viewsense_flutter/platform/warning_haptics.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/widgets/assist_controls.dart';

import 'helpers.dart';

class _Calls {
  final List<String> clicks = [];
  final List<String> pulses = [];

  void install() {
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'HapticFeedback.vibrate') clicks.add(call.arguments as String);
      return null;
    });
    messenger.setMockMethodCallHandler(SystemWarningHaptics.channel, (call) async {
      pulses.add('${call.method}:${(call.arguments as Map)['pattern']}');
      return null;
    });
  }

  void uninstall() {
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(SystemChannels.platform, null);
    messenger.setMockMethodCallHandler(SystemWarningHaptics.channel, null);
  }

  int get ticks => pulses.where((p) => p == 'vibrate:tick').length;
}

Future<AppPreferences> _pumpEasy(WidgetTester tester, {required bool easy}) async {
  final preferences = AppPreferences()
    ..setEasyMode(easy)
    ..setSpeakAnswers(false);
  addTearDown(preferences.dispose);
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = const Size(390, 844) * 3.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(ViewSenseApp(initialLocale: const Locale('en'), preferences: preferences));
  await tester.pumpAndSettle();
  return preferences;
}

void main() {
  late _Calls calls;
  setUp(() {
    SystemWarningHaptics.resetTickGuard();
    calls = _Calls()..install();
  });
  tearDown(() => calls.uninstall());

  testWidgets('assistTick gives the system click and a short vibration', (tester) async {
    assistTick(true);
    await tester.pump();
    expect(calls.clicks, ['HapticFeedbackType.selectionClick']);
    expect(calls.pulses, ['vibrate:tick']);
    calls.clicks.clear();
    calls.pulses.clear();
    assistTick(false);
    await tester.pump();
    expect(calls.clicks, isEmpty);
    expect(calls.pulses, isEmpty);
  });

  testWidgets('the tick never interrupts a warning vibration', (tester) async {
    await SystemWarningHaptics().vibrate(WarningVibrationPattern.doorTwoShort);
    calls.pulses.clear();
    assistTick(true);
    await tester.pump();
    expect(calls.clicks, ['HapticFeedbackType.selectionClick']);
    expect(calls.ticks, 0);
  });

  for (final easy in [true, false]) {
    testWidgets('buttons tick only in Easy mode (easy=$easy)', (tester) async {
      await _pumpEasy(tester, easy: easy);
      expect(easyModeHaptics.value, easy);
      calls.pulses.clear();
      // Bottom navigation, a Settings switch and the Help row.
      await tapTab(tester, 'nav-settings');
      await scrollAndTap(tester, find.byKey(const Key('settings-help-row')));
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tapTab(tester, 'nav-assist');
      // Start opens the permission sheet; its checkbox ticks too.
      await tester.tap(find.byKey(const Key('camera-start')));
      await tester.pumpAndSettle();
      await scrollAndTap(tester, find.byKey(const Key('camera-consent-camera')));
      expect(calls.ticks, easy ? greaterThanOrEqualTo(5) : 0);
    });
  }

  testWidgets('turning Easy mode on in Settings updates the tick flag', (tester) async {
    final preferences = await _pumpEasy(tester, easy: false);
    expect(easyModeHaptics.value, isFalse);
    preferences.setEasyMode(true);
    await tester.pump();
    expect(easyModeHaptics.value, isTrue);
  });
}
