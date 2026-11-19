import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/session/answer_language_guard.dart';
import 'package:viewsense_flutter/session/capabilities.dart';

BackendCapabilities _caps(Map<String, String> cert) {
  return BackendCapabilities(
    objectDetection: ComponentAvailability.notConfigured,
    textReading: ComponentAvailability.notConfigured,
    speechToText: ComponentAvailability.ready,
    textToSpeech: ComponentAvailability.notConfigured,
    frameAnalysisEnabled: true,
    voiceQuestionsEnabled: true,
    liveStreamingEnabled: true,
    answerProvider: 'local_smol',
    answerLanguages: const ['en'],
    answerLanguageCertification: cert,
  );
}

void main() {
  test('Arabic locale uses English answer when Arabic not certified', () {
    final guard = AnswerLanguageGuard(_caps({
      'en': 'certified',
      'ar': 'not_certified_pending_tasks_21_33_34_47',
    }));
    expect(guard.canRequestAnswersIn('ar'), isFalse);
    expect(guard.canRequestAnswersIn('en'), isTrue);
    final answerLanguage = guard.canRequestAnswersIn('ar') ? 'ar' : 'en';
    expect(answerLanguage, 'en');
  });
}
