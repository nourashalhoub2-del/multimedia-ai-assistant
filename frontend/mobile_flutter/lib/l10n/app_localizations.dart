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

  /// No description provided for @navHome.
  ///
  /// In en, this message translates to:
  /// **'Home'**
  String get navHome;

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

  /// No description provided for @cameraTitle.
  ///
  /// In en, this message translates to:
  /// **'Camera'**
  String get cameraTitle;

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
  /// **'No photos or videos are captured or saved.'**
  String get cameraNoCapture;

  /// No description provided for @cameraNoTransfer.
  ///
  /// In en, this message translates to:
  /// **'Nothing is uploaded, streamed, or sent to the backend.'**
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
  /// **'The camera is visible only on this screen. Leaving the screen stops it.'**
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
  /// **'Video is published to the protected session room only while this screen stays open and consent remains granted.'**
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

  String get historyNoActiveSessionBody;

  String historyActiveSessionLabel(String sessionId);

  String get historyRefresh;

  String get historyAskTitle;

  String get historyAskFieldLabel;

  String get historyAskSubmit;

  String get historyLatestAnswer;

  String historyUncertaintyLabel(String level);

  String historyFramesSection(int count);

  String get historyFramesEmpty;

  String get historyObjectsNone;

  String get historyTextNone;

  String historyAnswersSection(int count);

  String get historyAnswersEmpty;

  String get historyErrorUnauthorized;

  String get historyErrorForbidden;

  String get historyErrorMismatch;

  String get historyErrorNotFound;

  String get historyErrorValidation;

  String get voiceAskTitle;

  String get voicePlaybackConsent;

  String get voiceRecordStart;

  String get voiceRecordStop;

  String get voiceRecordCancel;

  String get voiceStatusIdle;

  String get voiceStatusRecording;

  String get voiceStatusUploading;

  String get voiceStatusSuccess;

  String get voiceStatusConsentRequired;

  String get voiceStatusPermissionDenied;

  String get voiceStatusUnavailable;

  String voiceStatusError(String detail);

  String get voiceTranscriptLabel;

  String voiceSpeechUnavailable(String reason);

  /// No description provided for @settingsTitle.
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get settingsTitle;

  /// No description provided for @settingsDescription.
  ///
  /// In en, this message translates to:
  /// **'Language and information about this build.'**
  String get settingsDescription;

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

  /// No description provided for @settingsLanguageSessionOnly.
  ///
  /// In en, this message translates to:
  /// **'The language choice applies until the app closes.'**
  String get settingsLanguageSessionOnly;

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

  String get capabilityAnswerLanguagesTitle;

  String get capabilityAnswerLanguagesBody;

  String capabilityAnswerLanguageRow(String language, String status);

  String get capabilityAnswerCertified;

  String get capabilityAnswerNotCertified;

  String get capabilityAnswerDraftNotBenchmarked;

  String get capabilityAnswerCertificationUnknown;

  String get capabilityUiLanguageNote;

  String get capabilityPiperArabicTitle;

  String get capabilityPiperArabicBody;

  String get historyAnswerLanguageNotCertified;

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

  String get connectionLiveStreamActive;

  String get connectionLiveStreamReconnecting;

  String get connectionLiveStreamError;

  String connectionApiDegraded(int count);

  String get historyQuestionQueued;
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
