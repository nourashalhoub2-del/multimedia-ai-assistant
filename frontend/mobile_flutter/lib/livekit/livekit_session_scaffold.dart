/// LiveKit scaffold — no real room join until token path is device-verified.
library;

enum LiveKitConnectionState {
  idle,
  fetchingToken,
  connecting,
  connected,
  disconnected,
  error,
}

class LiveKitSessionConfig {
  const LiveKitSessionConfig({
    required this.apiBaseUrl,
    required this.sessionId,
    required this.sessionBearer,
    required this.role,
  });

  final String apiBaseUrl;
  final String sessionId;
  final String sessionBearer;
  final String role;
}

class LiveKitTokenResponse {
  const LiveKitTokenResponse({
    required this.token,
    required this.url,
    required this.roomName,
  });

  final String token;
  final String url;
  final String roomName;

  factory LiveKitTokenResponse.fromJson(Map<String, dynamic> json) {
    final url = json['livekit_url'] ?? json['url'];
    return LiveKitTokenResponse(
      token: json['token'] as String,
      url: url! as String,
      roomName: json['room_name'] as String,
    );
  }
}

/// Publisher/subscriber boundary for a future LiveKit Flutter plugin.
abstract class LiveKitRoomHandle {
  LiveKitConnectionState get state;
  Future<void> connect();
  Future<void> disconnect();
  Future<void> publishData(List<int> payload, {bool reliable = true});
}

class UnverifiedLiveKitRoom implements LiveKitRoomHandle {
  UnverifiedLiveKitRoom(this._token);

  final LiveKitTokenResponse _token;
  LiveKitConnectionState _state = LiveKitConnectionState.idle;

  @override
  LiveKitConnectionState get state => _state;

  String? get roomName => _token.roomName;

  @override
  Future<void> connect() async {
    _state = LiveKitConnectionState.error;
    throw UnsupportedError(
      'LiveKit connect is scaffold-only; native SDK not wired.',
    );
  }

  @override
  Future<void> disconnect() async {
    _state = LiveKitConnectionState.disconnected;
  }

  @override
  Future<void> publishData(List<int> payload, {bool reliable = true}) async {
    throw UnsupportedError(
      'LiveKit data publish is scaffold-only.',
    );
  }
}
