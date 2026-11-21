// ignore: unused_import
import 'package:intl/intl.dart' as intl;

import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for English (`en`).
class AppLocalizationsEn extends AppLocalizations {
  AppLocalizationsEn([String locale = 'en']) : super(locale);

  @override
  String get appName => 'ViewSense';

  @override
  String get appSubtitle => 'Visual voice assistant';

  @override
  String get appHeaderSemantics => 'ViewSense. Visual voice assistant.';

  @override
  String get navHome => 'Home';

  @override
  String get navAssist => 'Assist';

  @override
  String get navCamera => 'Camera';

  @override
  String get navHistory => 'History';

  @override
  String get navSettings => 'Settings';

  @override
  String get placeholderBadge => 'NOT AVAILABLE YET';

  @override
  String get homeIntro =>
      'This is the Flutter development preview of ViewSense. The screens are in place while assistant features are being migrated.';

  @override
  String get homeAssistantTitle => 'Assistant not connected yet';

  @override
  String get homeAssistantBody =>
      'Asking questions about your surroundings is not available in this build. No camera, microphone, speech, or network features are active.';

  @override
  String get homeExploreTitle => 'Explore the app';

  @override
  String get homeOpenCamera => 'Open Camera';

  @override
  String get homeOpenCameraHint => 'Shows the Camera screen';

  @override
  String get homeOpenHistory => 'Open History';

  @override
  String get homeOpenHistoryHint => 'Shows the History screen';

  @override
  String get homeOpenSettings => 'Open Settings';

  @override
  String get homeOpenSettingsHint =>
      'Shows the Settings screen, including language';

  @override
  String get cameraTitle => 'Assist';

  @override
  String get assistPermissions => 'Session permissions';

  @override
  String get assistCameraPermission => 'Camera';

  @override
  String get assistMicrophonePermission => 'Microphone';

  @override
  String get assistLiveStreamPermission => 'Live stream';

  @override
  String get assistStart => 'Start';

  @override
  String get cameraStartAgain => 'Start again';

  @override
  String get assistStop => 'Stop';

  @override
  String get cameraReadText => 'Read text';

  @override
  String get assistMoreOptions => 'More options';

  @override
  String get cameraDescription =>
      'Local preview only. Camera media stays on this device.';

  @override
  String get cameraConsentTitle => 'Before using the camera';

  @override
  String get cameraConsentBody =>
      'Choose each permission separately. Starting creates a protected backend session, but camera media remains on this device.';

  @override
  String get cameraConsentPolicyDraft =>
      'Development consent text — policy version 2026-11-draft.';

  @override
  String get cameraConsentCamera => 'Allow the local camera preview.';

  @override
  String get cameraConsentMicrophone => 'Allow microphone use in this session.';

  @override
  String get cameraConsentMicrophoneUnavailable =>
      'Your choice is recorded, but this build never opens or records the microphone.';

  @override
  String get cameraConsentStreaming => 'Allow live streaming in this session.';

  @override
  String get cameraConsentStreamingUnavailable =>
      'Your choice is recorded, but streaming is disabled and no media is transmitted.';

  @override
  String get cameraNoCapture => 'No photos or videos are captured or saved.';

  @override
  String get cameraNoTransfer =>
      'Nothing is uploaded, streamed, or sent to the backend.';

  @override
  String get cameraNoAudio => 'The microphone is not used.';

  @override
  String get cameraConsentAcknowledge =>
      'I understand and want to use the local camera preview.';

  @override
  String get cameraAgreeAndStart => 'Agree and start local preview';

  @override
  String get cameraStartingPreview => 'Starting local preview…';

  @override
  String get cameraStopPreview => 'Stop preview and withdraw consent';

  @override
  String get cameraStopLiveStream => 'Stop live stream and withdraw consent';

  @override
  String get cameraPreviewSemantics =>
      'Live local camera preview. Not recorded, saved, or transmitted.';

  @override
  String get cameraPreviewActiveTitle => 'Local preview active';

  @override
  String get cameraPreviewActiveBody =>
      'The camera stays on this device. It stops when you press Stop or leave the app.';

  @override
  String get cameraLiveStreamActive => 'Live';

  @override
  String get cameraLiveStreamActiveTitle => 'Live stream active';

  @override
  String get cameraLiveStreamActiveBody =>
      'Video is published to the protected session room until you press Stop, leave the app, or the session ends.';

