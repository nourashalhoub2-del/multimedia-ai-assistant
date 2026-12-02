import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/app.dart';
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

/// Pumps the full app on a typical phone viewport.
Future<void> pumpApp(
  WidgetTester tester, {
  Locale locale = const Locale('en'),
  Size logicalSize = const Size(390, 844),
  double textScale = 1.0,
  LocalCameraGateway? cameraGateway,
  OwnerSessionGateway? sessionGateway,
}) async {
  tester.view.devicePixelRatio = 3.0;
  tester.view.physicalSize = logicalSize * 3.0;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);

  await tester.pumpWidget(
    ViewSenseApp(
      initialLocale: locale,
      cameraGateway: cameraGateway,
      sessionGateway: sessionGateway,
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> tapTab(WidgetTester tester, String key) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
}

/// Presses Start on the Assist start screen. The first time, the permission
/// sheet opens: camera (plus the requested permissions) are ticked and
/// "Allow and start" is pressed. Later starts reuse the remembered choices.
///
/// With [settle] false only one frame is pumped after starting, so tests can
/// observe a start that is still in progress.
Future<void> startAssist(
  WidgetTester tester, {
  bool microphone = false,
  bool streaming = false,
  bool imageStorage = false,
  bool settle = true,
}) async {
  await tester.tap(find.byKey(const Key('camera-start')));
  await tester.pumpAndSettle();
  final confirm = find.byKey(const Key('consent-sheet-start'));
  if (confirm.evaluate().isNotEmpty) {
    await tickConsent(
      tester,
      microphone: microphone,
      streaming: streaming,
      imageStorage: imageStorage,
    );
    await tester.ensureVisible(confirm);
    await tester.pumpAndSettle();
    await tester.tap(confirm);
  }
  if (settle) {
    await tester.pumpAndSettle();
  } else {
    await tester.pump();
  }
}

/// Ticks permissions in the open consent sheet (camera always).
Future<void> tickConsent(
  WidgetTester tester, {
  bool microphone = false,
  bool streaming = false,
  bool imageStorage = false,
}) async {
  await scrollAndTap(tester, find.byKey(const Key('camera-consent-camera')));
  if (microphone) {
    await scrollAndTap(
      tester,
      find.byKey(const Key('camera-consent-microphone')),
    );
  }
  if (streaming) {
    await scrollAndTap(tester, find.byKey(const Key('camera-consent-streaming')));
  }
  if (imageStorage) {
    await scrollAndTap(
      tester,
      find.byKey(const Key('camera-consent-image-storage')),
    );
  }
}

/// Presses "Allow and start" in the open consent sheet.
Future<void> confirmConsent(WidgetTester tester, {bool settle = true}) async {
  final confirm = find.byKey(const Key('consent-sheet-start'));
  await tester.ensureVisible(confirm);
  await tester.pumpAndSettle();
  await tester.tap(confirm);
  if (settle) {
    await tester.pumpAndSettle();
  } else {
    await tester.pump();
  }
}

/// Opens the consent sheet without starting (to inspect its choices).
Future<void> openConsentSheet(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('camera-start')));
  await tester.pumpAndSettle();
}

/// The Assist start screen (shown before Start and after Stop or an error).
final Finder assistStartScreen = find.byKey(const Key('assist-start-screen'));

/// Scrolls a widget into view inside the active screen and taps it.
Future<void> scrollAndTap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

/// Expands Settings > "More settings" (collapsed by default since round 2).
Future<void> openMoreSettings(WidgetTester tester) async {
  final more = find.byKey(const Key('settings-more'));
  if (find.byKey(const Key('settings-high-contrast')).evaluate().isNotEmpty) return;
  await scrollAndTap(tester, more);
}
