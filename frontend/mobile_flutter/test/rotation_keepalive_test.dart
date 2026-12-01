// Rotation only rebuilds the layout: the activity is not recreated, the camera
// and its preview element survive, and Android crossfades instead of showing a
// stretched old frame. The visual transition itself needs a phone test.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/camera/local_camera.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

import 'helpers.dart';

class _Camera implements LocalCameraSession {
  int initialized = 0;
  int disposed = 0;
  int previews = 0;
  @override
  double get aspectRatio => 4 / 3;
  @override
  Widget buildPreview() {
    previews++;
    return const _Preview();
  }
  @override
  Future<void> initialize() async => initialized++;
  @override
  Future<void> dispose() async => disposed++;
}

class _Preview extends StatefulWidget {
  const _Preview();
  @override
  State<_Preview> createState() => _PreviewState();
}

class _PreviewState extends State<_Preview> {
  static int created = 0;
  @override
  void initState() {
    super.initState();
    created++;
  }

  @override
  Widget build(BuildContext context) => const ColoredBox(color: Colors.black);
}

class _Cameras implements LocalCameraGateway {
  final camera = _Camera();
  int opened = 0;
  @override
  Future<LocalCameraSession> createRearSession() async {
    opened++;
    return camera;
  }
}

class _Sessions implements OwnerSessionGateway {
  int created = 0;
  int ended = 0;
  @override
  Future<OwnerSession> create(SessionConsent consent) async {
    created++;
    return OwnerSession(sessionId: 'session-1', accessToken: 'kept-in-memory',
        expiresAt: DateTime.now().toUtc().add(const Duration(hours: 1)), consent: consent);
  }
  @override
  Future<OwnerSession> replaceConsent(OwnerSession session, SessionConsent consent) async =>
      session.withConsent(consent);
  @override
  Future<void> end(OwnerSession session) async => ended++;
}

void main() {
  testWidgets('rotating keeps the camera, the session and the preview element', (tester) async {
    final cameras = _Cameras();
    final sessions = _Sessions();
    await pumpApp(tester, cameraGateway: cameras, sessionGateway: sessions);
    await startAssist(tester);
    final viewfinder = tester.element(find.byKey(const Key('camera-viewfinder')));
    final previewsBefore = _PreviewState.created;
    for (final size in [const Size(844, 390), const Size(390, 844), const Size(844, 390)]) {
      tester.view.physicalSize = size * 3;
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('assist-controls')), findsOneWidget);
      expect(identical(tester.element(find.byKey(const Key('camera-viewfinder'))), viewfinder), isTrue,
          reason: 'the viewfinder (and the native preview inside) is moved, not rebuilt');
    }
    expect(_PreviewState.created, previewsBefore, reason: 'preview state kept across rotation');
    expect(cameras.opened, 1);
    expect(cameras.camera.initialized, 1);
    expect(cameras.camera.disposed, 0);
    expect(sessions.created, 1);
    expect(sessions.ended, 0);
  });

  test('Android handles rotation itself and crossfades', () {
    final manifest = File('android/app/src/main/AndroidManifest.xml').readAsStringSync();
    final changes = RegExp(r'android:configChanges="([^"]+)"').firstMatch(manifest)!.group(1)!.split('|');
    for (final flag in ['orientation', 'screenSize', 'screenLayout', 'keyboardHidden', 'smallestScreenSize']) {
      expect(changes, contains(flag), reason: '$flag: the activity must not be recreated on rotation');
    }
    final activity = File('android/app/src/main/kotlin/com/viewsense/flutterdev/MainActivity.kt').readAsStringSync();
    expect(activity, contains('ROTATION_ANIMATION_CROSSFADE'));
  });
}
