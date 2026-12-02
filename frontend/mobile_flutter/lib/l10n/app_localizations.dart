import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/intl.dart' as intl;

import 'app_localizations_ar.dart';
import 'app_localizations_en.dart';

// ignore_for_file: type=lint

/// Callers can lookup localized strings with an instance of AppLocalizations
/// returned by `AppLocalizations.of(context)`.
///
/// Applications need to include `AppLocalizations.delegate()` in their app's
/// `localizationDelegates` list, and the locales they support in the app's
/// `supportedLocales` list. For example:
///
/// ```dart
/// import 'l10n/app_localizations.dart';
///
/// return MaterialApp(
///   localizationsDelegates: AppLocalizations.localizationsDelegates,
///   supportedLocales: AppLocalizations.supportedLocales,
///   home: MyApplicationHome(),
/// );
/// ```
///
/// ## Update pubspec.yaml
///
/// Please make sure to update your pubspec.yaml to include the following
/// packages:
///
/// ```yaml
/// dependencies:
///   # Internationalization support.
///   flutter_localizations:
///     sdk: flutter
///   intl: any # Use the pinned version from flutter_localizations
///
///   # Rest of dependencies
/// ```
///
/// ## iOS Applications
///
/// iOS applications define key application metadata, including supported
/// locales, in an Info.plist file that is built into the application bundle.
/// To configure the locales supported by your app, you’ll need to edit this
/// file.
///
/// First, open your project’s ios/Runner.xcworkspace Xcode workspace file.
/// Then, in the Project Navigator, open the Info.plist file under the Runner
/// project’s Runner folder.
///
/// Next, select the Information Property List item, select Add Item from the
/// Editor menu, then select Localizations from the pop-up menu.
///
/// Select and expand the newly-created Localizations item then, for each
/// locale your application supports, add a new item and select the locale
/// you wish to add from the pop-up menu in the Value field. This list should
/// be consistent with the languages listed in the AppLocalizations.supportedLocales
/// property.
abstract class AppLocalizations {
  AppLocalizations(String locale)
    : localeName = intl.Intl.canonicalizedLocale(locale.toString());

  final String localeName;

