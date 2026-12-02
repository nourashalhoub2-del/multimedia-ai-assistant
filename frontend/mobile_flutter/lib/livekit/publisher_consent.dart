import '../session/owner_session.dart';

/// Server-aligned publish plan for Task 29 (camera/live_stream required for tokens).
class LiveKitPublishPlan {
  const LiveKitPublishPlan._();

  /// LiveKit is only started when the user opted into live stream and camera.
  static bool shouldStream(SessionConsent consent) =>
      consent.liveStream && consent.camera;

  static bool publishVideo(SessionConsent consent) =>
      consent.camera && consent.liveStream;

  static bool publishAudio(SessionConsent consent) =>
      consent.microphone && consent.liveStream;
}