  @override
  String get cameraCouldNotStart => 'Camera could not start';

  @override
  String get cameraPermissionDenied =>
      'Camera access was denied. You can review the consent and try again.';

  @override
  String get cameraPermissionRestricted =>
      'Camera access is restricted on this device.';

  @override
  String get cameraUnavailable =>
      'No available camera was found on this device.';

  @override
  String get cameraStartError =>
      'The camera could not be opened. Stop and try again.';

  @override
  String get sessionNotConfigured =>
      'The backend address is not configured. Start this development build with VIEWSENSE_API_BASE_URL.';

  @override
  String get sessionExpired =>
      'This session is no longer authorized. Review consent and start a new session.';

  @override
  String get sessionForbidden =>
      'This credential cannot perform this action. Review consent and start again.';

  @override
  String get sessionRateLimited =>
      'Too many session attempts. Wait before trying again.';

  @override
  String sessionRateLimitedSeconds(int seconds) {
    return 'Too many session attempts. Try again in about $seconds seconds.';
  }

  @override
  String get sessionCapacityReached =>
      'The service is busy and cannot start another session. Try again later.';

  @override
  String get sessionUnavailable =>
      'The protected session service is unavailable. Check the connection and try again.';

  @override
  String get sessionInvalidResponse =>
      'The session service returned an unexpected response. Do not start the camera.';

  @override
  String get historyTitle => 'History';

  @override
  String get historyPlaceholderTitle => 'History not connected yet';

  @override
  String get historyPlaceholderBody =>
      'No sessions, questions, or answers are available on this screen.';

  @override
  String get historyNoActiveSessionBody =>
      'Start a session in Assist to see recent activity.';

  @override
  String historyActiveSessionLabel(String sessionId) {
    return 'Active session $sessionId';
  }

  @override
  String get historyRefresh => 'Refresh from backend';

  @override
  String get historyAskTitle => 'Ask a text question';

  @override
  String get historyAskFieldLabel => 'Question';

  @override
  String get historyAskSubmit => 'Send question';

  @override
  String get historyLatestAnswer => 'Latest answer';

  @override
  String historyUncertaintyLabel(String level) {
    return 'Uncertainty: $level';
  }

  @override
  String historyFramesSection(int count) {
    return 'Frame evidence ($count)';
  }

  @override
  String get historyFramesEmpty => 'No frame metadata yet.';

  @override
  String get historyObjectsNone => 'No objects listed';

  @override
  String get historyTextNone => 'No text listed';

  @override
  String historyAnswersSection(int count) {
    return 'Past answers ($count)';
  }

  @override
  String get historyAnswersEmpty => 'No questions have been answered yet.';

  @override
  String get historyErrorUnauthorized =>
      'The session credential was rejected. Stop the camera session and start again.';

  @override
  String get historyErrorForbidden =>
      'This credential cannot access that session data.';

  @override
  String get historyErrorMismatch =>
      'The backend returned data for a different session.';

  @override
  String get historyErrorNotFound => 'That session or resource was not found.';

  @override
  String get historyErrorValidation =>
      'The question or request was rejected. Check the text and language.';

  @override
  String get voiceAskTitle => 'Ask with your voice';

  @override
  String get voicePlaybackConsent =>
      'Play spoken answer audio when returned by the backend';

  @override
  String get voiceRecordStart => 'Hold to ask — start recording';

  @override
  String get voiceRecordStop => 'Stop and send';

  @override
  String get voiceRecordCancel => 'Cancel recording';

  @override
  String get voiceStatusIdle =>
      'Ready to record when microphone consent is active.';

  @override
  String get voiceStatusRecording => 'Listening…';

  @override
  String get voiceStatusUploading => 'Thinking…';

  @override
  String get voiceStatusSuccess => 'Voice question completed.';

  @override
  String get voiceStatusConsentRequired =>
      'Enable microphone consent on the Camera tab before recording.';

  @override
  String get voiceStatusPermissionDenied =>
      'Microphone permission was denied on this device.';

  @override
  String get voiceStatusUnavailable =>
      'Voice questions are unavailable. Check backend configuration and network.';

  @override
  String voiceStatusError(String detail) {
    return 'Voice question failed ($detail).';
  }

  @override
  String get voiceTranscriptLabel => 'You asked:';

