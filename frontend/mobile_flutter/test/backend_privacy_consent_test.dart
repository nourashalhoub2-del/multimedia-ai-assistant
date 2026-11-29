import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/session/owner_session.dart';

void main() {
  test('local original processing is explicit, defaults off, survives storage toggles', () {
    const stable = SessionConsent(camera: true, microphone: false, liveStream: true);
    expect(stable.localOriginalProcessing, isFalse);
    expect(stable.toJson()['policy_version'], kSessionConsentPolicyVersion);
    const informed = SessionConsent(camera: true, microphone: true, liveStream: true,
      localOriginalProcessing: true);
    expect(informed.toJson()['policy_version'], 'backend-live-anonymization-v1');
    expect(informed.copyWith(imageStorage: true).toJson()['policy_version'], 'backend-live-anonymization-v1');
    expect(const SessionConsent.none().localOriginalProcessing, isFalse);
    expect(informed.toJson()['media_persistence'], isFalse);
  });
}
