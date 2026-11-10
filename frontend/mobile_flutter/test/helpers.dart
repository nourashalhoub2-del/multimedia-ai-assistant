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

/// Scrolls a widget into view inside the active screen and taps it.
Future<void> scrollAndTap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}
