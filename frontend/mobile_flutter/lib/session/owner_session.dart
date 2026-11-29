import 'dart:convert';
import 'dart:io';

const String kSessionConsentPolicyVersion = '2026-11-draft';
const bool kBackendPrivacyPrototype = bool.fromEnvironment('VIEWSENSE_BACKEND_PRIVACY_PROTOTYPE');
const String kApiBaseUrl = String.fromEnvironment('VIEWSENSE_API_BASE_URL');

class SessionConsent {
  const SessionConsent({
    required this.camera,
    required this.microphone,
    required this.liveStream,
    this.imageStorage = false,
    this.localOriginalProcessing = false,
  });

  const SessionConsent.none()
    : camera = false,
      microphone = false,
      liveStream = false,
      imageStorage = false,
      localOriginalProcessing = false;

  final bool camera;
  final bool microphone;
  final bool liveStream;
  final bool imageStorage;
  final bool localOriginalProcessing;

  SessionConsent copyWith({bool? imageStorage}) => SessionConsent(
    camera: camera,
    microphone: microphone,
    liveStream: liveStream,
    imageStorage: imageStorage ?? this.imageStorage,
    localOriginalProcessing: localOriginalProcessing,
  );

  Map<String, Object> toJson() => {
    'policy_version': localOriginalProcessing
        ? 'backend-live-anonymization-v1' : kSessionConsentPolicyVersion,
    'camera': camera,
    'microphone': microphone,
    'live_stream': liveStream,
    'media_persistence': false,
    'image_storage': imageStorage,
  };
}

/// Owner credential held only in memory by the mobile app.
class OwnerSession {
  const OwnerSession({
    required this.sessionId,
    required this.accessToken,
    required this.expiresAt,
    required this.consent,
  });

  final String sessionId;
  final String accessToken;
  final DateTime expiresAt;
  final SessionConsent consent;

  /// In-memory bearer secret for authenticated API calls (never log).
  String get bearerCredential => accessToken;

  OwnerSession withConsent(SessionConsent value) => OwnerSession(
    sessionId: sessionId,
    accessToken: accessToken,
    expiresAt: expiresAt,
    consent: value,
  );
}

enum SessionFailure {
  notConfigured,
  unauthorized,
  forbidden,
  rateLimited,
  capacityReached,
  unavailable,
  invalidResponse,
}

class SessionException implements Exception {
  const SessionException(this.failure, {this.retryAfter});

  final SessionFailure failure;
  final Duration? retryAfter;
}

abstract interface class OwnerSessionGateway {
  Future<OwnerSession> create(SessionConsent consent);

  Future<OwnerSession> replaceConsent(
    OwnerSession session,
    SessionConsent consent,
  );

  Future<void> end(OwnerSession session);
}

class ConfiguredOwnerSessionGateway implements OwnerSessionGateway {
  ConfiguredOwnerSessionGateway({
    String baseUrl = kApiBaseUrl,
    JsonHttpTransport? transport,
  }) : _baseUri = _parseBaseUrl(baseUrl),
       _transport = transport ?? DartIoJsonHttpTransport();

  final Uri? _baseUri;
  final JsonHttpTransport _transport;

  @override
  Future<OwnerSession> create(SessionConsent consent) async {
    final response = await _send(
      method: 'POST',
      path: 'sessions',
      body: {'consent': consent.toJson()},
    );
    return _parseCreate(response, consent);
  }

  @override
  Future<OwnerSession> replaceConsent(
    OwnerSession session,
    SessionConsent consent,
  ) async {
    final response = await _send(
      method: 'PUT',
      path: 'sessions/${session.sessionId}/consent',
      headers: {'Authorization': 'Bearer ${session.accessToken}'},
      body: consent.toJson(),
    );
    _requireSuccess(response);
    return session.withConsent(consent);
  }

  @override
  Future<void> end(OwnerSession session) async {
    final response = await _send(
      method: 'POST',
      path: 'sessions/${session.sessionId}/end',
      headers: {'Authorization': 'Bearer ${session.accessToken}'},
      body: const {},
    );
    _requireSuccess(response);
  }

