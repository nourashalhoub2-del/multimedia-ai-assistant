import 'dart:convert';
import 'dart:io';

import 'owner_session.dart' show kApiBaseUrl;

/// State of one backend AI component, as reported by GET /capabilities.
///
/// Only `ready` means the component loaded; it does NOT mean recognition
/// quality was evaluated. Unknown values are treated as not available.
enum ComponentAvailability { ready, notLoaded, notConfigured, unavailable }

ComponentAvailability _availability(Object? value) => switch (value) {
  'ready' => ComponentAvailability.ready,
  'not_loaded' => ComponentAvailability.notLoaded,
  'not_configured' => ComponentAvailability.notConfigured,
  _ => ComponentAvailability.unavailable,
};

/// Typed view of the backend's public capability report. Contains no
/// credentials, paths or session data.
/// Piper Arabic TTS demo gating (Task 34) — separate from VLM answer certification.
class TextToSpeechArabicInfo {
  const TextToSpeechArabicInfo({
    required this.demoStatus,
    required this.englishConfigured,
    required this.arabicConfigured,
  });

  final String? demoStatus;
  final bool englishConfigured;
  final bool arabicConfigured;

  static TextToSpeechArabicInfo? fromJson(Object? value) {
    if (value is! Map<String, Object?>) return null;
    return TextToSpeechArabicInfo(
      demoStatus: value['demo_status'] as String?,
      englishConfigured: value['english_configured'] == true,
      arabicConfigured: value['arabic_configured'] == true,
    );
  }
}

class BackendCapabilities {
  const BackendCapabilities({
    required this.objectDetection,
    required this.textReading,
    required this.speechToText,
    required this.textToSpeech,
    required this.frameAnalysisEnabled,
    required this.voiceQuestionsEnabled,
    required this.liveStreamingEnabled,
    this.proactiveAlertsEnabled = false,
    this.imageStorageEnabled = false,
    this.backendLiveAnonymizationEnabled = false,
    required this.answerProvider,
    required this.answerLanguages,
    required this.answerLanguageCertification,
    this.speechToTextReason,
    this.textToSpeechArabic,
  });

  final ComponentAvailability objectDetection;
  final ComponentAvailability textReading;
  final ComponentAvailability speechToText;
  final String? speechToTextReason;
  final ComponentAvailability textToSpeech;
  final bool frameAnalysisEnabled;
  final bool voiceQuestionsEnabled;
  final bool liveStreamingEnabled;
  final bool proactiveAlertsEnabled;
  final bool imageStorageEnabled;
  final bool backendLiveAnonymizationEnabled;
  final String answerProvider;

  /// Languages the configured VLM may accept (not the same as certification).
  final List<String> answerLanguages;

  /// Backend-authoritative certification map (empty when absent — fail closed).
  final Map<String, String> answerLanguageCertification;
  final TextToSpeechArabicInfo? textToSpeechArabic;

  /// Features the UI may offer. Anything not explicitly enabled stays off.
  bool get canAnalyseFrames => frameAnalysisEnabled;
  bool get hasVoiceAnswerProvider =>
      answerProvider == 'grounded' || answerProvider == 'local_smol';
  bool get canAskByVoice =>
      voiceQuestionsEnabled &&
      (speechToText == ComponentAvailability.ready ||
          speechToText == ComponentAvailability.notLoaded);

  bool get hasAnswerCertificationReport =>
      answerLanguageCertification.isNotEmpty;

  /// True only when the backend explicitly labels the language `certified`.
  bool isAnswerGenerationCertified(String languageCode) {
    if (!hasAnswerCertificationReport) return false;
    return answerLanguageCertification[languageCode] == 'certified';
  }

  /// Raw certification token from the backend (empty when unknown).
  String certificationStatus(String languageCode) =>
      answerLanguageCertification[languageCode] ?? '';