  static AppLocalizations of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations)!;
  }

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  /// A list of this localizations delegate along with the default localizations
  /// delegates.
  ///
  /// Returns a list of localizations delegates containing this delegate along with
  /// GlobalMaterialLocalizations.delegate, GlobalCupertinoLocalizations.delegate,
  /// and GlobalWidgetsLocalizations.delegate.
  ///
  /// Additional delegates can be added by appending to this list in
  /// MaterialApp. This list does not have to be used at all if a custom list
  /// of delegates is preferred or required.
  static const List<LocalizationsDelegate<dynamic>> localizationsDelegates =
      <LocalizationsDelegate<dynamic>>[
        delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ];

  /// A list of this localizations delegate's supported locales.
  static const List<Locale> supportedLocales = <Locale>[
    Locale('ar'),
    Locale('en'),
  ];

  /// Product name. Not translated.
  ///
  /// In en, this message translates to:
  /// **'ViewSense'**
  String get appName;

  /// No description provided for @appSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Visual voice assistant'**
  String get appSubtitle;

  /// Screen reader label for the Home header (name plus subtitle).
  ///
  /// In en, this message translates to:
  /// **'ViewSense. Visual voice assistant.'**
  String get appHeaderSemantics;

  /// Screen reader label for the ViewSense logo image.
  ///
  /// In en, this message translates to:
  /// **'ViewSense logo'**
  String get appLogoSemantics;

  /// No description provided for @navHome.
  ///
  /// In en, this message translates to:
  /// **'Home'**
  String get navHome;

  /// No description provided for @navAssist.
  ///
  /// In en, this message translates to:
  /// **'Assist'**
  String get navAssist;

  /// No description provided for @navCamera.
  ///
  /// In en, this message translates to:
  /// **'Camera'**
  String get navCamera;

  /// No description provided for @navHistory.
  ///
  /// In en, this message translates to:
  /// **'History'**
  String get navHistory;

  /// No description provided for @navSettings.
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get navSettings;

  /// Badge shown on features that are not implemented in the Flutter build.
  ///
  /// In en, this message translates to:
  /// **'NOT AVAILABLE YET'**
  String get placeholderBadge;

  /// No description provided for @homeIntro.
  ///
  /// In en, this message translates to:
  /// **'This is the Flutter development preview of ViewSense. The screens are in place while assistant features are being migrated.'**
  String get homeIntro;

  /// No description provided for @homeAssistantTitle.
  ///
  /// In en, this message translates to:
  /// **'Assistant not connected yet'**
  String get homeAssistantTitle;

  /// No description provided for @homeAssistantBody.
  ///
  /// In en, this message translates to:
  /// **'Asking questions about your surroundings is not available in this build. No camera, microphone, speech, or network features are active.'**
  String get homeAssistantBody;

  /// No description provided for @homeExploreTitle.
  ///
  /// In en, this message translates to:
  /// **'Explore the app'**
  String get homeExploreTitle;

  /// No description provided for @homeOpenCamera.
  ///
  /// In en, this message translates to:
  /// **'Open Camera'**
  String get homeOpenCamera;

  /// No description provided for @homeOpenCameraHint.
  ///
  /// In en, this message translates to:
  /// **'Shows the Camera screen'**
  String get homeOpenCameraHint;

  /// No description provided for @homeOpenHistory.
  ///
  /// In en, this message translates to:
  /// **'Open History'**
  String get homeOpenHistory;

  /// No description provided for @homeOpenHistoryHint.
  ///
  /// In en, this message translates to:
  /// **'Shows the History screen'**
  String get homeOpenHistoryHint;

  /// No description provided for @homeOpenSettings.
  ///
  /// In en, this message translates to:
  /// **'Open Settings'**
  String get homeOpenSettings;

  /// No description provided for @homeOpenSettingsHint.
  ///
  /// In en, this message translates to:
  /// **'Shows the Settings screen, including language'**
  String get homeOpenSettingsHint;

  /// No description provided for @assistPermissions.
  ///
  /// In en, this message translates to:
  /// **'Session permissions'**
  String get assistPermissions;

  /// No description provided for @assistCameraPermission.
  ///
  /// In en, this message translates to:
  /// **'Camera'**
  String get assistCameraPermission;

  /// No description provided for @assistMicrophonePermission.
  ///
  /// In en, this message translates to:
  /// **'Microphone'**
  String get assistMicrophonePermission;

  /// No description provided for @assistLiveStreamPermission.
  ///
  /// In en, this message translates to:
  /// **'Live stream'**
  String get assistLiveStreamPermission;

  /// No description provided for @assistStart.
  ///
  /// In en, this message translates to:
  /// **'Start'**
  String get assistStart;

  /// No description provided for @cameraStartAgain.
  ///
  /// In en, this message translates to:
  /// **'Start again'**
  String get cameraStartAgain;

  /// No description provided for @assistStop.
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get assistStop;

  /// No description provided for @cameraReadText.
  ///
  /// In en, this message translates to:
  /// **'Read text'**
  String get cameraReadText;

  /// No description provided for @assistMoreOptions.
  ///
  /// In en, this message translates to:
  /// **'More options'**
  String get assistMoreOptions;

  /// No description provided for @cameraDescription.
  ///
  /// In en, this message translates to:
  /// **'Local preview only. Camera media stays on this device.'**
  String get cameraDescription;

  /// No description provided for @cameraConsentTitle.
  ///
  /// In en, this message translates to:
  /// **'Before using the camera'**
  String get cameraConsentTitle;

  /// No description provided for @cameraConsentBody.
  ///
  /// In en, this message translates to:
  /// **'Choose each permission separately. Starting creates a protected backend session, but camera media remains on this device.'**
  String get cameraConsentBody;

  /// No description provided for @cameraConsentPolicyDraft.
  ///
  /// In en, this message translates to:
  /// **'Development consent text — policy version 2026-11-draft.'**
  String get cameraConsentPolicyDraft;

  /// No description provided for @cameraConsentCamera.
  ///
  /// In en, this message translates to:
  /// **'Allow the local camera preview.'**
  String get cameraConsentCamera;

  /// No description provided for @cameraConsentMicrophone.
  ///
  /// In en, this message translates to:
  /// **'Allow microphone use in this session.'**
  String get cameraConsentMicrophone;

  /// No description provided for @cameraConsentMicrophoneUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Your choice is recorded, but this build never opens or records the microphone.'**
  String get cameraConsentMicrophoneUnavailable;

  /// No description provided for @cameraConsentStreaming.
  ///
  /// In en, this message translates to:
  /// **'Allow live streaming in this session.'**
  String get cameraConsentStreaming;

  /// No description provided for @cameraConsentStreamingUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Your choice is recorded, but streaming is disabled and no media is transmitted.'**
  String get cameraConsentStreamingUnavailable;

  /// No description provided for @cameraNoCapture.
  ///
  /// In en, this message translates to:
  /// **'Image storage is optional and off by default. With your consent, selected face-blurred images may be stored locally on the backend computer for up to 180 seconds. Automatic blurring may miss faces; face recognition is not performed.'**
  String get cameraNoCapture;

  /// No description provided for @cameraNoTransfer.
  ///
  /// In en, this message translates to:
  /// **'Camera video is sent to the private session room only with live-stream consent.'**
  String get cameraNoTransfer;

  /// No description provided for @cameraNoAudio.
  ///
  /// In en, this message translates to:
  /// **'The microphone is not used.'**
  String get cameraNoAudio;

  /// No description provided for @cameraConsentAcknowledge.
  ///
  /// In en, this message translates to:
  /// **'I understand and want to use the local camera preview.'**
  String get cameraConsentAcknowledge;

  /// No description provided for @cameraAgreeAndStart.
  ///
  /// In en, this message translates to:
  /// **'Agree and start local preview'**
  String get cameraAgreeAndStart;

  /// No description provided for @cameraStartingPreview.
  ///
  /// In en, this message translates to:
  /// **'Starting local preview…'**
  String get cameraStartingPreview;

  /// No description provided for @cameraStopPreview.
  ///
  /// In en, this message translates to:
  /// **'Stop preview and withdraw consent'**
  String get cameraStopPreview;

  /// Stop button label while the camera is live streaming
  ///
  /// In en, this message translates to:
  /// **'Stop live stream and withdraw consent'**
  String get cameraStopLiveStream;

  /// No description provided for @cameraPreviewSemantics.
  ///
  /// In en, this message translates to:
  /// **'Live local camera preview. Not recorded, saved, or transmitted.'**
  String get cameraPreviewSemantics;

  /// No description provided for @cameraPreviewActiveTitle.
  ///
  /// In en, this message translates to:
  /// **'Local preview active'**
  String get cameraPreviewActiveTitle;

  /// No description provided for @cameraPreviewActiveBody.
  ///
  /// In en, this message translates to:
  /// **'The camera stays on this device. It stops when you press Stop or leave the app.'**
  String get cameraPreviewActiveBody;

  /// No description provided for @cameraLiveStreamActive.
  ///
  /// In en, this message translates to:
  /// **'Live'**
  String get cameraLiveStreamActive;

  /// No description provided for @cameraLiveStreamActiveTitle.
  ///
  /// In en, this message translates to:
  /// **'Live stream active'**
  String get cameraLiveStreamActiveTitle;

  /// No description provided for @cameraLiveStreamActiveBody.
  ///
  /// In en, this message translates to:
  /// **'Video is published to the protected session room until you press Stop, leave the app, or the session ends.'**
  String get cameraLiveStreamActiveBody;

  /// No description provided for @cameraCouldNotStart.
  ///
  /// In en, this message translates to:
  /// **'Camera could not start'**
  String get cameraCouldNotStart;

  /// No description provided for @cameraPermissionDenied.
  ///
  /// In en, this message translates to:
  /// **'Camera access was denied. You can review the consent and try again.'**
  String get cameraPermissionDenied;

  /// No description provided for @cameraPermissionRestricted.
  ///
  /// In en, this message translates to:
  /// **'Camera access is restricted on this device.'**
  String get cameraPermissionRestricted;

  /// No description provided for @cameraUnavailable.
  ///
  /// In en, this message translates to:
  /// **'No available camera was found on this device.'**
  String get cameraUnavailable;

  /// No description provided for @cameraStartError.
  ///
  /// In en, this message translates to:
  /// **'The camera could not be opened. Stop and try again.'**
  String get cameraStartError;

  /// No description provided for @sessionNotConfigured.
  ///
  /// In en, this message translates to:
  /// **'The backend address is not configured. Start this development build with VIEWSENSE_API_BASE_URL.'**
  String get sessionNotConfigured;

  /// No description provided for @sessionExpired.
  ///
  /// In en, this message translates to:
  /// **'This session is no longer authorized. Review consent and start a new session.'**
  String get sessionExpired;

  /// No description provided for @sessionForbidden.
  ///
  /// In en, this message translates to:
  /// **'This credential cannot perform this action. Review consent and start again.'**
  String get sessionForbidden;

  /// No description provided for @sessionRateLimited.
  ///
  /// In en, this message translates to:
  /// **'Too many session attempts. Wait before trying again.'**
  String get sessionRateLimited;

  /// No description provided for @sessionRateLimitedSeconds.
  ///
  /// In en, this message translates to:
  /// **'Too many session attempts. Try again in about {seconds} seconds.'**
  String sessionRateLimitedSeconds(int seconds);

  /// No description provided for @sessionCapacityReached.
  ///
  /// In en, this message translates to:
  /// **'The service is busy and cannot start another session. Try again later.'**
  String get sessionCapacityReached;

  /// No description provided for @sessionUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The protected session service is unavailable. Check the connection and try again.'**
  String get sessionUnavailable;

  /// No description provided for @sessionInvalidResponse.
  ///
  /// In en, this message translates to:
  /// **'The session service returned an unexpected response. Do not start the camera.'**
  String get sessionInvalidResponse;

  /// No description provided for @historyTitle.
  ///
  /// In en, this message translates to:
  /// **'History'**
  String get historyTitle;

  /// No description provided for @historyPlaceholderTitle.
  ///
  /// In en, this message translates to:
  /// **'History not connected yet'**
  String get historyPlaceholderTitle;

  /// No description provided for @historyPlaceholderBody.
  ///
  /// In en, this message translates to:
  /// **'No sessions, questions, or answers are available on this screen.'**
  String get historyPlaceholderBody;

  /// No description provided for @historyNoActiveSessionBody.
  ///
  /// In en, this message translates to:
  /// **'Start a session in Assist to see recent activity.'**
  String get historyNoActiveSessionBody;

  /// No description provided for @historyActiveSessionLabel.
  ///
  /// In en, this message translates to:
  /// **'Active session {sessionId}'**
  String historyActiveSessionLabel(String sessionId);

  /// No description provided for @historyRefresh.
  ///
  /// In en, this message translates to:
  /// **'Refresh from backend'**
  String get historyRefresh;

  /// No description provided for @historyAskTitle.
  ///
  /// In en, this message translates to:
  /// **'Ask a text question'**
  String get historyAskTitle;

  /// No description provided for @historyAskFieldLabel.
  ///
  /// In en, this message translates to:
  /// **'Question'**
  String get historyAskFieldLabel;

  /// No description provided for @historyAskSubmit.
  ///
  /// In en, this message translates to:
  /// **'Send question'**
  String get historyAskSubmit;

  /// No description provided for @historyLatestAnswer.
  ///
  /// In en, this message translates to:
  /// **'Latest answer'**
  String get historyLatestAnswer;

  /// No description provided for @historyUncertaintyLabel.
  ///
  /// In en, this message translates to:
  /// **'Uncertainty: {level}'**
  String historyUncertaintyLabel(String level);

  /// No description provided for @historyFramesSection.
  ///
  /// In en, this message translates to:
  /// **'Frame evidence ({count})'**
  String historyFramesSection(int count);

  /// No description provided for @historyFramesEmpty.
  ///
  /// In en, this message translates to:
  /// **'No frame metadata yet.'**
  String get historyFramesEmpty;

  /// No description provided for @historyObjectsNone.
  ///
  /// In en, this message translates to:
  /// **'No objects listed'**
  String get historyObjectsNone;

  /// No description provided for @historyTextNone.
  ///
  /// In en, this message translates to:
  /// **'No text listed'**
  String get historyTextNone;

  /// No description provided for @historyAnswersSection.
  ///
  /// In en, this message translates to:
  /// **'Past answers ({count})'**
  String historyAnswersSection(int count);

  /// No description provided for @historyAnswersEmpty.
  ///
  /// In en, this message translates to:
  /// **'No questions have been answered yet.'**
  String get historyAnswersEmpty;

  /// No description provided for @historyErrorUnauthorized.
  ///
  /// In en, this message translates to:
  /// **'The session credential was rejected. Stop the camera session and start again.'**
  String get historyErrorUnauthorized;

  /// No description provided for @historyErrorForbidden.
  ///
  /// In en, this message translates to:
  /// **'This credential cannot access that session data.'**
  String get historyErrorForbidden;

  /// No description provided for @historyErrorMismatch.
  ///
  /// In en, this message translates to:
  /// **'The backend returned data for a different session.'**
  String get historyErrorMismatch;

  /// No description provided for @historyErrorNotFound.
  ///
  /// In en, this message translates to:
  /// **'That session or resource was not found.'**
  String get historyErrorNotFound;

  /// No description provided for @historyErrorValidation.
  ///
  /// In en, this message translates to:
  /// **'The question or request was rejected. Check the text and language.'**
  String get historyErrorValidation;

  /// No description provided for @voiceAskTitle.
  ///
  /// In en, this message translates to:
  /// **'Ask with your voice'**
  String get voiceAskTitle;

  /// No description provided for @voicePlaybackConsent.
  ///
  /// In en, this message translates to:
  /// **'Play spoken answer audio when returned by the backend'**
  String get voicePlaybackConsent;

  /// No description provided for @voiceRecordStart.
  ///
  /// In en, this message translates to:
  /// **'Hold to ask — start recording'**
  String get voiceRecordStart;

  /// No description provided for @voiceRecordStop.
  ///
  /// In en, this message translates to:
  /// **'Stop and send'**
  String get voiceRecordStop;

  /// No description provided for @voiceRecordCancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel recording'**
  String get voiceRecordCancel;

  /// No description provided for @voiceStatusIdle.
  ///
  /// In en, this message translates to:
  /// **'Ready to record when microphone consent is active.'**
  String get voiceStatusIdle;

  /// No description provided for @voiceStatusRecording.
  ///
  /// In en, this message translates to:
  /// **'Listening…'**
  String get voiceStatusRecording;

  /// No description provided for @voiceStatusUploading.
  ///
  /// In en, this message translates to:
  /// **'Thinking…'**
  String get voiceStatusUploading;

  /// No description provided for @voiceStatusSuccess.
  ///
  /// In en, this message translates to:
  /// **'Voice question completed.'**
  String get voiceStatusSuccess;

  /// No description provided for @voiceStatusConsentRequired.
  ///
  /// In en, this message translates to:
  /// **'Enable microphone consent on the Camera tab before recording.'**
  String get voiceStatusConsentRequired;

  /// No description provided for @voiceStatusPermissionDenied.
  ///
  /// In en, this message translates to:
  /// **'Microphone permission was denied on this device.'**
  String get voiceStatusPermissionDenied;

  /// No description provided for @voiceStatusUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Voice questions are unavailable. Check backend configuration and network.'**
  String get voiceStatusUnavailable;

  /// No description provided for @voiceStatusError.
  ///
  /// In en, this message translates to:
  /// **'Voice question failed ({detail}).'**
  String voiceStatusError(String detail);

  /// No description provided for @voiceTranscriptLabel.
  ///
  /// In en, this message translates to:
  /// **'You asked:'**
  String get voiceTranscriptLabel;

  /// No description provided for @voiceSpeechRecognitionNotConfigured.
  ///
  /// In en, this message translates to:
  /// **'Speech recognition is not configured on the backend.'**
  String get voiceSpeechRecognitionNotConfigured;

  /// No description provided for @voiceSpeechRecognitionUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Speech recognition unavailable: {reason}.'**
  String voiceSpeechRecognitionUnavailable(String reason);

  /// No description provided for @voiceHoldToAsk.
  ///
  /// In en, this message translates to:
  /// **'Hold to ask'**
  String get voiceHoldToAsk;

  /// No description provided for @voiceHoldToAskHint.
  ///
  /// In en, this message translates to:
  /// **'Hold while speaking, then release to send. Double tap to start or stop with TalkBack.'**
  String get voiceHoldToAskHint;

  /// No description provided for @voiceAnswerModelNotConfigured.
  ///
  /// In en, this message translates to:
  /// **'The answer model is not configured. Select local_smol for this test.'**
  String get voiceAnswerModelNotConfigured;

  /// No description provided for @voiceQuestionsNotEnabled.
  ///
  /// In en, this message translates to:
  /// **'Voice questions are not enabled on the backend.'**
  String get voiceQuestionsNotEnabled;

  /// No description provided for @voiceSpeechUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Spoken answer audio unavailable ({reason}). Text answer is still shown.'**
  String voiceSpeechUnavailable(String reason);

  /// No description provided for @voiceDeviceTtsUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Phone speech is unavailable. Text answer is still shown.'**
  String get voiceDeviceTtsUnavailable;

  /// No description provided for @voiceArabicVoiceMissing.
  ///
  /// In en, this message translates to:
  /// **'No installed Arabic phone voice is available. Install an Arabic voice in Android text-to-speech settings. The text answer is still shown.'**
  String get voiceArabicVoiceMissing;

  /// No description provided for @settingsTitle.
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get settingsTitle;

  /// No description provided for @settingsLanguageTitle.
  ///
  /// In en, this message translates to:
  /// **'Language'**
  String get settingsLanguageTitle;

  /// No description provided for @settingsLanguageDescription.
  ///
  /// In en, this message translates to:
  /// **'Choose the ViewSense interface language.'**
  String get settingsLanguageDescription;

  /// Always shown in English so speakers can find it.
  ///
  /// In en, this message translates to:
  /// **'English'**
  String get settingsLanguageEnglish;

  /// Always shown in Arabic so speakers can find it.
  ///
  /// In en, this message translates to:
  /// **'العربية'**
  String get settingsLanguageArabic;

  /// No description provided for @settingsLanguageEnglishSemantics.
  ///
  /// In en, this message translates to:
  /// **'English language'**
  String get settingsLanguageEnglishSemantics;

  /// No description provided for @settingsLanguageArabicSemantics.
  ///
  /// In en, this message translates to:
  /// **'Arabic language'**
  String get settingsLanguageArabicSemantics;

  /// No description provided for @settingsSpeakAnswers.
  ///
  /// In en, this message translates to:
  /// **'Speak answers'**
  String get settingsSpeakAnswers;

  /// No description provided for @settingsAutomaticWarnings.
  ///
  /// In en, this message translates to:
  /// **'Automatic warnings'**
  String get settingsAutomaticWarnings;

  /// No description provided for @settingsVibrateWarnings.
  ///
  /// In en, this message translates to:
  /// **'Vibrate on warnings'**
  String get settingsVibrateWarnings;

  /// No description provided for @settingsWarningSounds.
  ///
  /// In en, this message translates to:
  /// **'Warning sounds'**
  String get settingsWarningSounds;

  /// No description provided for @automaticWarningTitle.
  ///
  /// In en, this message translates to:
  /// **'Warning'**
  String get automaticWarningTitle;

  /// No description provided for @automaticInformationTitle.
  ///
  /// In en, this message translates to:
  /// **'Information'**
  String get automaticInformationTitle;

  /// No description provided for @settingsAdvancedTitle.
  ///
  /// In en, this message translates to:
  /// **'Advanced / backend status'**
  String get settingsAdvancedTitle;

  /// No description provided for @settingsPrivacyTitle.
  ///
  /// In en, this message translates to:
  /// **'Privacy and consent'**
  String get settingsPrivacyTitle;

  /// No description provided for @settingsConnectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Backend features'**
  String get settingsConnectionTitle;

  /// No description provided for @settingsConnectionBody.
  ///
  /// In en, this message translates to:
  /// **'Check which assistant features the backend can provide right now.'**
  String get settingsConnectionBody;

  /// No description provided for @settingsConnectionCheck.
  ///
  /// In en, this message translates to:
  /// **'Check connection'**
  String get settingsConnectionCheck;

  /// No description provided for @settingsConnectionChecking.
  ///
  /// In en, this message translates to:
  /// **'Checking the backend…'**
  String get settingsConnectionChecking;

  /// No description provided for @settingsConnectionReachable.
  ///
  /// In en, this message translates to:
  /// **'Backend reachable.'**
  String get settingsConnectionReachable;

  /// No description provided for @settingsConnectionNotConfigured.
  ///
  /// In en, this message translates to:
  /// **'No backend address is configured in this build.'**
  String get settingsConnectionNotConfigured;

  /// No description provided for @settingsConnectionUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The backend could not be reached. Check that the phone and the computer are on the same network.'**
  String get settingsConnectionUnavailable;

  /// No description provided for @settingsConnectionInvalid.
  ///
  /// In en, this message translates to:
  /// **'The backend sent an unexpected response.'**
  String get settingsConnectionInvalid;

  /// No description provided for @capabilityObjectDetection.
  ///
  /// In en, this message translates to:
  /// **'Object detection'**
  String get capabilityObjectDetection;

  /// No description provided for @capabilityTextReading.
  ///
  /// In en, this message translates to:
  /// **'Text reading'**
  String get capabilityTextReading;

  /// No description provided for @capabilityVoice.
  ///
  /// In en, this message translates to:
  /// **'Voice questions'**
  String get capabilityVoice;

  /// No description provided for @capabilityLiveStream.
  ///
  /// In en, this message translates to:
  /// **'Live streaming'**
  String get capabilityLiveStream;

  /// No description provided for @capabilityReady.
  ///
  /// In en, this message translates to:
  /// **'Ready'**
  String get capabilityReady;

  /// No description provided for @capabilityNotLoaded.
  ///
  /// In en, this message translates to:
  /// **'Set up, not loaded yet'**
  String get capabilityNotLoaded;

  /// No description provided for @capabilityNotConfigured.
  ///
  /// In en, this message translates to:
  /// **'Not set up'**
  String get capabilityNotConfigured;

  /// No description provided for @capabilityUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Unavailable'**
  String get capabilityUnavailable;

  /// No description provided for @capabilityOn.
  ///
  /// In en, this message translates to:
  /// **'On'**
  String get capabilityOn;

  /// No description provided for @capabilityOff.
  ///
  /// In en, this message translates to:
  /// **'Off'**
  String get capabilityOff;

  /// No description provided for @capabilityNote.
  ///
  /// In en, this message translates to:
  /// **'“Ready” means the feature is installed. It does not mean its accuracy has been checked.'**
  String get capabilityNote;

  /// No description provided for @capabilityAnswerLanguagesTitle.
  ///
  /// In en, this message translates to:
  /// **'Answer languages'**
  String get capabilityAnswerLanguagesTitle;

  /// No description provided for @capabilityAnswerLanguagesBody.
  ///
  /// In en, this message translates to:
  /// **'Which languages the backend can generate answers in, and whether each path is certified.'**
  String get capabilityAnswerLanguagesBody;

  /// No description provided for @capabilityAnswerLanguageRow.
  ///
  /// In en, this message translates to:
  /// **'{language}: {status}'**
  String capabilityAnswerLanguageRow(String language, String status);

  /// No description provided for @capabilityAnswerCertified.
  ///
  /// In en, this message translates to:
  /// **'Certified for grounded answers'**
  String get capabilityAnswerCertified;

  /// No description provided for @capabilityAnswerNotCertified.
  ///
  /// In en, this message translates to:
  /// **'Not certified for answers'**
  String get capabilityAnswerNotCertified;

  /// No description provided for @capabilityAnswerDraftNotBenchmarked.
  ///
  /// In en, this message translates to:
  /// **'Draft path only — not benchmarked'**
  String get capabilityAnswerDraftNotBenchmarked;

  /// No description provided for @capabilityAnswerCertificationUnknown.
  ///
  /// In en, this message translates to:
  /// **'Certification unknown'**
  String get capabilityAnswerCertificationUnknown;

  /// No description provided for @capabilityUiLanguageNote.
  ///
  /// In en, this message translates to:
  /// **'App interface language is separate from answer-language certification.'**
  String get capabilityUiLanguageNote;

  /// No description provided for @capabilityPiperArabicTitle.
  ///
  /// In en, this message translates to:
  /// **'Arabic speech output (Piper)'**
  String get capabilityPiperArabicTitle;

  /// No description provided for @capabilityPiperArabicBody.
  ///
  /// In en, this message translates to:
  /// **'Separate from whether Arabic answers are certified.'**
  String get capabilityPiperArabicBody;

  /// No description provided for @historyAnswerLanguageNotCertified.
  ///
  /// In en, this message translates to:
  /// **'Arabic answers are not certified on this backend. Switch the app to English for questions, or check backend features in Settings.'**
  String get historyAnswerLanguageNotCertified;

  /// No description provided for @historyErrorUnsupportedLanguage.
  ///
  /// In en, this message translates to:
  /// **'This answer language is not certified or supported by the backend.'**
  String get historyErrorUnsupportedLanguage;

  /// No description provided for @settingsAboutTitle.
  ///
  /// In en, this message translates to:
  /// **'About this build'**
  String get settingsAboutTitle;

  /// No description provided for @settingsBuildLabel.
  ///
  /// In en, this message translates to:
  /// **'Build'**
  String get settingsBuildLabel;

  /// No description provided for @settingsBuildValue.
  ///
  /// In en, this message translates to:
  /// **'Flutter development preview'**
  String get settingsBuildValue;

  /// No description provided for @settingsAppIdLabel.
  ///
  /// In en, this message translates to:
  /// **'Application ID'**
  String get settingsAppIdLabel;

  /// No description provided for @connectionLiveStreamActive.
  ///
  /// In en, this message translates to:
  /// **'Live stream connected. Video is sent until you press Stop or leave the app.'**
  String get connectionLiveStreamActive;

  /// No description provided for @connectionLiveStreamReconnecting.
  ///
  /// In en, this message translates to:
  /// **'Reconnecting live stream…'**
  String get connectionLiveStreamReconnecting;

  /// No description provided for @connectionLiveStreamError.
  ///
  /// In en, this message translates to:
  /// **'Live stream is not connected. No media is being sent.'**
  String get connectionLiveStreamError;

  /// No description provided for @connectionApiDegraded.
  ///
  /// In en, this message translates to:
  /// **'Network issue. {count} question(s) waiting to send.'**
  String connectionApiDegraded(int count);

  /// No description provided for @historyQuestionQueued.
  ///
  /// In en, this message translates to:
  /// **'Question saved. It will send when the connection recovers (not delivered yet).'**
  String get historyQuestionQueued;

  /// No description provided for @shareDashboardButton.
  ///
  /// In en, this message translates to:
  /// **'Share with dashboard'**
  String get shareDashboardButton;

  /// No description provided for @shareDashboardButtonHint.
  ///
  /// In en, this message translates to:
  /// **'Creates a view-only credential so a helper can watch this session on the dashboard.'**
  String get shareDashboardButtonHint;

  /// No description provided for @shareDashboardCreating.
  ///
  /// In en, this message translates to:
  /// **'Creating viewer access…'**
  String get shareDashboardCreating;

  /// No description provided for @shareDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'Dashboard viewer access'**
  String get shareDialogTitle;

  /// No description provided for @shareDialogWarning.
  ///
  /// In en, this message translates to:
  /// **'Anyone with this credential can view the live session until it expires. Share it only with someone you trust.'**
  String get shareDialogWarning;

  /// No description provided for @shareScanQr.
  ///
  /// In en, this message translates to:
  /// **'Scan this QR code on the dashboard to fill both fields.'**
  String get shareScanQr;

  /// No description provided for @shareSessionIdLabel.
  ///
  /// In en, this message translates to:
  /// **'Session ID'**
  String get shareSessionIdLabel;

  /// No description provided for @shareCredentialLabel.
  ///
  /// In en, this message translates to:
  /// **'Viewer credential'**
  String get shareCredentialLabel;

  /// No description provided for @shareExpiresAt.
  ///
  /// In en, this message translates to:
  /// **'Expires {dateTime}'**
  String shareExpiresAt(String dateTime);

  /// No description provided for @shareCopy.
  ///
  /// In en, this message translates to:
  /// **'Copy'**
  String get shareCopy;

  /// No description provided for @shareCopied.
  ///
  /// In en, this message translates to:
  /// **'Copied'**
  String get shareCopied;

  /// No description provided for @shareCopySessionId.
  ///
  /// In en, this message translates to:
  /// **'Copy session ID'**
  String get shareCopySessionId;

  /// No description provided for @shareCopyCredential.
  ///
  /// In en, this message translates to:
  /// **'Copy viewer credential'**
  String get shareCopyCredential;

  /// No description provided for @shareClose.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get shareClose;

  /// No description provided for @shareErrorTitle.
  ///
  /// In en, this message translates to:
  /// **'Could not share with dashboard'**
  String get shareErrorTitle;

  /// No description provided for @shareErrorLimit.
  ///
  /// In en, this message translates to:
  /// **'This session already has the maximum number of dashboard viewers.'**
  String get shareErrorLimit;

  /// No description provided for @shareErrorExpired.
  ///
  /// In en, this message translates to:
  /// **'This session has expired. Stop the camera and start again.'**
  String get shareErrorExpired;

  /// No description provided for @shareErrorForbidden.
  ///
  /// In en, this message translates to:
  /// **'This session does not allow creating dashboard viewers.'**
  String get shareErrorForbidden;

  /// No description provided for @shareErrorRateLimited.
  ///
  /// In en, this message translates to:
  /// **'Too many requests. Try again in a moment.'**
  String get shareErrorRateLimited;

  /// No description provided for @shareErrorUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The server could not be reached. Check the connection and try again.'**
  String get shareErrorUnavailable;

  /// No description provided for @cameraDescriptionStreaming.
  ///
  /// In en, this message translates to:
  /// **'Local preview, or a live stream to someone you share it with when you allow it.'**
  String get cameraDescriptionStreaming;

  /// No description provided for @cameraConsentBodyStreaming.
  ///
  /// In en, this message translates to:
  /// **'Choose each permission separately. Starting creates a protected backend session. With live stream on, camera video is sent to that session\'s private room.'**
  String get cameraConsentBodyStreaming;

  /// No description provided for @cameraConsentStreamingAvailable.
  ///
  /// In en, this message translates to:
  /// **'Video is sent live to this session\'s private room until you press Stop or leave the app.'**
  String get cameraConsentStreamingAvailable;

  /// No description provided for @cameraConsentMicrophoneStreaming.
  ///
  /// In en, this message translates to:
  /// **'Used only with live stream on: microphone audio is then sent to the session room.'**
  String get cameraConsentMicrophoneStreaming;

  /// No description provided for @cameraStreamingTransfer.
  ///
  /// In en, this message translates to:
  /// **'Live video is sent to the protected session room. Selected still images are stored only with separate image-storage consent.'**
  String get cameraStreamingTransfer;

  /// No description provided for @cameraStreamingAudio.
  ///
  /// In en, this message translates to:
  /// **'Microphone audio is included in the live stream.'**
  String get cameraStreamingAudio;

  /// No description provided for @cameraAgreeAndStartStream.
  ///
  /// In en, this message translates to:
  /// **'Agree and start live stream'**
  String get cameraAgreeAndStartStream;

  /// No description provided for @cameraStreamConnectErrorTitle.
  ///
  /// In en, this message translates to:
  /// **'Live stream could not start'**
  String get cameraStreamConnectErrorTitle;

  /// No description provided for @cameraStreamConnectError.
  ///
  /// In en, this message translates to:
  /// **'Could not connect to the live stream server. Check that the phone and the server are on the same Wi-Fi, then try again.'**
  String get cameraStreamConnectError;

  /// No description provided for @cameraOperatorMessageTitle.
  ///
  /// In en, this message translates to:
  /// **'Message from your helper'**
  String get cameraOperatorMessageTitle;

  /// No description provided for @cameraDetectedObjects.
  ///
  /// In en, this message translates to:
  /// **'Detected: {objects}'**
  String cameraDetectedObjects(String objects);

  /// No description provided for @cameraAnnounceObjects.
  ///
  /// In en, this message translates to:
  /// **'Announce objects'**
  String get cameraAnnounceObjects;

  /// No description provided for @cameraAnnounceObjectsHint.
  ///
  /// In en, this message translates to:
  /// **'Speak newly detected object names.'**
  String get cameraAnnounceObjectsHint;

  /// No description provided for @cameraAnnounceObjectsMessage.
  ///
  /// In en, this message translates to:
  /// **'I can see: {objects}'**
  String cameraAnnounceObjectsMessage(String objects);

  /// No description provided for @cameraAnnounceTextMessage.
  ///
  /// In en, this message translates to:
  /// **'Text: {text}'**
  String cameraAnnounceTextMessage(String text);

  /// No description provided for @helpTitle.
  ///
  /// In en, this message translates to:
  /// **'How to use ViewSense'**
  String get helpTitle;

  /// No description provided for @helpButton.
  ///
  /// In en, this message translates to:
  /// **'How to use'**
  String get helpButton;

  /// No description provided for @helpButtonHint.
  ///
  /// In en, this message translates to:
  /// **'Opens step-by-step instructions for Assist, warnings, history, and sharing.'**
  String get helpButtonHint;

  /// No description provided for @helpStepConnect.
  ///
  /// In en, this message translates to:
  /// **'In Settings, check the backend connection before starting.'**
  String get helpStepConnect;

  /// No description provided for @helpStepCamera.
  ///
  /// In en, this message translates to:
  /// **'In Assist, allow the camera and press Start.'**
  String get helpStepCamera;

  /// No description provided for @helpStepVoice.
  ///
  /// In en, this message translates to:
  /// **'Hold the microphone button while asking a question, then release.'**
  String get helpStepVoice;

  /// No description provided for @helpStepRead.
  ///
  /// In en, this message translates to:
  /// **'Press Read text to hear the text currently detected by the camera.'**
  String get helpStepRead;

  /// No description provided for @helpStepWarnings.
  ///
  /// In en, this message translates to:
  /// **'Red warnings (sound and vibration) are only for a wall, a closed door, or something touching the camera. A warning that arrives during an answer vibrates at once and is spoken after the answer.'**
  String get helpStepWarnings;

  /// No description provided for @helpStepLanguage.
  ///
  /// In en, this message translates to:
  /// **'Switch English or Arabic in Settings; the whole layout follows the selected language.'**
  String get helpStepLanguage;

  /// No description provided for @helpStepHistory.
  ///
  /// In en, this message translates to:
  /// **'Open History to review this session\'s questions, answers, and warnings.'**
  String get helpStepHistory;

  /// No description provided for @helpStepShare.
  ///
  /// In en, this message translates to:
  /// **'Use Share with dashboard to show a trusted helper the session QR and viewer details.'**
  String get helpStepShare;

  /// No description provided for @helpStepSemantics.
  ///
  /// In en, this message translates to:
  /// **'Step {number}: {text}'**
  String helpStepSemantics(int number, String text);

  /// No description provided for @assistStartHint.
  ///
  /// In en, this message translates to:
  /// **'Starts the camera. The first time, you choose the permissions.'**
  String get assistStartHint;

  /// No description provided for @assistStopHint.
  ///
  /// In en, this message translates to:
  /// **'Stops the camera and ends this session.'**
  String get assistStopHint;

  /// No description provided for @cameraReadTextHint.
  ///
  /// In en, this message translates to:
  /// **'Reads all text the camera sees, out loud.'**
  String get cameraReadTextHint;

  /// No description provided for @settingsSpeakAnswersHint.
  ///
  /// In en, this message translates to:
  /// **'Reads answers aloud after voice questions.'**
  String get settingsSpeakAnswersHint;

  /// No description provided for @settingsAutomaticWarningsHint.
  ///
  /// In en, this message translates to:
  /// **'Announces important new warnings during a session.'**
  String get settingsAutomaticWarningsHint;

  /// No description provided for @settingsVibrateWarningsHint.
  ///
  /// In en, this message translates to:
  /// **'Vibrates with a distinct pattern for each warning type.'**
  String get settingsVibrateWarningsHint;

  /// No description provided for @settingsWarningSoundsHint.
  ///
  /// In en, this message translates to:
  /// **'Plays a short sound for door, wall, and other warnings.'**
  String get settingsWarningSoundsHint;

  /// No description provided for @settingsConnectionCheckHint.
  ///
  /// In en, this message translates to:
  /// **'Checks which backend features are available now.'**
  String get settingsConnectionCheckHint;

  /// No description provided for @settingsLanguageEnglishHint.
  ///
  /// In en, this message translates to:
  /// **'Changes the interface and questions to English.'**
  String get settingsLanguageEnglishHint;

  /// No description provided for @settingsLanguageArabicHint.
  ///
  /// In en, this message translates to:
  /// **'Changes the interface and questions to Arabic.'**
  String get settingsLanguageArabicHint;

  /// No description provided for @historyEmptyTitle.
  ///
  /// In en, this message translates to:
  /// **'No activity yet'**
  String get historyEmptyTitle;

  /// No description provided for @historyEmptyBody.
  ///
  /// In en, this message translates to:
  /// **'Start the camera in Assist. Your questions, answers and warnings will appear here.'**
  String get historyEmptyBody;

  /// No description provided for @historyOpenAssist.
  ///
  /// In en, this message translates to:
  /// **'Go to Assist'**
  String get historyOpenAssist;

  /// No description provided for @historyOpenAssistHint.
  ///
  /// In en, this message translates to:
  /// **'Opens Assist so you can start the camera.'**
  String get historyOpenAssistHint;

  /// No description provided for @historyClear.
  ///
  /// In en, this message translates to:
  /// **'Clear'**
  String get historyClear;

  /// No description provided for @historyClearHint.
  ///
  /// In en, this message translates to:
  /// **'Removes the last session\'s activity from this device.'**
  String get historyClearHint;

  /// No description provided for @historyWarningsSection.
  ///
  /// In en, this message translates to:
  /// **'Warnings ({count})'**
  String historyWarningsSection(int count);

  /// No description provided for @historyWarningsEmpty.
  ///
  /// In en, this message translates to:
  /// **'No warnings in this session.'**
  String get historyWarningsEmpty;

  /// No description provided for @historyRefreshHint.
  ///
  /// In en, this message translates to:
  /// **'Loads the latest questions, answers, and warnings.'**
  String get historyRefreshHint;

  /// No description provided for @historyLastSessionLabel.
  ///
  /// In en, this message translates to:
  /// **'Last session activity'**
  String get historyLastSessionLabel;

  /// No description provided for @historyQuestionLabel.
  ///
  /// In en, this message translates to:
  /// **'Question: {text}'**
  String historyQuestionLabel(String text);

  /// No description provided for @historyAnswerLabel.
  ///
  /// In en, this message translates to:
  /// **'Answer: {text}'**
  String historyAnswerLabel(String text);

  /// No description provided for @imageStorageConsent.
  ///
  /// In en, this message translates to:
  /// **'Store selected images (optional)'**
  String get imageStorageConsent;

  /// No description provided for @imageStorageExplanation.
  ///
  /// In en, this message translates to:
  /// **'Selected images are stored locally on the backend computer for up to 180 seconds. Detected faces are blurred. Face recognition is not performed. Automatic blurring may miss faces. Turn this off during the session to delete stored images.'**
  String get imageStorageExplanation;

  /// No description provided for @imageStorageUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Image storage is unavailable or disabled on this backend. Camera use can continue.'**
  String get imageStorageUnavailable;

  /// No description provided for @imageStorageUpdateFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not update image-storage consent. Your previous choice remains active. Try again.'**
  String get imageStorageUpdateFailed;

  /// No description provided for @imageStorageRevoked.
  ///
  /// In en, this message translates to:
  /// **'Image-storage consent withdrawn. Stored images have been deleted.'**
  String get imageStorageRevoked;

  /// No description provided for @settingsTestWarning.
  ///
  /// In en, this message translates to:
  /// **'Test warning'**
  String get settingsTestWarning;

  /// No description provided for @settingsTestWarningFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not play the test warning.'**
  String get settingsTestWarningFailed;

  /// No description provided for @startLine.
  ///
  /// In en, this message translates to:
  /// **'Point the camera and ask about what is in front of you.'**
  String get startLine;

  /// No description provided for @startEasyModeHint.
  ///
  /// In en, this message translates to:
  /// **'One huge Ask button, large controls, and everything spoken.'**
  String get startEasyModeHint;

  /// No description provided for @consentSheetIntro.
  ///
  /// In en, this message translates to:
  /// **'Choose what ViewSense may use. You can change this later in Settings, Privacy.'**
  String get consentSheetIntro;

  /// No description provided for @consentSheetStart.
  ///
  /// In en, this message translates to:
  /// **'Allow and start'**
  String get consentSheetStart;

  /// No description provided for @consentSheetStartHint.
  ///
  /// In en, this message translates to:
  /// **'Saves these choices and starts the camera.'**
  String get consentSheetStartHint;

  /// No description provided for @consentSheetCancel.
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get consentSheetCancel;

  /// No description provided for @statusConnecting.
  ///
  /// In en, this message translates to:
  /// **'Connecting…'**
  String get statusConnecting;

  /// No description provided for @statusNotConnected.
  ///
  /// In en, this message translates to:
  /// **'Not connected'**
  String get statusNotConnected;

  /// No description provided for @describeButton.
  ///
  /// In en, this message translates to:
  /// **'Describe'**
  String get describeButton;

  /// No description provided for @describeHint.
  ///
  /// In en, this message translates to:
  /// **'Describes the scene in one answer: objects, text and colours.'**
  String get describeHint;

  /// No description provided for @describeQuestion.
  ///
  /// In en, this message translates to:
  /// **'Describe what is in front of me.'**
  String get describeQuestion;

  /// No description provided for @describeTitle.
  ///
  /// In en, this message translates to:
  /// **'Scene description'**
  String get describeTitle;

  /// No description provided for @describeWorking.
  ///
  /// In en, this message translates to:
  /// **'Describing…'**
  String get describeWorking;

  /// No description provided for @describeFailed.
  ///
  /// In en, this message translates to:
  /// **'I can\'t describe the scene right now. Try again.'**
  String get describeFailed;

  /// No description provided for @readTextPending.
  ///
  /// In en, this message translates to:
  /// **'I couldn\'t read the text this time. Hold the camera steady and press Read text again.'**
  String get readTextPending;

  /// No description provided for @readTextNone.
  ///
  /// In en, this message translates to:
  /// **'I can\'t see any text.'**
  String get readTextNone;

  /// No description provided for @describeNeedsStream.
  ///
  /// In en, this message translates to:
  /// **'Describe needs the live stream. Turn on Live stream in Settings, Privacy, then press Start again.'**
  String get describeNeedsStream;

  /// No description provided for @describeOneColour.
  ///
  /// In en, this message translates to:
  /// **'Main colour: {colour}.'**
  String describeOneColour(String colour);

  /// No description provided for @describeTwoColours.
  ///
  /// In en, this message translates to:
  /// **'Main colours: {primary} and {secondary}.'**
  String describeTwoColours(String primary, String secondary);

  /// No description provided for @colourBlack.
  ///
  /// In en, this message translates to:
  /// **'black'**
  String get colourBlack;

  /// No description provided for @colourWhite.
  ///
  /// In en, this message translates to:
  /// **'white'**
  String get colourWhite;

  /// No description provided for @colourGrey.
  ///
  /// In en, this message translates to:
  /// **'grey'**
  String get colourGrey;

  /// No description provided for @colourBrown.
  ///
  /// In en, this message translates to:
  /// **'brown'**
  String get colourBrown;

  /// No description provided for @colourPink.
  ///
  /// In en, this message translates to:
  /// **'pink'**
  String get colourPink;

  /// No description provided for @colourRed.
  ///
  /// In en, this message translates to:
  /// **'red'**
  String get colourRed;

  /// No description provided for @colourOrange.
  ///
  /// In en, this message translates to:
  /// **'orange'**
  String get colourOrange;

  /// No description provided for @colourYellow.
  ///
  /// In en, this message translates to:
  /// **'yellow'**
  String get colourYellow;

  /// No description provided for @colourGreen.
  ///
  /// In en, this message translates to:
  /// **'green'**
  String get colourGreen;

  /// No description provided for @colourBlue.
  ///
  /// In en, this message translates to:
  /// **'blue'**
  String get colourBlue;

  /// No description provided for @colourPurple.
  ///
  /// In en, this message translates to:
  /// **'purple'**
  String get colourPurple;

  /// No description provided for @answerRepeat.
  ///
  /// In en, this message translates to:
  /// **'Repeat'**
  String get answerRepeat;

  /// No description provided for @answerRepeatHint.
  ///
  /// In en, this message translates to:
  /// **'Speaks the answer again.'**
  String get answerRepeatHint;

  /// No description provided for @answerClose.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get answerClose;

  /// No description provided for @answerCloseHint.
  ///
  /// In en, this message translates to:
  /// **'Hides the answer. You can also swipe it down.'**
  String get answerCloseHint;

  /// No description provided for @easyModeTitle.
  ///
  /// In en, this message translates to:
  /// **'Easy mode'**
  String get easyModeTitle;

  /// No description provided for @settingsDisplayTitle.
  ///
  /// In en, this message translates to:
  /// **'Display & accessibility'**
  String get settingsDisplayTitle;

  /// No description provided for @settingsThemeTitle.
  ///
  /// In en, this message translates to:
  /// **'Theme'**
  String get settingsThemeTitle;

  /// No description provided for @themeSystem.
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get themeSystem;

  /// No description provided for @themeLight.
  ///
  /// In en, this message translates to:
  /// **'Light'**
  String get themeLight;

  /// No description provided for @themeDark.
  ///
  /// In en, this message translates to:
  /// **'Dark'**
  String get themeDark;

  /// No description provided for @settingsHighContrast.
  ///
  /// In en, this message translates to:
  /// **'High contrast'**
  String get settingsHighContrast;

  /// No description provided for @settingsHighContrastHint.
  ///
  /// In en, this message translates to:
  /// **'Stronger colours and borders.'**
  String get settingsHighContrastHint;

  /// No description provided for @settingsTextSize.
  ///
  /// In en, this message translates to:
  /// **'Text size'**
  String get settingsTextSize;

  /// No description provided for @textSizeNormal.
  ///
  /// In en, this message translates to:
  /// **'Normal (phone setting)'**
  String get textSizeNormal;

  /// No description provided for @textSizeLarge.
  ///
  /// In en, this message translates to:
  /// **'Large (125%)'**
  String get textSizeLarge;

  /// No description provided for @textSizeExtraLarge.
  ///
  /// In en, this message translates to:
  /// **'Extra large (150%)'**
  String get textSizeExtraLarge;

  /// No description provided for @settingsShowBoxes.
  ///
  /// In en, this message translates to:
  /// **'Show boxes'**
  String get settingsShowBoxes;

  /// No description provided for @settingsShowBoxesHint.
  ///
  /// In en, this message translates to:
  /// **'Draws thin boxes around detected objects on the camera image.'**
  String get settingsShowBoxesHint;

  /// No description provided for @settingsSpeechTitle.
  ///
  /// In en, this message translates to:
  /// **'Speech'**
  String get settingsSpeechTitle;

  /// No description provided for @settingsWarningsTitle.
  ///
  /// In en, this message translates to:
  /// **'Warnings'**
  String get settingsWarningsTitle;

  /// No description provided for @settingsPrivacyApplyNext.
  ///
  /// In en, this message translates to:
  /// **'Microphone and live-stream changes apply the next time you press Start.'**
  String get settingsPrivacyApplyNext;

  /// No description provided for @settingsReviewPermissions.
  ///
  /// In en, this message translates to:
  /// **'Ask me again at next Start'**
  String get settingsReviewPermissions;

  /// No description provided for @settingsReviewPermissionsHint.
  ///
  /// In en, this message translates to:
  /// **'Shows the permission sheet the next time you press Start.'**
  String get settingsReviewPermissionsHint;

  /// No description provided for @settingsSessionLabel.
  ///
  /// In en, this message translates to:
  /// **'Session permissions'**
  String get settingsSessionLabel;

  /// No description provided for @settingsConnectionSection.
  ///
  /// In en, this message translates to:
  /// **'Connection'**
  String get settingsConnectionSection;

  /// No description provided for @settingsHelpTitle.
  ///
  /// In en, this message translates to:
  /// **'Help'**
  String get settingsHelpTitle;

  /// No description provided for @settingsKeptInMemory.
  ///
  /// In en, this message translates to:
  /// **'These settings are kept until the app is closed.'**
  String get settingsKeptInMemory;

  /// No description provided for @shareNeedsSession.
  ///
  /// In en, this message translates to:
  /// **'Start a session in Assist to share it with the dashboard.'**
  String get shareNeedsSession;

  /// No description provided for @helpStepDescribe.
  ///
  /// In en, this message translates to:
  /// **'Press Describe to hear one full description of what the camera sees: objects, text and colours.'**
  String get helpStepDescribe;

  /// No description provided for @helpStepEasyMode.
  ///
  /// In en, this message translates to:
  /// **'Turn on Easy mode on the start screen or in Settings for one huge Ask button and larger controls.'**
  String get helpStepEasyMode;

  /// No description provided for @textSizePreview.
  ///
  /// In en, this message translates to:
  /// **'Preview: this is how text looks in ViewSense.'**
  String get textSizePreview;

  /// No description provided for @textSizePreviewLabel.
  ///
  /// In en, this message translates to:
  /// **'Text size preview'**
  String get textSizePreviewLabel;

  /// No description provided for @settingsMoreTitle.
  ///
  /// In en, this message translates to:
  /// **'More settings'**
  String get settingsMoreTitle;

  /// No description provided for @settingsMoreDisplayTitle.
  ///
  /// In en, this message translates to:
  /// **'Screen and speech'**
  String get settingsMoreDisplayTitle;

  /// No description provided for @settingsWarningOptionsTitle.
  ///
  /// In en, this message translates to:
  /// **'Warning options'**
  String get settingsWarningOptionsTitle;

  /// No description provided for @settingsVoiceTitle.
  ///
  /// In en, this message translates to:
  /// **'Voice'**
  String get settingsVoiceTitle;

  /// No description provided for @settingsVoiceHint.
  ///
  /// In en, this message translates to:
  /// **'Pick the voice that sounds clearest to you.'**
  String get settingsVoiceHint;

  /// No description provided for @settingsVoiceAutomatic.
  ///
  /// In en, this message translates to:
  /// **'Automatic (most natural)'**
  String get settingsVoiceAutomatic;

  /// No description provided for @settingsVoiceTest.
  ///
  /// In en, this message translates to:
  /// **'Test voice'**
  String get settingsVoiceTest;

  /// No description provided for @settingsVoiceNone.
  ///
  /// In en, this message translates to:
  /// **'No voices found on this phone.'**
  String get settingsVoiceNone;

  /// No description provided for @helpEasyTitle.
  ///
  /// In en, this message translates to:
  /// **'Easy mode'**
  String get helpEasyTitle;

  /// No description provided for @helpEasyText.
  ///
  /// In en, this message translates to:
  /// **'Hold the big button and ask. Let go to hear the answer. Tap Read text to read signs. Tap Stop to end.'**
  String get helpEasyText;
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(lookupAppLocalizations(locale));
  }

  @override
  bool isSupported(Locale locale) =>
      <String>['ar', 'en'].contains(locale.languageCode);

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

AppLocalizations lookupAppLocalizations(Locale locale) {
  // Lookup logic when only language code is specified.
  switch (locale.languageCode) {
    case 'ar':
      return AppLocalizationsAr();
    case 'en':
      return AppLocalizationsEn();
  }

  throw FlutterError(
    'AppLocalizations.delegate failed to load unsupported locale "$locale". This is likely '
    'an issue with the localizations generation tool. Please file an issue '
    'on GitHub with a reproducible sample app and the gen-l10n configuration '
    'that was used.',
  );
}