  Future<JsonHttpResponse> _send({
    required String method,
    required String path,
    required Map<String, Object> body,
    Map<String, String> headers = const {},
  }) async {
    final baseUri = _baseUri;
    if (baseUri == null) {
      throw const SessionException(SessionFailure.notConfigured);
    }
    try {
      final response = await _transport.send(
        method: method,
        uri: baseUri.resolve(path),
        headers: headers,
        body: body,
      );
      // Older schemas forbid the new flag. Retry only that exact rejection,
      // with storage already off; never silently discard an explicit grant.
      final consentBody = body['consent'] is Map
          ? Map<String, Object>.from(body['consent']! as Map)
          : body;
      final detail = response.body['details'] ?? response.body['detail'];
      if (response.statusCode == 422 &&
          consentBody['image_storage'] == false &&
          detail is List &&
          detail.isNotEmpty &&
          detail.every(
            (item) =>
                item is Map &&
                item['type'] == 'extra_forbidden' &&
                item['loc'] is List &&
                (item['loc'] as List).join('.') ==
                    (body.containsKey('consent')
                        ? 'body.consent.image_storage'
                        : 'body.image_storage'),
          )) {
        final legacy = Map<String, Object>.of(consentBody)
          ..remove('image_storage');
        return await _transport.send(
          method: method,
          uri: baseUri.resolve(path),
          headers: headers,
          body: body.containsKey('consent') ? {'consent': legacy} : legacy,
        );
      }
      return response;
    } on SessionException {
      rethrow;
    } on Object {
      throw const SessionException(SessionFailure.unavailable);
    }
  }

  OwnerSession _parseCreate(JsonHttpResponse response, SessionConsent consent) {
    _requireSuccess(response, expectedStatus: 201);
    try {
      final session = response.body['session']! as Map<String, Object?>;
      final credential = response.body['credential']! as Map<String, Object?>;
      if (credential['role'] != 'owner' ||
          credential['token_type'] != 'bearer') {
        throw const FormatException('Unexpected credential role or type.');
      }
      return OwnerSession(
        sessionId: session['session_id']! as String,
        accessToken: credential['access_token']! as String,
        expiresAt: DateTime.parse(credential['expires_at']! as String).toUtc(),
        consent: consent,
      );
    } on Object {
      throw const SessionException(SessionFailure.invalidResponse);
    }
  }

  void _requireSuccess(JsonHttpResponse response, {int expectedStatus = 200}) {
    if (response.statusCode == expectedStatus) return;
    final error = response.body['error'];
    if (response.statusCode == 401) {
      throw const SessionException(SessionFailure.unauthorized);
    }
    if (response.statusCode == 403) {
      throw const SessionException(SessionFailure.forbidden);
    }
    if (response.statusCode == 429) {
      final seconds = int.tryParse(response.headers['retry-after'] ?? '');
      throw SessionException(
        SessionFailure.rateLimited,
        retryAfter: seconds == null ? null : Duration(seconds: seconds),
      );
    }
    if (response.statusCode == 503 && error == 'session_capacity_reached') {
      throw const SessionException(SessionFailure.capacityReached);
    }
    if (response.statusCode >= 500) {
      throw const SessionException(SessionFailure.unavailable);
    }
    throw const SessionException(SessionFailure.invalidResponse);
  }
}

Uri? _parseBaseUrl(String value) {
  if (value.trim().isEmpty) return null;
  final uri = Uri.tryParse(value.trim());
  if (uri == null || !uri.hasScheme || uri.host.isEmpty) return null;
  final path = uri.path.endsWith('/') ? uri.path : '${uri.path}/';
  return uri.replace(path: path);
}

class JsonHttpResponse {
  const JsonHttpResponse({
    required this.statusCode,
    required this.body,
    this.headers = const {},
  });

  final int statusCode;
  final Map<String, Object?> body;
  final Map<String, String> headers;
}

abstract interface class JsonHttpTransport {
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  });
}

class DartIoJsonHttpTransport implements JsonHttpTransport {
  @override
  Future<JsonHttpResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    Map<String, Object>? body,
    Map<String, String>? queryParameters,
  }) async {
    final target = queryParameters == null || queryParameters.isEmpty
        ? uri
        : uri.replace(
            queryParameters: {...uri.queryParameters, ...queryParameters},
          );
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    try {
      final request = await client.openUrl(method, target);
      headers.forEach(request.headers.set);
      if (body != null && body.isNotEmpty) {
        request.headers.contentType = ContentType.json;
        request.write(jsonEncode(body));
      } else if (method.toUpperCase() != 'GET' &&
          method.toUpperCase() != 'HEAD') {
        request.headers.contentType = ContentType.json;
      }
      final response = await request.close().timeout(
        const Duration(seconds: 12),
      );
      final responseText = await utf8.decoder.bind(response).join();
      final decoded = responseText.isEmpty
          ? <String, Object?>{}
          : jsonDecode(responseText);
      if (decoded is! Map<String, Object?>) {
        throw const SessionException(SessionFailure.invalidResponse);
      }
      final responseHeaders = <String, String>{};
      final retryAfter = response.headers.value(HttpHeaders.retryAfterHeader);
      if (retryAfter != null) responseHeaders['retry-after'] = retryAfter;
      return JsonHttpResponse(
        statusCode: response.statusCode,
        body: decoded,
        headers: responseHeaders,
      );
    } on SessionException {
      rethrow;
    } on Object {
      throw const SessionException(SessionFailure.unavailable);
    } finally {
      client.close(force: true);
    }
  }
}
