/// Testable boundary around the LiveKit native room (Task 29).
abstract class LiveKitRoomPort {
  Future<void> connect({required String url, required String token});

  Future<void> setCameraEnabled(bool enabled);

  Future<void> setMicrophoneEnabled(bool enabled);

  Future<void> disconnect();

  /// Task 37 — unreliable/reliable data channel (no A/V).
  Future<void> publishData(List<int> payload, {bool reliable = true});

  /// Task 51 — operator → mobile data (subscribe side on publisher participant).
  void setDataHandler(void Function(List<int> payload)? handler);

  void setConnectionHandlers({
    void Function()? onReconnecting,
    void Function()? onReconnected,
    void Function()? onDisconnected,
  });

  /// Non-null when a camera track is published (for in-app preview).
  Object? get previewVideoTrack;
}

class FakeLiveKitRoomPort implements LiveKitRoomPort {
  FakeLiveKitRoomPort({this.onConnect, this.connectError});

  int connectCalls = 0;
  bool cameraEnabled = false;
  bool microphoneEnabled = false;
  bool disconnected = false;
  final List<List<int>> publishedData = [];
  final void Function(String url, String token)? onConnect;
  final Object? connectError;
  Object? previewTrack;
  void Function(List<int> payload)? dataHandler;
  void Function()? onReconnecting;
  void Function()? onReconnected;
  void Function()? onDisconnected;

  @override
  Future<void> connect({required String url, required String token}) async {
    connectCalls += 1;
    onConnect?.call(url, token);
    if (connectError != null) throw connectError!;
    if (cameraEnabled) previewTrack = Object();
  }

  @override
  Future<void> setCameraEnabled(bool enabled) async {
    cameraEnabled = enabled;
    previewTrack = enabled ? (previewTrack ?? Object()) : null;
  }

  @override
  Future<void> setMicrophoneEnabled(bool enabled) async {
    microphoneEnabled = enabled;
  }

  @override
  Future<void> publishData(List<int> payload, {bool reliable = true}) async {
    publishedData.add(List<int>.from(payload));
  }

  @override
  Future<void> disconnect() async {
    disconnected = true;
    cameraEnabled = false;
    microphoneEnabled = false;
    previewTrack = null;
    dataHandler = null;
  }

  @override
  void setDataHandler(void Function(List<int> payload)? handler) {
    dataHandler = handler;
  }

  @override
  void setConnectionHandlers({
    void Function()? onReconnecting,
    void Function()? onReconnected,
    void Function()? onDisconnected,
  }) {
    this.onReconnecting = onReconnecting;
    this.onReconnected = onReconnected;
    this.onDisconnected = onDisconnected;
  }

  void simulateReconnecting() => onReconnecting?.call();

  void simulateReconnected() => onReconnected?.call();

  void simulateDisconnected() => onDisconnected?.call();

  /// Test-only injection of inbound operator data.
  void simulateInboundData(List<int> payload) {
    dataHandler?.call(List<int>.from(payload));
  }

  @override
  Object? get previewVideoTrack => previewTrack;
}
