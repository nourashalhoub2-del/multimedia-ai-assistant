import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/speech/answer_playback.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('flutter_tts');
  final calls = <MethodCall>[];
  var installed = true;
  setUp(() {
    calls.clear(); installed = true;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      return switch (call.method) {
        'getDefaultEngine' => 'com.google.android.tts',
        'getEngines' => ['com.google.android.tts'],
        'getVoices' => [{'name': 'Arabic', 'locale': 'ar-SA'}],
        'isLanguageInstalled' => installed,
        _ => 1,
      };
    });
  });
  tearDown(() => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(channel, null));

  for (final language in ['en', 'ar']) {
    test('$language selects correct installed TTS locale', () async {
      final playback = AnswerPlayback();
      await playback.speakText('test', languageCode: language);
      expect(calls.singleWhere((c) => c.method == 'setLanguage').arguments,
          language == 'ar' ? 'ar-SA' : 'en-US');
      expect(playback.isPlaying, isFalse);
    });
  }
  test('missing Arabic voice is explicit and releases answer priority', () async {
    installed = false;
    final playback = AnswerPlayback();
    await expectLater(playback.speakText('اختبار', languageCode: 'ar'),
        throwsA(isA<ArabicVoiceUnavailable>()));
    expect(calls.where((c) => c.method == 'speak'), isEmpty);
    expect(playback.isPlaying, isFalse);
  });
}
