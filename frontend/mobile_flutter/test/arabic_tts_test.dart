import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/speech/answer_playback.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('flutter_tts');
  final calls = <MethodCall>[];
  var installed = true;
  var defaultEngine = 'com.google.android.tts';
  var activeEngine = defaultEngine;
  var googleVoiceInstalled = true;
  setUp(() {
    calls.clear();
    installed = true;
    defaultEngine = 'com.google.android.tts';
    activeEngine = defaultEngine;
    googleVoiceInstalled = true;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
          calls.add(call);
          if (call.method == 'setEngine') {
            activeEngine = call.arguments as String;
          }
          return switch (call.method) {
            'getDefaultEngine' => defaultEngine,
            'getEngines' => [defaultEngine, 'com.google.android.tts'],
            'getVoices' => [
              {'name': 'Arabic', 'locale': 'ar-SA'},
            ],
            'isLanguageInstalled' =>
              installed &&
                  (activeEngine != 'com.google.android.tts' ||
                      googleVoiceInstalled),
            _ => 1,
          };
        });
  });
  tearDown(
    () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, null),
  );

  for (final language in ['en', 'ar']) {
    test('$language selects correct installed TTS locale', () async {
      final playback = AnswerPlayback();
      await playback.speakText('test', languageCode: language);
      expect(
        calls.singleWhere((c) => c.method == 'setLanguage').arguments,
        language == 'ar' ? 'ar-SA' : 'en-US',
      );
      expect(playback.isPlaying, isFalse);
    });
  }
  test(
    'missing Arabic voice is explicit and releases answer priority',
    () async {
      installed = false;
      final playback = AnswerPlayback();
      await expectLater(
        playback.speakText('اختبار', languageCode: 'ar'),
        throwsA(isA<ArabicVoiceUnavailable>()),
      );
      expect(calls.where((c) => c.method == 'speak'), isEmpty);
      expect(playback.isPlaying, isFalse);
    },
  );
  test(
    'Arabic selects Google and English restores the Samsung default',
    () async {
      defaultEngine = 'com.samsung.SMT';
      final playback = AnswerPlayback();
      await playback.speakText('هذه إجابة عربية.', languageCode: 'ar');
      await playback.speakText('English answer.', languageCode: 'en');
      expect(
        calls.where((c) => c.method == 'setEngine').map((c) => c.arguments),
        ['com.google.android.tts', 'com.samsung.SMT'],
      );
    },
  );
  test(
    'missing Google Arabic voice tries the default installed voice',
    () async {
      defaultEngine = 'com.samsung.SMT';
      googleVoiceInstalled = false;
      await AnswerPlayback().speakText('هذه إجابة عربية.', languageCode: 'ar');
      expect(
        calls.where((c) => c.method == 'setEngine').map((c) => c.arguments),
        ['com.google.android.tts', 'com.samsung.SMT'],
      );
      expect(
        calls.singleWhere((c) => c.method == 'setLanguage').arguments,
        'ar-SA',
      );
    },
  );
}
