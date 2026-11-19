import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/session/answer_language_guard.dart';
import 'package:viewsense_flutter/session/capabilities.dart';

BackendCapabilities _caps(Map<String, String> cert) => BackendCapabilities(
      objectDetection: ComponentAvailability.notConfigured,
      textReading: ComponentAvailability.notConfigured,
      speechToText: ComponentAvailability.notConfigured,
      textToSpeech: ComponentAvailability.notConfigured,
      frameAnalysisEnabled: false,
      voiceQuestionsEnabled: false,
      liveStreamingEnabled: false,
      answerProvider: 'mock',
      answerLanguages: const ['en', 'ar'],
      answerLanguageCertification: cert,
    );

void main() {
  test('guard uses backend certified flag only', () {
    final guard = AnswerLanguageGuard(
      _caps({'en': 'certified', 'ar': 'not_certified_pending_tasks_21_33_34_47'}),
    );
    expect(guard.canRequestAnswersIn('en'), isTrue);
    expect(guard.canRequestAnswersIn('ar'), isFalse);
  });

  test('guard without report allows english only', () {
    final guard = AnswerLanguageGuard(null);
    expect(guard.canRequestAnswersIn('en'), isTrue);
    expect(guard.canRequestAnswersIn('ar'), isFalse);
  });
}