  @override
  String get voiceSpeechRecognitionNotConfigured =>
      'Speech recognition is not configured on the backend.';

  @override
  String voiceSpeechRecognitionUnavailable(String reason) {
    return 'Speech recognition unavailable: $reason.';
  }

  @override
  String get voiceHoldToAsk => 'Hold to ask';

  @override
  String get voiceHoldToAskHint =>
      'Hold while speaking, then release to send. Double tap to start or stop with TalkBack.';

  @override
  String get voiceAnswerModelNotConfigured =>
      'The answer model is not configured. Select local_smol for this test.';

  @override
  String get voiceQuestionsNotEnabled =>
      'Voice questions are not enabled on the backend.';

  @override
  String voiceSpeechUnavailable(String reason) {
    return 'Spoken answer audio unavailable ($reason). Text answer is still shown.';
  }

  @override
  String get voiceDeviceTtsUnavailable =>
      'Phone speech is unavailable. Text answer is still shown.';

  @override
  String get settingsTitle => 'Settings';

  @override
  String get settingsLanguageTitle => 'Language';

  @override
  String get settingsLanguageDescription =>
      'Choose the ViewSense interface language.';

  @override
  String get settingsLanguageEnglish => 'English';

  @override
  String get settingsLanguageArabic => 'العربية';

  @override
  String get settingsLanguageEnglishSemantics => 'English language';

  @override
  String get settingsLanguageArabicSemantics => 'Arabic language';

  @override
  String get settingsSpeakAnswers => 'Speak answers';

  @override
  String get settingsAutomaticWarnings => 'Automatic warnings';

  @override
  String get settingsVibrateWarnings => 'Vibrate on warnings';

  @override
  String get settingsWarningSounds => 'Warning sounds';

  @override
  String get automaticWarningTitle => 'Warning';

  @override
  String get settingsAdvancedTitle => 'Advanced / backend status';

  @override
  String get settingsPrivacyTitle => 'Privacy and consent';

  @override
  String get settingsConnectionTitle => 'Backend features';

  @override
  String get settingsConnectionBody =>
      'Check which assistant features the backend can provide right now.';

  @override
  String get settingsConnectionCheck => 'Check connection';

  @override
  String get settingsConnectionChecking => 'Checking the backend…';

  @override
  String get settingsConnectionReachable => 'Backend reachable.';

  @override
  String get settingsConnectionNotConfigured =>
      'No backend address is configured in this build.';

  @override
  String get settingsConnectionUnavailable =>
      'The backend could not be reached. Check that the phone and the computer are on the same network.';

  @override
  String get settingsConnectionInvalid =>
      'The backend sent an unexpected response.';

  @override
  String get capabilityObjectDetection => 'Object detection';

  @override
  String get capabilityTextReading => 'Text reading';

  @override
  String get capabilityVoice => 'Voice questions';

  @override
  String get capabilityLiveStream => 'Live streaming';

  @override
  String get capabilityReady => 'Ready';

  @override
  String get capabilityNotLoaded => 'Set up, not loaded yet';

  @override
  String get capabilityNotConfigured => 'Not set up';

  @override
  String get capabilityUnavailable => 'Unavailable';

  @override
  String get capabilityOn => 'On';

  @override
  String get capabilityOff => 'Off';

  @override
  String get capabilityNote =>
      '“Ready” means the feature is installed. It does not mean its accuracy has been checked.';

  @override
  String get capabilityAnswerLanguagesTitle => 'Answer languages';

  @override
  String get capabilityAnswerLanguagesBody =>
      'Which languages the backend can generate answers in, and whether each path is certified.';

  @override
  String capabilityAnswerLanguageRow(String language, String status) {
    return '$language: $status';
  }

  @override
  String get capabilityAnswerCertified => 'Certified for grounded answers';

  @override
  String get capabilityAnswerNotCertified => 'Not certified for answers';

  @override
  String get capabilityAnswerDraftNotBenchmarked =>
      'Draft path only — not benchmarked';

  @override
  String get capabilityAnswerCertificationUnknown => 'Certification unknown';

  @override
  String get capabilityUiLanguageNote =>
      'App interface language is separate from answer-language certification.';

  @override
  String get capabilityPiperArabicTitle => 'Arabic speech output (Piper)';

  @override
  String get capabilityPiperArabicBody =>
      'Separate from whether Arabic answers are certified.';

