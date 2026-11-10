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
class BackendCapabilities {
  const BackendCapabilities({
    required this.objectDetection,
    required this.textReading,
    required this.speechToText,
    required this.textToSpeech,
    required this.frameAnalysisEnabled,
    required this.voiceQuestionsEnabled,
    required this.liveStreamingEnabled,
    required this.answerLanguages,
  });

  final ComponentAvailability objectDetection;
  final ComponentAvailability textReading;
  final ComponentAvailability speechToText;
  final ComponentAvailability textToSpeech;
  final bool frameAnalysisEnabled;
  final bool voiceQuestionsEnabled;
  final bool liveStreamingEnabled;
  final List<String> answerLanguages;

  /// Features the UI may offer. Anything not explicitly enabled stays off.
  bool get canAnalyseFrames => frameAnalysisEnabled;
  bool get canAskByVoice =>
      voiceQuestionsEnabled && speechToText == ComponentAvailability.ready;

  static BackendCapabilities fromJson(Map<String, Object?> json) {
    ComponentAvailability state(String key) {
      final component = json[key];
      if (component is! Map<String, Object?>) {
        throw const FormatException('component missing');
      }
      return _availability(component['state']);
    }

    bool flag(String key) => json[key] == true; // absent/invalid -> false
    final languages = json['answer_languages'];
    if (json['frame_ingestion_enabled'] is! bool) {
      throw const FormatException('frame_ingestion_enabled missing');
    }
    return BackendCapabilities(
      objectDetection: state('object_detection'),
      textReading: state('ocr'),
      speechToText: state('speech_to_text'),
      textToSpeech: state('text_to_speech'),
      frameAnalysisEnabled: flag('frame_ingestion_enabled'),
      voiceQuestionsEnabled: flag('voice_questions_enabled'),
      liveStreamingEnabled: flag('media_streaming_enabled'),
      answerLanguages: languages is List
          ? languages.whereType<String>().toList(growable: false)
          : const [],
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
  CapabilitiesClient({String baseUrl = kApiBaseUrl, JsonGetTransport? transport})
    : _base = _parse(baseUrl),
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
    if (value.trim().isEmpty || uri == null || !uri.hasScheme || uri.host.isEmpty) {
      return null;
    }
    return uri.replace(path: uri.path.endsWith('/') ? uri.path : '${uri.path}/');
  }
}
