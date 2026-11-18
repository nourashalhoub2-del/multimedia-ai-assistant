import '../session/owner_session.dart';
import 'session_data_client.dart';

/// A read-only dashboard credential issued by
/// `POST /sessions/{session_id}/viewer-grants` (session-auth contract §3.4).
///
/// The credential is a bearer secret: keep it in memory only and never log it.
class ViewerGrant {
  const ViewerGrant({
    required this.sessionId,
    required this.viewerCredential,
    required this.expiresAt,
  });

  final String sessionId;
  final String viewerCredential;
  final DateTime expiresAt;

  @override
  String toString() => 'ViewerGrant(sessionId: $sessionId, expiresAt: $expiresAt)';
}

/// Owner-only client that issues a dashboard viewer grant.
///
/// Uses a non-retrying transport by default: each successful POST consumes one
/// of the session's limited viewer grants (`MAX_VIEWER_GRANTS_PER_SESSION`), so
/// an automatic retry after a lost response could silently use up a second one.
class ViewerGrantClient {
  ViewerGrantClient({
    String baseUrl = kApiBaseUrl,
    JsonHttpTransport? transport,
  }) : _base = _parseApiBase(baseUrl),
       _transport = transport ?? DartIoJsonHttpTransport();

  final Uri? _base;
  final JsonHttpTransport _transport;

  Future<ViewerGrant> createViewerGrant(OwnerSession session) async {
    final base = _base;
    if (base == null) {
      throw const SessionDataException(SessionDataFailure.notConfigured);
    }
    final JsonHttpResponse response;
    try {
      response = await _transport.send(
        method: 'POST',
        uri: base.resolve(
          'sessions/${Uri.encodeComponent(session.sessionId)}/viewer-grants',
        ),
        headers: {
          'Authorization': 'Bearer ${session.bearerCredential}',
          'Accept': 'application/json',
        },
        body: const {},
      );
    } on Object {
      throw const SessionDataException(SessionDataFailure.unavailable);
    }
    _mapErrors(response);
    return _parse(response.body, session.sessionId);
  }

  static ViewerGrant _parse(Map<String, Object?> body, String expectedSessionId) {
    final sessionId = body['session_id'];
    if (sessionId is! String) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    if (sessionId != expectedSessionId) {
      throw const SessionDataException(SessionDataFailure.sessionMismatch);
    }
    final credential = body['credential'];
    if (credential is! Map<String, Object?>) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    final token = credential['access_token'];
    final expires = credential['expires_at'];
    if (credential['role'] != 'viewer' ||
        credential['token_type'] != 'bearer' ||
        token is! String ||
        token.isEmpty ||
        expires is! String) {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    final DateTime expiresAt;
    try {
      expiresAt = DateTime.parse(expires).toUtc();
    } on FormatException {
      throw const SessionDataException(SessionDataFailure.invalidResponse);
    }
    return ViewerGrant(
      sessionId: sessionId,
      viewerCredential: token,
      expiresAt: expiresAt,
    );
  }

  static void _mapErrors(JsonHttpResponse response) {
    final status = response.statusCode;
    if (status == 201) return;
    if (status == 401) {
      throw const SessionDataException(SessionDataFailure.unauthorized);
    }
    if (status == 403) {
      throw const SessionDataException(SessionDataFailure.forbidden);
    }
    if (status == 404) {
      throw const SessionDataException(SessionDataFailure.notFound);
    }
    if (status == 409) {
      throw const SessionDataException(SessionDataFailure.viewerGrantLimit);
    }
    if (status == 429) {
      final seconds = int.tryParse(response.headers['retry-after'] ?? '');
      throw SessionDataException(
        SessionDataFailure.rateLimited,
        retryAfter: seconds == null ? null : Duration(seconds: seconds),
      );
    }
    if (status >= 500) {
      throw const SessionDataException(SessionDataFailure.unavailable);
    }
    throw const SessionDataException(SessionDataFailure.invalidResponse);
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
