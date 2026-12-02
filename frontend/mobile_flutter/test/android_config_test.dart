import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/screens/settings_screen.dart';

void main() {
  final gradle = File('android/app/build.gradle.kts').readAsStringSync();
  final manifest = File('android/app/src/main/AndroidManifest.xml')
      .readAsStringSync();
  final debugManifest = File('android/app/src/debug/AndroidManifest.xml')
      .readAsStringSync();

  test('uses the distinct Flutter development application ID', () {
    expect(gradle, contains('applicationId = "$kAndroidApplicationId"'));
    expect(kAndroidApplicationId, 'com.viewsense.flutterdev');
  });

  test('home-screen label is the app name', () {
    expect(manifest, contains('android:label="ViewSense"'));
    expect(manifest, isNot(contains('ViewSense Dev')));
  });

  test('declares camera and optional microphone without storage permissions', () {
    expect(manifest, contains('android.permission.CAMERA'));
    expect(manifest, contains('android.permission.RECORD_AUDIO'));
    expect(manifest, isNot(contains('android.permission.INTERNET')));
    for (final permission in [
      'READ_EXTERNAL_STORAGE',
      'WRITE_EXTERNAL_STORAGE',
    ]) {
      expect(
        manifest,
        contains('android.permission.$permission" tools:node="remove"'),
        reason: permission,
      );
    }
    for (final permission in ['READ_MEDIA_IMAGES', 'READ_MEDIA_VIDEO']) {
      expect(
        manifest,
        isNot(contains('android.permission.$permission')),
        reason: permission,
      );
    }
  });

  test(
    'network and LAN cleartext access are limited to development builds',
    () {
      expect(manifest, isNot(contains('android.permission.INTERNET')));
      expect(manifest, isNot(contains('usesCleartextTraffic')));
      expect(debugManifest, contains('android.permission.INTERNET'));
      expect(debugManifest, contains('android:usesCleartextTraffic="true"'));
    },
  );
}