  @override
  String get historyAnswerLanguageNotCertified =>
      'Arabic answers are not certified on this backend. Switch the app to English for questions, or check backend features in Settings.';

  @override
  String get historyErrorUnsupportedLanguage =>
      'This answer language is not certified or supported by the backend.';

  @override
  String get settingsAboutTitle => 'About this build';

  @override
  String get settingsBuildLabel => 'Build';

  @override
  String get settingsBuildValue => 'Flutter development preview';

  @override
  String get settingsAppIdLabel => 'Application ID';

  @override
  String get connectionLiveStreamActive =>
      'Live stream connected. Video is sent until you press Stop or leave the app.';

  @override
  String get connectionLiveStreamReconnecting => 'Reconnecting live stream…';

  @override
  String get connectionLiveStreamError =>
      'Live stream is not connected. No media is being sent.';

  @override
  String connectionApiDegraded(int count) {
    return 'Network issue. $count question(s) waiting to send.';
  }

  @override
  String get historyQuestionQueued =>
      'Question saved. It will send when the connection recovers (not delivered yet).';

  @override
  String get shareDashboardButton => 'Share with dashboard';

  @override
  String get shareDashboardButtonHint =>
      'Creates a view-only credential so a helper can watch this session on the dashboard.';

  @override
  String get shareDashboardCreating => 'Creating viewer access…';

  @override
  String get shareDialogTitle => 'Dashboard viewer access';

  @override
  String get shareDialogWarning =>
      'Anyone with this credential can view the live session until it expires. Share it only with someone you trust.';

  @override
  String get shareScanQr =>
      'Scan this QR code on the dashboard to fill both fields.';

  @override
  String get shareSessionIdLabel => 'Session ID';

  @override
  String get shareCredentialLabel => 'Viewer credential';

  @override
  String shareExpiresAt(String dateTime) {
    return 'Expires $dateTime';
  }

  @override
  String get shareCopy => 'Copy';

  @override
  String get shareCopied => 'Copied';

  @override
  String get shareCopySessionId => 'Copy session ID';

  @override
  String get shareCopyCredential => 'Copy viewer credential';

  @override
  String get shareClose => 'Close';

  @override
  String get shareErrorTitle => 'Could not share with dashboard';

  @override
  String get shareErrorLimit =>
      'This session already has the maximum number of dashboard viewers.';

  @override
  String get shareErrorExpired =>
      'This session has expired. Stop the camera and start again.';

  @override
  String get shareErrorForbidden =>
      'This session does not allow creating dashboard viewers.';

  @override
  String get shareErrorRateLimited =>
      'Too many requests. Try again in a moment.';

  @override
  String get shareErrorUnavailable =>
      'The server could not be reached. Check the connection and try again.';

  @override
  String get cameraDescriptionStreaming =>
      'Local preview, or a live stream to someone you share it with when you allow it.';

  @override
  String get cameraConsentBodyStreaming =>
      'Choose each permission separately. Starting creates a protected backend session. With live stream on, camera video is sent to that session\'s private room.';

  @override
  String get cameraConsentStreamingAvailable =>
      'Video is sent live to this session\'s private room until you press Stop or leave the app.';

  @override
  String get cameraConsentMicrophoneStreaming =>
      'Used only with live stream on: microphone audio is then sent to the session room.';

  @override
  String get cameraStreamingTransfer =>
      'Live video is sent to the protected session room. ViewSense does not record or save it.';

  @override
  String get cameraStreamingAudio =>
      'Microphone audio is included in the live stream.';

  @override
  String get cameraAgreeAndStartStream => 'Agree and start live stream';

  @override
  String get cameraStreamConnectErrorTitle => 'Live stream could not start';

  @override
  String get cameraStreamConnectError =>
      'Could not connect to the live stream server. Check that the phone and the server are on the same Wi-Fi, then try again.';

  @override
  String get cameraOperatorMessageTitle => 'Message from your helper';

  @override
  String cameraDetectedObjects(String objects) {
    return 'Detected: $objects';
  }

  @override
  String get cameraAnnounceObjects => 'Announce objects';

  @override
  String get cameraAnnounceObjectsHint => 'Speak newly detected object names.';

  @override
  String cameraAnnounceObjectsMessage(String objects) {
    return 'I can see: $objects';
  }

  @override
  String cameraAnnounceTextMessage(String text) {
    return 'Text: $text';
  }
}