  static BackendCapabilities fromJson(Map<String, Object?> json) {
    ComponentAvailability state(String key) {
      final component = json[key];
      if (component is! Map<String, Object?>) {
        throw const FormatException('component missing');
      }
      return _availability(component['state']);
    }

    String? reason(String key) {
      final component = json[key];
      if (component is! Map<String, Object?>) return null;
      final value = component['reason'];
      return value is String && value.isNotEmpty ? value : null;
    }

    bool flag(String key) => json[key] == true; // absent/invalid -> false
    final languages = json['answer_languages'];
    final certRaw = json['answer_language_certification'];
    final certification = <String, String>{};
    if (certRaw is Map) {
      for (final entry in certRaw.entries) {
        final key = entry.key;
        final value = entry.value;
        if (key is String && value is String && key.isNotEmpty) {
          certification[key] = value;
        }
      }
    }
    if (json['frame_ingestion_enabled'] is! bool) {
      throw const FormatException('frame_ingestion_enabled missing');
    }
    return BackendCapabilities(
      objectDetection: state('object_detection'),
      textReading: state('ocr'),
      speechToText: state('speech_to_text'),
      speechToTextReason: reason('speech_to_text'),
      textToSpeech: state('text_to_speech'),
      frameAnalysisEnabled: flag('frame_ingestion_enabled'),
      voiceQuestionsEnabled: flag('voice_questions_enabled'),
      liveStreamingEnabled: flag('media_streaming_enabled'),
      proactiveAlertsEnabled: flag('proactive_alerts_enabled'),
      imageStorageEnabled: flag('private_image_storage_enabled'),
      backendLiveAnonymizationEnabled: flag('backend_live_anonymization_enabled'),
      answerProvider: json['answer_provider'] as String? ?? '',
      answerLanguages: languages is List
          ? languages.whereType<String>().toList(growable: false)
          : const [],
      answerLanguageCertification: certification,
      textToSpeechArabic: TextToSpeechArabicInfo.fromJson(
        json['text_to_speech_arabic'],
      ),
    );
  }
}

enum CapabilitiesFailure { notConfigured, unavailable, invalidResponse }

class CapabilitiesException implements Exception {
  const CapabilitiesException(this.failure);
  final CapabilitiesFailure failure;
}

/// Minimal GET-only transport (public endpoints; never sends credentials).
abstract interface class JsonGetTransport {
  Future<(int, Object?)> get(Uri uri);
}

class DartIoJsonGetTransport implements JsonGetTransport {
  @override
  Future<(int, Object?)> get(Uri uri) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 6);
    try {
      final request = await client.getUrl(uri);
      request.headers.set(HttpHeaders.acceptHeader, 'application/json');
      final response = await request.close().timeout(
        const Duration(seconds: 8),
      );
      // Bounded read: the capability report is small.
      final bytes = <int>[];
      await for (final chunk in response.timeout(const Duration(seconds: 8))) {
        bytes.addAll(chunk);
        if (bytes.length > 64 * 1024) {
          throw const CapabilitiesException(
            CapabilitiesFailure.invalidResponse,
          );
        }
      }
      final text = utf8.decode(bytes, allowMalformed: false);
      return (response.statusCode, text.isEmpty ? null : jsonDecode(text));
    } finally {
      client.close(force: true);
    }
  }
}

class CapabilitiesClient {
  CapabilitiesClient({
    String baseUrl = kApiBaseUrl,
    JsonGetTransport? transport,
  }) : _base = _parse(baseUrl),
       _transport = transport ?? DartIoJsonGetTransport();

  final Uri? _base;
  final JsonGetTransport _transport;

  Future<BackendCapabilities> fetch() async {
    final base = _base;
    if (base == null) {
      throw const CapabilitiesException(CapabilitiesFailure.notConfigured);
    }
    final (int, Object?) result;
    try {
      result = await _transport.get(base.resolve('capabilities'));
    } on CapabilitiesException {
      rethrow;
    } on Object {
      throw const CapabilitiesException(CapabilitiesFailure.unavailable);
    }
    final (status, body) = result;
    if (status >= 500 || status == 404) {
      throw const CapabilitiesException(CapabilitiesFailure.unavailable);
    }
    if (status != 200 || body is! Map<String, Object?>) {
      throw const CapabilitiesException(CapabilitiesFailure.invalidResponse);
    }
    try {
      return BackendCapabilities.fromJson(body);
    } on FormatException {
      throw const CapabilitiesException(CapabilitiesFailure.invalidResponse);
    }
  }

  static Uri? _parse(String value) {
    final uri = Uri.tryParse(value.trim());
    if (value.trim().isEmpty ||
        uri == null ||
        !uri.hasScheme ||
        uri.host.isEmpty) {
      return null;
    }
    return uri.replace(
      path: uri.path.endsWith('/') ? uri.path : '${uri.path}/',
    );
  }
}
