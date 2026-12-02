import 'capabilities.dart';

/// Uses backend capability data only — never hard-codes certification.
class AnswerLanguageGuard {
  const AnswerLanguageGuard(this._capabilities);

  final BackendCapabilities? _capabilities;

  /// Requires advertised availability and certification or explicit draft status.
  /// When absent, only English requests are offered.
  bool canRequestAnswersIn(String languageCode) {
    final caps = _capabilities;
    if (caps == null) return languageCode == 'en';
    return caps.answerLanguages.contains(languageCode) &&
        (caps.isAnswerGenerationCertified(languageCode) ||
            caps.certificationStatus(languageCode) ==
                'draft_provider_only_not_benchmarked');
  }

  bool get hasBackendCertificationReport =>
      _capabilities?.hasAnswerCertificationReport ?? false;
}

String certificationDisplayLabel(
  String backendToken,
  String Function() certified,
  String Function() notCertified,
  String Function() draft,
  String Function() unknown,
) {
  if (backendToken == 'certified') return certified();
  if (backendToken.contains('draft')) return draft();
  if (backendToken.contains('not_certified')) return notCertified();
  if (backendToken.isEmpty) return unknown();
  return unknown();
}
