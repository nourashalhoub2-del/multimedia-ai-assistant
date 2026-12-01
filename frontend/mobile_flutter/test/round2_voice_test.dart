// Round 2 (A7): natural on-device voice selection. How it sounds needs a phone test.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/localization/locale_controller.dart';
import 'package:viewsense_flutter/screens/settings_screen.dart';
import 'package:viewsense_flutter/settings/app_preferences.dart';
import 'package:viewsense_flutter/speech/answer_playback.dart';
import 'package:viewsense_flutter/speech/voice_selection.dart';

import 'helpers.dart';

const _voices = [
  {'name': 'en-us-x-sfg-local', 'locale': 'en-US', 'quality': '300'},
  {'name': 'en-us-x-tpf-network', 'locale': 'en-US', 'quality': '400'},
  {'name': 'en-in-x-ene-compact', 'locale': 'en-IN', 'quality': '200'},
  {'name': 'ar-xa-x-arz-network', 'locale': 'ar-XA', 'quality': '400'},
  {'name': 'fr-fr-x-frc-local', 'locale': 'fr-FR'},
];

void main() {
  test('the most natural English and Arabic voices rank first', () {
    final en = rankVoices(_voices, 'en');
    expect(en.first.name, 'en-us-x-tpf-network');
    expect(en.last.name, 'en-in-x-ene-compact');
    expect(en.map((v) => v.locale), isNot(contains('fr-FR')));
    expect(rankVoices(_voices, 'ar').single.name, 'ar-xa-x-arz-network');
    expect(rankVoices(null, 'en'), isEmpty);
  });

  test('answers are spoken sentence by sentence', () {
    expect(speechSentences('I can see a chair. It is on the left! Ok?'),
        ['I can see a chair.', 'It is on the left!', 'Ok?']);
    expect(speechSentences('في الصورة كرسيان. هل تريد المزيد؟'), ['في الصورة كرسيان.', 'هل تريد المزيد؟']);
  });

  test('speech chunks preserve punctuation and sentence context without oversized requests', () {
    expect(speechChunks('Hello there. How are you?'), ['Hello there. How are you?']);
    final text = List.filled(100, 'a word.').join(' ');
    final chunks = speechChunks(text);
    expect(chunks.every((chunk) => chunk.length <= 350), isTrue);
    expect(chunks.join(' '), text);
  });

  group('device TTS', () {
    const channel = MethodChannel('flutter_tts');
    final calls = <MethodCall>[];
    setUp(() {
      calls.clear();
      TestWidgetsFlutterBinding.ensureInitialized();
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, (call) async {
        calls.add(call);
        return switch (call.method) {
          'getVoices' => _voices,
          'getDefaultEngine' => 'com.google.android.tts',
          'getEngines' => ['com.google.android.tts'],
          'isLanguageInstalled' => true,
          _ => 1,
        };
      });
    });
    tearDown(() => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, null));

    test('automatic voice uses local speech with calm rate and normal pitch', () async {
      await AnswerPlayback().speakText('Hello there. Two sentences.', languageCode: 'en');
      expect(calls.where((c) => c.method == 'setVoice').single.arguments,
          {'name': 'en-us-x-sfg-local', 'locale': 'en-US'});
      expect(calls.where((c) => c.method == 'setSpeechRate').single.arguments, AnswerPlayback.speechRate);
      expect(calls.where((c) => c.method == 'setPitch').single.arguments, 1.0);
      expect(calls.where((c) => c.method == 'speak').map((c) => c.arguments),
          ['Hello there. Two sentences.']);
    });

    test('the voice picked in Settings wins', () async {
      await AnswerPlayback(preferredVoice: (_) => 'en-us-x-tpf-network')
          .speakText('Hi.', languageCode: 'en');
      expect((calls.firstWhere((c) => c.method == 'setVoice').arguments as Map)['name'], 'en-us-x-tpf-network');
    });

    test('repeated speech keeps the selected voice instead of resetting its language', () async {
      final playback = AnswerPlayback(preferredVoice: (_) => 'en-us-x-sfg-local');
      await playback.speakText('First answer.', languageCode: 'en');
      await playback.speakText('Second answer.', languageCode: 'en');
      expect(calls.where((call) => call.method == 'setLanguage').length, 1);
      expect(calls.where((call) => call.method == 'setVoice').length, 1);
    });
  });

  testWidgets('Settings lists voices and tests the chosen one', (tester) async {
    final catalog = _Catalog();
    final preferences = AppPreferences();
    addTearDown(preferences.dispose);
    await tester.pumpWidget(LocaleScope(
      controller: LocaleController(const Locale('en')),
      child: MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SettingsScreen(preferences: preferences, answerPlayback: catalog)),
      ),
    ));
    await tester.pumpAndSettle();
    await openMoreSettings(tester);
    await scrollAndTap(tester, find.byKey(const Key('settings-voice')));
    await scrollAndTap(tester, find.byKey(const Key('settings-voice-en-us-x-sfg-local')));
    expect(preferences.voiceFor('en'), 'en-us-x-sfg-local');
    await scrollAndTap(tester, find.byKey(const Key('settings-voice-test')));
    expect(catalog.previews, ['en:en-us-x-sfg-local']);
    await scrollAndTap(tester, find.byKey(const Key('settings-voice-automatic')));
    expect(preferences.voiceFor('en'), isNull);
  });
}

class _Catalog extends AnswerPlayback {
  final List<String> previews = [];

  @override
  Future<List<TtsVoiceOption>> availableVoices(String languageCode) async => rankVoices(_voices, languageCode);

  @override
  Future<void> previewVoice(String languageCode, String? voiceName) async =>
      previews.add('$languageCode:$voiceName');
}
