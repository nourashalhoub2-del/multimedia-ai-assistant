import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/session/answer_language_guard.dart';
import 'package:viewsense_flutter/session/capabilities.dart';

BackendCapabilities _caps(
  Map<String, String> cert, {
  String provider = 'local_smol',
  List<String> languages = const ['en'],
}) {
  return BackendCapabilities(
    objectDetection: ComponentAvailability.notConfigured,
    textReading: ComponentAvailability.notConfigured,
    speechToText: ComponentAvailability.ready,
    textToSpeech: ComponentAvailability.notConfigured,
    frameAnalysisEnabled: true,
    voiceQuestionsEnabled: true,
    liveStreamingEnabled: true,
    answerProvider: provider,
    answerLanguages: languages,
    answerLanguageCertification: cert,
  );
}

void main() {
  test('grounded and local model providers support voice answers; unknown stays disabled', () {
    for (final provider in ['grounded', 'local_smol']) {
      final caps = _caps({'en': 'certified'}, provider: provider);
      expect(caps.canAskByVoice && caps.hasVoiceAnswerProvider, isTrue);
    }
    expect(_caps({}, provider: 'mock').hasVoiceAnswerProvider, isFalse);
    expect(_caps({}, provider: '').hasVoiceAnswerProvider, isFalse);
  });
  test('Arabic locale uses English answer when Arabic not certified', () {
    final guard = AnswerLanguageGuard(
      _caps({
        'en': 'certified',
        'ar': 'not_certified_pending_tasks_21_33_34_47',
      }),
    );
    expect(guard.canRequestAnswersIn('ar'), isFalse);
    expect(guard.canRequestAnswersIn('en'), isTrue);
    final answerLanguage = guard.canRequestAnswersIn('ar') ? 'ar' : 'en';
    expect(answerLanguage, 'en');
  });
  test('explicit draft availability requests Arabic without claiming certification', () {
    final caps = _caps(
      {'en': 'certified', 'ar': 'draft_provider_only_not_benchmarked'},
      languages: const ['en', 'ar'],
    );
    expect(AnswerLanguageGuard(caps).canRequestAnswersIn('ar'), isTrue);
    expect(caps.isAnswerGenerationCertified('ar'), isFalse);
    final disabled = _caps({
      'en': 'certified',
      'ar': 'draft_provider_only_not_benchmarked',
    });
    expect(AnswerLanguageGuard(disabled).canRequestAnswersIn('ar'), isFalse);
  });
}
