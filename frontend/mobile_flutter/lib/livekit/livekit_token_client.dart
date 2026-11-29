import '../network/retrying_json_transport.dart';
import '../session/owner_session.dart';

/// Parsed POST /api/v1/livekit/token response (publisher role).
class LiveKitPublisherToken {
  const LiveKitPublisherToken({
    required this.jwt,
    required this.livekitUrl,
    required this.roomName,
    this.expiresAt,
  });

  final String jwt;
  final String livekitUrl;
  final String roomName;
  final DateTime? expiresAt;

  factory LiveKitPublisherToken.fromJson(Map<String, Object?> json) {
    final expiresRaw = json['expires_at'];
    DateTime? expiresAt;
    if (expiresRaw is String) {
      expiresAt = DateTime.tryParse(expiresRaw);
    }
    return LiveKitPublisherToken(
      jwt: json['token']! as String,
      livekitUrl: json['livekit_url']! as String,
      roomName: json['room_name']! as String,
      expiresAt: expiresAt,
    );
  }
}

enum LiveKitTokenFailure {
  notConfigured,
  unauthorized,
  forbidden,
  rateLimited,
  streamingDisabled,
  unavailable,
  invalidResponse,
}

class LiveKitTokenException implements Exception {
  const LiveKitTokenException(this.failure, {this.retryAfter});

  final LiveKitTokenFailure failure;
  final Duration? retryAfter;
}

class LiveKitTokenClient {
  LiveKitTokenClient({
    String baseUrl = kApiBaseUrl,
    JsonHttpTransport? transport,
  }) : _base = _parseApiBase(baseUrl),
       _transport = transport ??
           RetryingJsonHttpTransport(DartIoJsonHttpTransport());

  final Uri? _base;
  final JsonHttpTransport _transport;

  Future<LiveKitPublisherToken> fetchPublisherToken({
    required String sessionId,
    required String sessionBearer,
  }) async {
    final base = _base;
    if (base == null) {
      throw const LiveKitTokenException(LiveKitTokenFailure.notConfigured);
    }
    final response = await _send(
      base.resolve('livekit/token'),
      sessionBearer,
      {
        'session_id': sessionId,
        'role': 'publisher',
      },
    );
    final token = _parse(response);
    if (kBackendPrivacyPrototype && !token.roomName.endsWith('-raw')) {
      throw const LiveKitTokenException(LiveKitTokenFailure.forbidden);
    }
    return token;
  }

  Future<JsonHttpResponse> _send(
    Uri uri,
    String sessionBearer,
    Map<String, Object> body,
  ) async {
    try {
      return await _transport.send(
        method: 'POST',
        uri: uri,
        headers: {'Authorization': 'Bearer $sessionBearer'},
        body: body,
      );
    } on SessionException {
      throw const LiveKitTokenException(LiveKitTokenFailure.unavailable);
    } on Object {
      throw const LiveKitTokenException(LiveKitTokenFailure.unavailable);
    }
  }

  LiveKitPublisherToken _parse(JsonHttpResponse response) {
    if (response.statusCode == 401) {
      throw const LiveKitTokenException(LiveKitTokenFailure.unauthorized);
    }
    if (response.statusCode == 403) {
      throw const LiveKitTokenException(LiveKitTokenFailure.forbidden);
    }
    if (response.statusCode == 429) {
      final retry = response.headers['retry-after'];
      Duration? after;
      if (retry != null) {
        final seconds = int.tryParse(retry);
        if (seconds != null) after = Duration(seconds: seconds);
      }
      throw LiveKitTokenException(
        LiveKitTokenFailure.rateLimited,
        retryAfter: after,
      );
    }
    if (response.statusCode == 503) {
      final error = response.body['error'];
      if (error == 'streaming_disabled') {
        throw const LiveKitTokenException(LiveKitTokenFailure.streamingDisabled);
      }
      throw const LiveKitTokenException(LiveKitTokenFailure.unavailable);
    }
    if (response.statusCode != 200) {
      throw const LiveKitTokenException(LiveKitTokenFailure.invalidResponse);
    }
    try {
      return LiveKitPublisherToken.fromJson(response.body);
    } on Object {
      throw const LiveKitTokenException(LiveKitTokenFailure.invalidResponse);
    }
  }

  static Uri? _parseApiBase(String value) {
    final uri = Uri.tryParse(value.trim());
    if (value.trim().isEmpty || uri == null || !uri.hasScheme || uri.host.isEmpty) {
      return null;
    }
    final path = uri.path.endsWith('/') ? uri.path : '${uri.path}/';
    return uri.replace(path: path);
  }
}
