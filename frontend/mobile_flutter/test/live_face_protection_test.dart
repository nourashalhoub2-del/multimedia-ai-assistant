import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart' as rtc;
import 'package:livekit_client/livekit_client.dart';
import 'package:viewsense_flutter/livekit/live_face_protection.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:flutter/widgets.dart';

class _Track implements rtc.MediaStreamTrack {
  int stops = 0;
  @override
  String get id => 'synthetic-camera';
  @override
  Future<void> stop() async {
    stops++;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

class _Stream implements rtc.MediaStream {
  int disposals = 0;
  @override
  Future<void> dispose() async {
    disposals++;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => null;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final calls = <String>[];
  final states = <LiveFacePrivacyState>[];
  setUp(() {
    debugDefaultTargetPlatformOverride = TargetPlatform.android;
    calls.clear();
    states.clear();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(LiveFaceProtection.channel, (call) async {
          calls.add(call.method);
          return call.method == 'status' ? {'state': 'active'} : null;
        });
  });
  tearDown(() {
    debugDefaultTargetPlatformOverride = null;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(LiveFaceProtection.channel, null);
  });

  test('attaches before publication, closes on unpublish, and cannot republish closed guard', () async {
    final guard = LiveFaceProtection(states.add);
    await guard.init(VideoProcessorOptions(track: _Track()));
    expect(calls, ['attach']);
    expect(states.last, LiveFacePrivacyState.shielded);
    final room = Room();
    await guard.onPublish(room);
    expect(calls, ['attach', 'status']);
    await guard.onUnpublish();
    await expectLater(guard.onPublish(room), throwsStateError);
    await guard.destroy();
    expect(calls.where((c) => c == 'close'), hasLength(1));
    await room.dispose();
  });

  test('native initialization failure prevents publication', () async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          LiveFaceProtection.channel,
          (_) async => throw PlatformException(code: 'privacy_unavailable'),
        );
    final guard = LiveFaceProtection(states.add);
    await expectLater(
      guard.init(VideoProcessorOptions(track: _Track())),
      throwsA(isA<PlatformException>()),
    );
    expect(
      states.every((state) => state == LiveFacePrivacyState.shielded),
      isTrue,
    );
    // Cleanup still attempts to close a potentially partially initialized guard.
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          LiveFaceProtection.channel,
          (_) async => null,
        );
    await guard.destroy();
  });

  test(
    'late initialization after stop closes instead of becoming publishable',
    () async {
      final attached = Completer<void>();
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(LiveFaceProtection.channel, (call) async {
            calls.add(call.method);
            if (call.method == 'attach') await attached.future;
            return null;
          });
      final guard = LiveFaceProtection(states.add);
      final init = guard.init(VideoProcessorOptions(track: _Track()));
      final rejected = expectLater(init, throwsStateError);
      await guard.destroy();
      attached.complete();
      await rejected;
      expect(calls, containsAllInOrder(['attach', 'close', 'close']));
      expect(states, isNot(contains(LiveFacePrivacyState.active)));
    },
  );

  test('unsupported platforms fail closed before attaching', () async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    final guard = LiveFaceProtection(states.add);
    await expectLater(
      guard.init(VideoProcessorOptions(track: _Track())),
      throwsStateError,
    );
    expect(calls, isEmpty);
  });

  test(
    'SDK sender replacement is blocked and capture stops on track restart',
    () async {
      final source = _Track();
      final stream = _Stream();
      final track = ProtectedCameraTrack(
        stream,
        source,
        const CameraCaptureOptions(),
      );
      await expectLater(track.restartTrack(), throwsStateError);
      expect(source.stops, 1);
      expect(stream.disposals, 1);
      await track.dispose();
    },
  );

  testWidgets(
    'status polling reports shielding and ignores late results after disposal',
    (tester) async {
      final guard = LiveFaceProtection(states.add);
      await guard.init(VideoProcessorOptions(track: _Track()));
      await tester.pump(const Duration(seconds: 1));
      expect(states.last, LiveFacePrivacyState.active);
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(LiveFaceProtection.channel, (call) async {
            return call.method == 'status' ? {'state': 'shielded'} : null;
          });
      await tester.pump(const Duration(seconds: 1));
      expect(states.last, LiveFacePrivacyState.shielded);
      await guard.destroy();
      await tester.pump(const Duration(seconds: 2));
      expect(states.last, LiveFacePrivacyState.shielded);
      debugDefaultTargetPlatformOverride = null;
    },
  );

  test('English/Arabic status warns about missed faces and distinguishes raw local preview', () async {
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    final ar = await AppLocalizations.delegate.load(const Locale('ar'));
    expect(en.liveFacePrivacyActive, contains('anonymity is not guaranteed'));
    expect(en.localFacePrivacyUnprotected, contains('not anonymized'));
    expect(ar.liveFacePrivacyActive, contains('لا يُضمن'));
    expect(ar.liveFacePrivacyShielded, contains('يُحجب'));
    expect(ar.localFacePrivacyUnprotected, contains('لا تُطمس'));
  });
}
