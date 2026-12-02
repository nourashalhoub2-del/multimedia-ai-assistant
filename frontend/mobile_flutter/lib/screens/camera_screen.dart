import 'dart:async';

import 'package:flutter/material.dart';

import '../api/live_detections.dart';
import '../api/proactive_alert_poller.dart';
import '../api/session_data_client.dart';
import '../api/warning_policy.dart';
import '../api/viewer_grant_client.dart';
import '../camera/local_camera.dart';
import '../l10n/app_localizations.dart';
import '../localization/detector_label_localizer.dart';
import '../livekit/livekit_publisher.dart';
import '../livekit/livekit_token_client.dart';
import '../livekit/operator_messages.dart';
import '../livekit/publisher_consent.dart';
import '../platform/screen_wake_lock.dart';
import '../platform/warning_haptics.dart';
import '../diagnostics/warning_diagnostics.dart';
import '../session/capabilities.dart';
import '../session/answer_language_guard.dart';
import '../session/owner_session.dart';
import '../session/scene_description.dart';
import '../settings/app_preferences.dart';
import '../settings/session_permissions.dart';
import '../speech/answer_playback.dart';
import '../speech/answer_playback_port.dart';
import '../speech/proactive_alert_announcer.dart';
import '../speech/warning_sounds.dart';
import '../speech/voice_question_controller.dart';
import '../theme/app_colors.dart';
import '../theme/app_theme.dart';
import '../widgets/assist_controls.dart';
import '../widgets/consent_sheet.dart';
import '../widgets/detection_overlay.dart';
import '../widgets/proactive_alert_banner.dart';
import '../widgets/viewer_grant_dialog.dart';
import '../widgets/app_logo.dart';
import '../widgets/voice_question_panel.dart';

/// Layout width given to the plugin preview before BoxFit.cover scales it.
const double _kPreviewLayoutWidth = 1000;

/// How long an answer card stays before it hides itself (not with TalkBack).
const Duration kAnswerCardDuration = Duration(seconds: 8);

/// One answer shown in the bottom card (voice answer or scene description).
class _AnswerView {
  const _AnswerView({
    required this.question,
    required this.answer,
    required this.language,
    this.questionLanguage,
    this.fromVoice = false,
  });

  final String question;
  final String answer;
  final String language;
  final String? questionLanguage;
  final bool fromVoice;
}

TextDirection _directionFor(String? language) =>
    language != null && language.startsWith('ar')
        ? TextDirection.rtl
        : TextDirection.ltr;

enum _CameraPhase {
  consent,
  starting,
  active,
  denied,
  restricted,
  unavailable,
  sessionError,
  streamConnectError,
  error,
}

/// Consent-gated camera: local preview, or LiveKit publishing when the server
/// enables streaming and the user consents to a live stream.
class CameraScreen extends StatefulWidget {
  const CameraScreen({
    super.key,
    this.gateway,
    this.sessionGateway,
    this.liveKitPublisher,
    this.capabilitiesClient,
    this.viewerGrantClient,
    this.wakeLock,
    this.sessionDataClient,
    this.answerPlayback,
    this.voiceController,
    this.preferences,
    this.labelLocalizer,
    this.onOwnerSessionChanged,
    this.onOpenHelp,
    this.isActive = true,
    this.warningAnnouncer,
    this.permissions,
    this.sceneDescriber,
  });

  final LocalCameraGateway? gateway;
  final OwnerSessionGateway? sessionGateway;
  final LiveKitPublisherController? liveKitPublisher;
  final CapabilitiesClient? capabilitiesClient;
  final ViewerGrantClient? viewerGrantClient;
  final ScreenWakeLock? wakeLock;
  final SessionDataClient? sessionDataClient;
  final AnswerPlaybackPort? answerPlayback;
  final VoiceQuestionController? voiceController;
  final AppPreferences? preferences;
  final DetectorLabelLocalizer? labelLocalizer;
  final ValueChanged<OwnerSession?>? onOwnerSessionChanged;
  final VoidCallback? onOpenHelp;
  final bool isActive;
  final ProactiveAlertAnnouncer? warningAnnouncer;

  /// Session permission choices (one-time sheet + Settings > Privacy).
  final SessionPermissions? permissions;
  final SceneDescriber? sceneDescriber;

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen>
    with WidgetsBindingObserver {
  late final LocalCameraGateway _gateway =
      widget.gateway ?? const PluginLocalCameraGateway();
  late final OwnerSessionGateway _sessionGateway =
      widget.sessionGateway ?? ConfiguredOwnerSessionGateway();
  late final LiveKitPublisherController _liveKitPublisher =
      widget.liveKitPublisher ?? LiveKitPublisherController();
  late final CapabilitiesClient _capabilitiesClient =
      widget.capabilitiesClient ?? CapabilitiesClient();
  late final ViewerGrantClient _viewerGrantClient =
      widget.viewerGrantClient ?? ViewerGrantClient();
  late final ScreenWakeLock _wakeLock =
      widget.wakeLock ?? const PluginScreenWakeLock();
  late final SessionDataClient _sessionDataClient =
      widget.sessionDataClient ?? SessionDataClient();
  late final AnswerPlaybackPort _answerPlayback =
      widget.answerPlayback ?? AnswerPlayback();
  late final bool _ownsAnswerPlayback = widget.answerPlayback == null;
  late final VoiceQuestionController _voice =
      widget.voiceController ?? VoiceQuestionController(
        playback: _answerPlayback,
        useDeviceSpeech: true,
        canPlay: () => mounted && widget.isActive,
      );
  late final bool _ownsVoiceController = widget.voiceController == null;
  late final AppPreferences _preferences =
      widget.preferences ?? AppPreferences();
  late final bool _ownsPreferences = widget.preferences == null;
  late final SessionPermissions _permissions =
      widget.permissions ?? SessionPermissions();
  late final bool _ownsPermissions = widget.permissions == null;
  late final SceneDescriber _describer =
      widget.sceneDescriber ?? SceneDescriber.fromClient(_sessionDataClient);
  late final LiveDetectionPoller _detectionPoller;
  late final ProactiveAlertPoller _alertPoller;
  late final ProactiveAlertAnnouncer _alertAnnouncer = widget.warningAnnouncer ?? ProactiveAlertAnnouncer(
    _answerPlayback,
    haptics: _warningHaptics,
    sounds: _warningSoundOutput,
    translateLabel: _labelLocalizer.translate,
    audioBusy: () => !widget.isActive || _voice.isBusy || _readTextInFlight || _describeInFlight,
  );
  late final DetectorLabelLocalizer _labelLocalizer =
      widget.labelLocalizer ?? DetectorLabelLocalizer();
  late final SystemWarningSoundOutput _warningSoundOutput =
      SystemWarningSoundOutput();
  final SystemWarningHaptics _warningHaptics = SystemWarningHaptics();
  final ObjectAnnouncementDeduplicator _announcementDeduplicator =
      ObjectAnnouncementDeduplicator();
  final ObjectAnnouncementDeduplicator _textAnnouncementDeduplicator =
      ObjectAnnouncementDeduplicator();
  bool _wakeLockHeld = false;
  bool _shareInFlight = false;
  bool _readTextInFlight = false;
  // Yellow boxes for what Read text just read, kept on screen for a few seconds.
  List<LiveOcrLine> _readTextLines = const [];
  Size _readTextSourceSize = const Size(1280, 720);
  Timer? _readTextBoxesExpiry;
  bool _describeInFlight = false;
  _AnswerView? _answer;
  Object? _lastVoiceAnswer;
  Timer? _answerExpiry;
  bool get _announceObjects => _preferences.announceObjects;
  LiveObservation? _latestObservation;
  ProactiveAlert? _latestAlert;
  SessionDataException? _shareFailure;
  BackendCapabilities? _capabilities;
  CapabilitiesFailure? _capabilitiesFailure;

  /// After the first capabilities fetch: `true` only when the backend enables streaming.
  /// Until then, and on failure, treat streaming as off (local-only).
  bool? _serverMediaStreamingEnabled;
  bool _serverAlertsEnabled = false;
  String? _alertPollingOwnerId;
  LocalCameraSession? _session;
  OwnerSession? _ownerSession;
  Timer? _expiryTimer;
  Timer? _observationExpiry;
  Timer? _alertBannerExpiry;
  Timer? _warningQueueTimer;
  _CameraPhase _phase = _CameraPhase.consent;
  SessionFailure? _sessionFailure;
  Duration? _retryAfter;
  bool _cameraConsent = false;
  bool _microphoneConsent = false;
  bool _streamingConsent = false;
  bool _imageStorageConsent = false;
  int _operation = 0;
  Stopwatch? _sessionStartClock;
  bool _firstObservationLogged = false;
  bool _firstBoxesLogged = false;
  int _capabilitiesRequest = 0;
  bool _startRequestInFlight = false;

  void _setOwnerSession(OwnerSession? next) {
    if (identical(_ownerSession, next)) return;
    _ownerSession = next;
    widget.onOwnerSessionChanged?.call(next);
  }

  bool get _canOfferLiveStreaming => _serverMediaStreamingEnabled == true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _preferences.addListener(_handlePreferencesChanged);
    _liveKitPublisher.phaseNotifier.addListener(_handlePublisherPhaseChanged);
    _liveKitPublisher.operatorInboxMessage.addListener(_handleOperatorMessage);
    _voice.onStateChanged = (state) {
      if (!mounted) return;
      // Warnings keep arriving during a question: vibration is never cancelled
      // here; a warning sound stops while recording and the spoken warning
      // waits in the announcer's queue until the answer has been spoken.
      if (state.phase == VoiceQuestionPhase.recording) {
        unawaited(_warningSoundOutput.stop());
      }
      _resumeQueuedWarnings();
      final answer = _voice.state.lastAnswer;
      if (answer != null && !identical(answer, _lastVoiceAnswer)) {
        _lastVoiceAnswer = answer;
        _showAnswer(
          _AnswerView(
            question:
                '${AppLocalizations.of(context).voiceTranscriptLabel} ${answer.transcript}',
            questionLanguage: Localizations.localeOf(context).languageCode,
            answer: answer.answerText,
            language: answer.language,
            fromVoice: true,
          ),
        );
      }
      if (mounted) setState(() {});
    };
    _detectionPoller = LiveDetectionPoller(
      _sessionDataClient.latestObservation,
      _handleObservation,
    );
    _alertPoller = ProactiveAlertPoller(
      _sessionDataClient.listProactiveAlerts,
      _handleProactiveAlerts,
    );
    unawaited(_loadServerCapabilities());
    if (widget.labelLocalizer == null) unawaited(_loadDetectorLabels());
  }

  Future<void> _loadDetectorLabels() async {
    try {
      await _labelLocalizer.load();
      if (mounted) setState(() {});
    } on Object {
      // English detector labels remain available if the optional map cannot load.
    }
  }

  @override
  void didUpdateWidget(covariant CameraScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.isActive && !widget.isActive) {
      // The session and helper inbox stay alive, but Settings owns speech while
      // it is visible. In particular, a voice preview must not be interrupted.
      unawaited(_answerPlayback.stop());
      unawaited(_warningSoundOutput.stop());
    } else if (!oldWidget.isActive && widget.isActive) {
      _resumeQueuedWarnings();
    }
  }

  void _handlePublisherPhaseChanged() {
    if (mounted) setState(() {});
  }

  /// A helper's text message: shown as a card (the notices) and spoken in its
  /// own language, queued like a warning so it never cuts an answer.
  void _handleOperatorMessage() {
    final message = _liveKitPublisher.operatorInboxMessage.value;
    if (message == null || !mounted || _phase != _CameraPhase.active) return;
    final language = RegExp(r'[\u0600-\u06ff]').hasMatch(message.text) ? 'ar' : 'en';
    final spoken = '${lookupAppLocalizations(Locale(language)).cameraOperatorMessageTitle}: ${message.text}';
    final owner = _ownerSession;
    unawaited(
      _alertAnnouncer
          .announce([
            ProactiveAlert(
              sequence: 0,
              type: 'operator_message',
              value: message.dedupeKey,
              message: spoken,
              spokenMessage: spoken,
              timestamp: DateTime.now().toUtc(),
              announce: true,
              severity: 'information',
            ),
          ], enabled: true, languageCode: language, vibrate: false, playSounds: false,
              shouldContinue: () => mounted && identical(_ownerSession, owner) && _phase == _CameraPhase.active)
          .catchError((Object error) => warningDiagnostic('operator_message_speech_failed ${error.runtimeType}'))
          .whenComplete(_resumeQueuedWarnings),
    );
    setState(() {});
  }

  void _handlePreferencesChanged() {
    if (!_announceObjects) unawaited(_answerPlayback.stop());
    final owner = _ownerSession;
    if (_serverAlertsEnabled && owner != null) {
      unawaited(
        _sessionDataClient
            .setProactiveAlertsEnabled(owner, _preferences.automaticWarnings)
            .catchError((Object _) {}),
      );
    }
    if (!_preferences.automaticWarnings) {
      _alertAnnouncer.cancel();
      _warningHaptics.cancel();
      unawaited(_warningSoundOutput.stop());
      _latestAlert = null;
      unawaited(_answerPlayback.stop());
    }
    if (!_preferences.warningSounds) {
      unawaited(_warningSoundOutput.stop());
    }
    if (!_preferences.vibrateOnWarnings) {
      _warningHaptics.cancel();
    }
    if (mounted) setState(() {});
  }

  void _handleProactiveAlerts(List<ProactiveAlert> alerts) {
    warningDiagnostic('dispatch events=${alerts.length} automatic=${_preferences.automaticWarnings} sound=${_preferences.warningSounds} vibration=${_preferences.vibrateOnWarnings}');
    if (!mounted || _phase != _CameraPhase.active || _ownerSession == null ||
        alerts.isEmpty || !_preferences.automaticWarnings) {
      warningDiagnostic('dispatch suppressed inactive_or_disabled');
      return;
    }
    final owner = _ownerSession;
    final announced = alerts.where((alert) => alert.announce &&
        freshProactiveAlert(alert, DateTime.now())).toList();
    if (announced.isEmpty) { warningDiagnostic('suppressed no_fresh_announceable_event'); return; }
    final display = announced.lastWhere(isRedWarning, orElse: () => announced.last);
    final current = _latestAlert;
    if (current == null || !isRedWarning(current) || isRedWarning(display)) {
      _alertBannerExpiry?.cancel();
      setState(() => _latestAlert = display);
      _alertBannerExpiry = Timer(const Duration(seconds: 3), () {
        if (mounted && identical(_latestAlert, display)) setState(() => _latestAlert = null);
      });
    }
    unawaited(
      _alertAnnouncer
          .announce(
            announced,
            enabled: _preferences.automaticWarnings,
            languageCode: Localizations.localeOf(context).languageCode,
            vibrate: _preferences.vibrateOnWarnings,
            playSounds: _preferences.warningSounds,
            shouldContinue: () => mounted && identical(_ownerSession, owner) &&
                _phase == _CameraPhase.active && _preferences.automaticWarnings,
          )
          .catchError((Object error) => warningDiagnostic('dispatch_failed ${error.runtimeType}'))
          .whenComplete(_resumeQueuedWarnings),
    );
  }

  /// Plays warnings queued behind an answer, a recording or a text reading as
  /// soon as the audio is free. Ticks only while something is queued.
  void _resumeQueuedWarnings() {
    if (!mounted || !_alertAnnouncer.hasQueued) {
      _warningQueueTimer?.cancel();
      _warningQueueTimer = null;
      return;
    }
    unawaited(_alertAnnouncer.resume().catchError(
        (Object error) => warningDiagnostic('queued_dispatch_failed ${error.runtimeType}')));
    _warningQueueTimer ??= Timer.periodic(const Duration(milliseconds: 500), (_) {
      if (!mounted || !_alertAnnouncer.hasQueued) {
        _warningQueueTimer?.cancel();
        _warningQueueTimer = null;
        return;
      }
      unawaited(_alertAnnouncer.resume().catchError(
          (Object error) => warningDiagnostic('queued_dispatch_failed ${error.runtimeType}')));
    });
  }

  void _handleObservation(LiveObservation? observation) {
    if (!mounted ||
        _phase != _CameraPhase.active ||
        !_liveKitPublisher.isConnected) {
      return;
    }
    final previous = _latestObservation;
    final current = nextOverlayObservation(previous, observation, DateTime.now());
    // Keep the boxes already on screen (and their expiry timer) until a newer
    // result arrives: an empty or slow poll must not make them blink.
    if (current != null && identical(current, previous)) return;
    _observationExpiry?.cancel();
    if (current != null && !_firstObservationLogged && _sessionStartClock != null) {
      _firstObservationLogged = true;
      warningDiagnostic('session_start stage=first_observation elapsed_ms=${_sessionStartClock!.elapsedMilliseconds} detections=${current.detections.length}');
    }
    if (current != null && current.detections.isNotEmpty && !_firstBoxesLogged && _sessionStartClock != null) {
      _firstBoxesLogged = true;
      warningDiagnostic('session_start stage=first_boxes elapsed_ms=${_sessionStartClock!.elapsedMilliseconds} capture_age_ms=${DateTime.now().toUtc().difference(current.capturedAt).inMilliseconds}');
    }
    if (current != null) {
      final remaining = current.capturedAt.add(liveBoxHoldAge).difference(DateTime.now().toUtc());
      _observationExpiry = Timer(remaining.isNegative ? Duration.zero : remaining, () {
        if (mounted && identical(_latestObservation, current)) setState(() => _latestObservation = null);
      });
    }
    if (current != null) _rememberOcr(current.ocrLines);
    setState(() {
      _latestObservation = current;
    });
    if (_announceObjects && current != null) {
      unawaited(_announceNewEvidence(current));
    }
  }

  Future<void> _announceNewEvidence(LiveObservation observation) async {
    final now = DateTime.now().toUtc();
    final labels = _announcementDeduplicator.newLabels(
      observation.detections.map((detection) => detection.label),
      now,
    );
    final texts = _textAnnouncementDeduplicator.newLabels(
      observation.ocrLines.map((line) => line.text),
      now,
    );
    if (!mounted || !widget.isActive || !_announceObjects || (labels.isEmpty && texts.isEmpty)) {
      return;
    }
    // Don't interrupt an answer or a text reading that is still being spoken.
    if (_answerPlayback.isPlaying || _readTextInFlight || _describeInFlight || _alertAnnouncer.isAnnouncing) return;
    final l10n = AppLocalizations.of(context);
    final messages = <String>[
      if (labels.isNotEmpty)
        l10n.cameraAnnounceObjectsMessage(
          labels
              .map(
                (label) => _labelLocalizer.translate(
                  label,
                  Localizations.localeOf(context).languageCode,
                ),
              )
              .join(
                Localizations.localeOf(context).languageCode == 'ar'
                    ? '، '
                    : ', ',
              ),
        ),
      if (texts.isNotEmpty) l10n.cameraAnnounceTextMessage(texts.join(', ')),
    ];
    await _answerPlayback.speakText(
      messages.join('. '),
      languageCode: Localizations.localeOf(context).languageCode,
    );
  }

  /// Last finished OCR (a live frame's or Read text's), for Describe while recent.
  List<LiveOcrLine> _lastOcrLines = const [];
  DateTime? _lastOcrAt;

  void _rememberOcr(List<LiveOcrLine> lines) {
    if (lines.isEmpty) return;
    _lastOcrLines = lines;
    _lastOcrAt = DateTime.now();
  }

  List<LiveOcrLine> _recentOcrLines(DateTime now) {
    final at = _lastOcrAt;
    return at != null && now.difference(at) <= recentOcrMaxAge ? _lastOcrLines : const [];
  }

  void _showReadTextBoxes(List<LiveOcrLine> lines) {
    _rememberOcr(lines);
    _readTextBoxesExpiry?.cancel();
    setState(() {
      _readTextLines = lines;
      _readTextSourceSize = _latestObservation?.sourceSize ?? _readTextSourceSize;
    });
    if (lines.isEmpty) return;
    _readTextBoxesExpiry = Timer(liveBoxHoldAge, () {
      if (mounted) setState(() => _readTextLines = const []);
    });
  }

  Future<void> _readAllText() async {
    final owner = _ownerSession;
    if (owner == null || _readTextInFlight) return;
    setState(() => _readTextInFlight = true);
    // Queued warnings wait for the reading; vibration is not cancelled.
    await _warningSoundOutput.stop();
    try {
      final started = Stopwatch()..start();
      // The backend waits for busy OCR itself (bounded at 6 s), so one request
      // normally gives the final answer; at most one retry, never a loop.
      var reading = const LiveTextReading(lines: [], refreshed: false, reasonCode: 'ocr_busy');
      for (var attempt = 0; attempt < 2; attempt++) {
        final remaining = readTextPhoneBudget - started.elapsed;
        if (remaining <= const Duration(seconds: 1)) break;
        reading = await _sessionDataClient.readLatestText(owner).timeout(remaining,
            onTimeout: () => const LiveTextReading(lines: [], refreshed: false, reasonCode: 'ocr_busy'));
        if (!reading.isPending || reading.lines.isNotEmpty) break;
        if (!mounted || !identical(_ownerSession, owner)) return;
      }
      warningDiagnostic('read_text_ready elapsed_ms=${started.elapsedMilliseconds} pending=${reading.isPending} reason=${reading.reasonCode} lines=${reading.lines.length}');
      if (!mounted || !widget.isActive || !identical(_ownerSession, owner)) return;
      final lines = reading.lines
          .where(
            (line) => line.text.trim().length >= 2 && line.confidence >= 0.5,
          )
          .toList(growable: false);
      _showReadTextBoxes(lines);
      if (lines.isEmpty) {
        final l10n = AppLocalizations.of(context);
        await _answerPlayback.speakText(
          reading.isPending ? l10n.readTextPending : l10n.readTextNone,
          languageCode: Localizations.localeOf(context).languageCode,
        );
      } else {
        // Read the whole text as phrases: consecutive lines in the same
        // language are joined and spoken in one go (top-to-bottom order).
        final groups = <MapEntry<String, List<String>>>[];
        for (final line in lines) {
          final language =
              line.language?.toLowerCase().startsWith('ar') == true ||
                  RegExp(r'[\u0600-\u06ff]').hasMatch(line.text)
              ? 'ar'
              : 'en';
          if (groups.isNotEmpty && groups.last.key == language) {
            groups.last.value.add(line.text.trim());
          } else {
            groups.add(MapEntry(language, [line.text.trim()]));
          }
        }
        for (final group in groups) {
          if (!mounted || !widget.isActive || !identical(_ownerSession, owner)) return;
          await _answerPlayback.speakText(
            group.value.join(' '),
            languageCode: group.key,
          );
        }
      }
    } on Object {
      if (mounted && widget.isActive && identical(_ownerSession, owner)) {
        await _answerPlayback.speakText(
          Localizations.localeOf(context).languageCode == 'ar'
              ? 'لا أستطيع قراءة أي نص الآن.'
              : "I can't read any text right now.",
          languageCode: Localizations.localeOf(context).languageCode,
        );
      }
    } finally {
      if (mounted) setState(() => _readTextInFlight = false);
      _resumeQueuedWarnings();
    }
  }

  Future<void> _loadServerCapabilities() async {
    final request = ++_capabilitiesRequest;
    try {
      final caps = await _capabilitiesClient.fetch();
      if (!mounted || request != _capabilitiesRequest) return;
      setState(() {
        _capabilities = caps;
        _capabilitiesFailure = null;
        _serverMediaStreamingEnabled = caps.liveStreamingEnabled;
        _serverAlertsEnabled = caps.proactiveAlertsEnabled;
        if (!_canOfferLiveStreaming) {
          _streamingConsent = false;
        }
      });
      _permissions.setAvailability(
        liveStream: caps.liveStreamingEnabled,
        imageStorage: caps.imageStorageEnabled,
      );
      warningDiagnostic('capabilities alerts=${caps.proactiveAlertsEnabled} streaming=${caps.liveStreamingEnabled}');
      final owner = _ownerSession;
      if (owner != null && _phase == _CameraPhase.active && _streamingConsent) {
        _startAlertPolling(owner);
      }
    } on CapabilitiesException catch (error) {
      if (!mounted || request != _capabilitiesRequest) return;
      warningDiagnostic('capabilities_failed reason=${error.failure.name}');
      setState(() {
        _capabilities = null;
        _capabilitiesFailure = error.failure;
        _serverMediaStreamingEnabled = false;
        _serverAlertsEnabled = false;
        _streamingConsent = false;
      });
      _permissions.setAvailability(liveStream: false, imageStorage: false);
    } on Object {
      if (!mounted || request != _capabilitiesRequest) return;
      warningDiagnostic('capabilities_failed reason=unexpected_response');
      setState(() {
        _capabilities = null;
        _capabilitiesFailure = CapabilitiesFailure.unavailable;
        _serverMediaStreamingEnabled = false;
        _serverAlertsEnabled = false;
        _streamingConsent = false;
      });
      _permissions.setAvailability(liveStream: false, imageStorage: false);
    }
  }

  // Switching tabs keeps the session (B3: operator messages and History need
  // it while streaming). Backgrounding and screen lock still stop it below.

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    switch (state) {
      case AppLifecycleState.hidden:
      case AppLifecycleState.paused:
        if (_ownerSession != null && _streamingConsent) {
          _releaseWakeLock();
          unawaited(_liveKitPublisher.stop(preserveBinding: true));
        } else {
          unawaited(_stopPreview());
        }
      case AppLifecycleState.detached:
        unawaited(_stopPreview());
      case AppLifecycleState.inactive:
        break;
      case AppLifecycleState.resumed:
        if (_phase == _CameraPhase.active &&
            _ownerSession != null &&
            _streamingConsent &&
            !_liveKitPublisher.isConnected &&
            !_liveKitPublisher.isRecovering) {
          unawaited(_resumeStreamAfterBackground());
        }
    }
  }

  Future<void> _resumeStreamAfterBackground() async {
    final connected = await _liveKitPublisher.attemptReconnect();
    if (connected && mounted && _phase == _CameraPhase.active) {
      _holdWakeLock();
    }
  }

  Future<void> _startPreview() async {
    if (!_cameraConsent ||
        !widget.isActive ||
        _phase == _CameraPhase.starting) {
      return;
    }

    final operation = ++_operation;
    _sessionStartClock = Stopwatch()..start();
    _firstObservationLogged = false;
    _firstBoxesLogged = false;
    setState(() {
      _phase = _CameraPhase.starting;
      _sessionFailure = null;
      _retryAfter = null;
    });
    LocalCameraSession? candidate;
    OwnerSession? owner;

    try {
      final consent = SessionConsent(
        camera: _cameraConsent,
        microphone: _microphoneConsent,
        liveStream: _streamingConsent,
        imageStorage: _imageStorageConsent,
      );
      final createClock = Stopwatch()..start();
      owner = await _sessionGateway.create(consent);
      warningDiagnostic('session_start stage=create_session elapsed_ms=${createClock.elapsedMilliseconds}');
      if (!_isCurrent(operation)) {
        await _closeOwnerSession(owner);
        return;
      }
      _setOwnerSession(owner);
      _scheduleExpiry(owner);
      final streamViaLiveKit =
          _canOfferLiveStreaming && LiveKitPublishPlan.shouldStream(consent);
      if (streamViaLiveKit) {
        await _liveKitPublisher.start(
          sessionId: owner.sessionId,
          sessionBearer: owner.bearerCredential,
          consent: consent,
        );
      } else {
        candidate = await _gateway.createRearSession();
      }
      if (candidate != null) {
        if (!_isCurrent(operation)) {
          await candidate.dispose();
          return;
        }
        _session = candidate;
        await candidate.initialize();
        warningDiagnostic('session_start stage=local_camera_ready elapsed_ms=${_sessionStartClock!.elapsedMilliseconds}');
        if (!_isCurrent(operation)) {
          if (identical(_session, candidate)) {
            _session = null;
            await candidate.dispose();
          }
          return;
        }
      } else if (!_isCurrent(operation)) {
        await _liveKitPublisher.stop();
        return;
      }
      setState(() => _phase = _CameraPhase.active);
      warningDiagnostic('session_start stage=session_ready elapsed_ms=${_sessionStartClock!.elapsedMilliseconds}');
      _permissions.activeImageStorageHandler = _updateImageStorage;
      if (streamViaLiveKit) {
        _holdWakeLock();
        _detectionPoller.start(owner);
        _startAlertPolling(owner);
      }
    } on LiveKitConnectionException {
      await _disposeCandidateIfOwned(candidate);
      await _liveKitPublisher.stop();
      if (owner != null) await _closeOwnerSession(owner);
      if (_isCurrent(operation)) {
        setState(() {
          _setOwnerSession(null);
          _phase = _CameraPhase.streamConnectError;
        });
      }
    } on LiveKitTokenException catch (error) {
      await _disposeCandidateIfOwned(candidate);
      await _liveKitPublisher.stop();
      if (owner != null) await _closeOwnerSession(owner);
      if (_isCurrent(operation)) {
        setState(() {
          _setOwnerSession(null);
          _sessionFailure = _mapLiveKitTokenFailure(error.failure);
          _retryAfter = error.retryAfter;
          _phase = _CameraPhase.sessionError;
        });
      }
    } on SessionException catch (error) {
      await _disposeCandidateIfOwned(candidate);
      if (owner != null) await _closeOwnerSession(owner);
      if (_isCurrent(operation)) {
        setState(() {
          _setOwnerSession(null);
          _sessionFailure = error.failure;
          _retryAfter = error.retryAfter;
          _phase = _CameraPhase.sessionError;
        });
      }
    } on LocalCameraException catch (error) {
      await _disposeCandidateIfOwned(candidate);
      if (owner != null) await _closeOwnerSession(owner);
      if (_isCurrent(operation)) {
        setState(() {
          _setOwnerSession(null);
          _phase = switch (error.failure) {
            LocalCameraFailure.denied => _CameraPhase.denied,
            LocalCameraFailure.restricted => _CameraPhase.restricted,
            LocalCameraFailure.unavailable => _CameraPhase.unavailable,
            LocalCameraFailure.unknown => _CameraPhase.error,
          };
        });
      }
    } on Object {
      await _disposeCandidateIfOwned(candidate);
      await _liveKitPublisher.stop();
      if (owner != null) await _closeOwnerSession(owner);
      if (_isCurrent(operation)) {
        setState(() {
          _setOwnerSession(null);
          _phase = _CameraPhase.error;
        });
      }
    }
  }

  void _startAlertPolling(OwnerSession owner) {
    if (!_serverAlertsEnabled) {
      warningDiagnostic('poll_not_started capability_disabled');
      return;
    }
    if (_alertPollingOwnerId == owner.sessionId) return;
    _alertPollingOwnerId = owner.sessionId;
    // A pending preferences PUT must never postpone the first warning GET.
    _alertPoller.start(owner);
    unawaited(_sessionDataClient.setProactiveAlertsEnabled(owner, _preferences.automaticWarnings)
      .then((_) => warningDiagnostic('preferences_synced enabled=${_preferences.automaticWarnings}'))
      .catchError((Object error) => warningDiagnostic('preferences_failed ${error.runtimeType}')));
  }

  bool _isCurrent(int operation) => mounted && operation == _operation;

  void _holdWakeLock() {
    if (_wakeLockHeld) return;
    _wakeLockHeld = true;
    unawaited(_wakeLock.enable());
  }

  void _releaseWakeLock() {
    if (!_wakeLockHeld) return;
    _wakeLockHeld = false;
    unawaited(_wakeLock.disable());
  }

  Future<void> _disposeCandidateIfOwned(LocalCameraSession? candidate) async {
    if (candidate != null && identical(_session, candidate)) {
      _session = null;
      await candidate.dispose();
    }
  }

  /// Applies image-storage consent to the running session (from Settings).
  Future<void> _updateImageStorage(bool value) async {
    final owner = _ownerSession;
    if (owner == null || _permissions.imageStorageUpdating) return;
    _permissions.setImageStorageUpdating(true);
    try {
      final updated = await _sessionGateway.replaceConsent(
        owner,
        owner.consent.copyWith(imageStorage: value),
      );
      if (!mounted || !identical(_ownerSession, owner)) return;
      setState(() {
        _setOwnerSession(updated);
        _imageStorageConsent = value;
      });
      _permissions.setImageStorage(
        value,
        status: value ? ImageStorageStatus.none : ImageStorageStatus.revoked,
      );
    } on Object {
      if (mounted && identical(_ownerSession, owner)) {
        _permissions.setImageStorageStatus(ImageStorageStatus.failed);
      }
    } finally {
      _permissions.setImageStorageUpdating(false);
    }
  }

  /// Start: the first time, the permission sheet asks for each permission;
  /// afterwards the remembered choices are used (editable in Settings).
  Future<void> _onStartPressed() async {
    if (_phase == _CameraPhase.starting || _startRequestInFlight) return;
    _startRequestInFlight = true;
    try {
      assistTick(_preferences.easyMode);
      if (_capabilities == null || _capabilitiesFailure != null) {
        await _loadServerCapabilities();
        if (!mounted || !widget.isActive) return;
      }
      if (!_permissions.confirmed) {
        final started = await showConsentSheet(context, permissions: _permissions);
        if (!started || !mounted) return;
      }
      setState(() {
        _cameraConsent = true;
        _microphoneConsent = _permissions.microphone;
        _streamingConsent = _permissions.liveStream && _canOfferLiveStreaming;
        _imageStorageConsent = _permissions.imageStorage && _capabilities?.imageStorageEnabled == true;
      });
      await _startPreview();
    } finally {
      _startRequestInFlight = false;
    }
  }

  bool get _speakEverything =>
      _preferences.speakAnswers || _preferences.easyMode;

  void _showAnswer(_AnswerView answer) {
    if (!mounted) return;
    _answerExpiry?.cancel();
    setState(() => _answer = answer);
    // With TalkBack on, the card stays until it is closed: an automatic
    // timeout would remove it while it is still being read.
    if (!MediaQuery.of(context).accessibleNavigation) {
      _answerExpiry = Timer(kAnswerCardDuration, () {
        if (mounted && identical(_answer, answer)) _hideAnswer();
      });
    }
  }

  void _hideAnswer() {
    _answerExpiry?.cancel();
    if (mounted) setState(() => _answer = null);
  }

  Future<void> _repeatAnswer() async {
    final answer = _answer;
    if (answer == null) return;
    _showAnswer(answer); // restart the timer while it is spoken again
    await _answerPlayback.stop();
    await _answerPlayback.speakText(
      answer.answer,
      languageCode: answer.language,
    );
  }

  /// Describe: one full description of the newest frame from the stream.
  Future<void> _describe() async {
    final owner = _ownerSession;
    if (owner == null || _describeInFlight) return;
    final uiLanguage = Localizations.localeOf(context).languageCode;
    final l10n = AppLocalizations.of(context);
    if (!_liveKitPublisher.isConnected) {
      _showAnswer(
        _AnswerView(
          question: l10n.describeTitle,
          answer: l10n.describeNeedsStream,
          language: uiLanguage,
        ),
      );
      if (_speakEverything) {
        await _answerPlayback.speakText(
          l10n.describeNeedsStream,
          languageCode: uiLanguage,
        );
      }
      return;
    }
    final language = _answerLanguageCode(context);
    final answerL10n = lookupAppLocalizations(Locale(language));
    setState(() => _describeInFlight = true);
    // Queued warnings wait for the description; vibration is not cancelled.
    await _warningSoundOutput.stop();
    await _answerPlayback.stop();
    try {
      final started = Stopwatch()..start();
      final text = await _describer.describe(
        owner,
        l10n: answerL10n,
        language: language,
        observationNow: () => _latestObservation,
        labelText: (label) => _labelLocalizer.translate(label, language),
        recentOcrLines: _recentOcrLines(DateTime.now()),
      );
      warningDiagnostic('describe_ready elapsed_ms=${started.elapsedMilliseconds} has_answer=${text != null}');
      if (!mounted || !identical(_ownerSession, owner)) return;
      final shown = text ?? l10n.describeFailed;
      final shownLanguage = text == null ? uiLanguage : language;
      _showAnswer(
        _AnswerView(
          question: l10n.describeTitle,
          answer: shown,
          language: shownLanguage,
        ),
      );
      if (_speakEverything && widget.isActive) {
        await _answerPlayback.speakText(shown, languageCode: shownLanguage);
      }
    } finally {
      if (mounted) setState(() => _describeInFlight = false);
      _resumeQueuedWarnings();
    }
  }

  Future<void> _stopPreview() async {
    final (session, owner) = _detachSessions();
    if (mounted) {
      setState(() {});
    }
    await session?.dispose();
    await _liveKitPublisher.stop();
    if (owner != null) await _closeOwnerSession(owner);
  }

  Future<void> _startAgainAfterStreamFailure() async {
    final camera = _cameraConsent;
    final microphone = _microphoneConsent;
    final streaming = _streamingConsent;
    final imageStorage = _imageStorageConsent;
    await _stopPreview();
    if (!mounted) return;
    setState(() {
      _cameraConsent = camera;
      _microphoneConsent = microphone;
      _streamingConsent = streaming;
      _imageStorageConsent = imageStorage;
    });
    await _startPreview();
  }

  (LocalCameraSession?, OwnerSession?) _detachSessions() {
    _operation += 1;
    _detectionPoller.stop(clear: false);
    _alertAnnouncer.cancel();
    _warningHaptics.cancel();
    unawaited(_warningSoundOutput.stop());
    _alertPoller.stop();
    _warningQueueTimer?.cancel();
    _warningQueueTimer = null;
    _alertPollingOwnerId = null;
    _latestObservation = null;
    _observationExpiry?.cancel();
    _readTextBoxesExpiry?.cancel();
    _readTextLines = const [];
    _lastOcrLines = const [];
    _lastOcrAt = null;
    _latestAlert = null;
    _alertBannerExpiry?.cancel();
    _answerExpiry?.cancel();
    _answer = null;
    _describeInFlight = false;
    if (_permissions.activeImageStorageHandler == _updateImageStorage) {
      _permissions.activeImageStorageHandler = null;
    }
    _announcementDeduplicator.clear();
    _textAnnouncementDeduplicator.clear();
    unawaited(_answerPlayback.stop());
    unawaited(_voice.onSessionEnded());
    _releaseWakeLock();
    _expiryTimer?.cancel();
    _expiryTimer = null;
    final session = _session;
    final owner = _ownerSession;
    _session = null;
    _setOwnerSession(null);
    _imageStorageConsent = false;
    _cameraConsent = false;
    _microphoneConsent = false;
    _streamingConsent = false;
    _sessionFailure = null;
    _retryAfter = null;
    _shareInFlight = false;
    _shareFailure = null;
    _phase = _CameraPhase.consent;
    return (session, owner);
  }

  Future<void> _shareWithDashboard() async {
    final owner = _ownerSession;
    if (owner == null || _shareInFlight) return;
    final operation = _operation;
    setState(() {
      _shareInFlight = true;
      _shareFailure = null;
    });
    try {
      final grant = await _viewerGrantClient.createViewerGrant(owner);
      // The session may have stopped or changed while the request was open.
      if (!mounted ||
          operation != _operation ||
          !identical(_ownerSession, owner)) {
        return;
      }
      setState(() => _shareInFlight = false);
      await showViewerGrantDialog(context, grant);
    } on SessionDataException catch (error) {
      if (!mounted || operation != _operation) return;
      setState(() {
        _shareInFlight = false;
        _shareFailure = error;
      });
    }
  }

  String _shareErrorMessage(AppLocalizations l10n, SessionDataException error) {
    return switch (error.failure) {
      SessionDataFailure.viewerGrantLimit => l10n.shareErrorLimit,
      SessionDataFailure.unauthorized => l10n.shareErrorExpired,
      SessionDataFailure.forbidden ||
      SessionDataFailure.notFound => l10n.shareErrorForbidden,
      SessionDataFailure.rateLimited =>
        error.retryAfter == null
            ? l10n.shareErrorRateLimited
            : l10n.sessionRateLimitedSeconds(error.retryAfter!.inSeconds),
      SessionDataFailure.notConfigured => l10n.sessionNotConfigured,
      SessionDataFailure.unavailable => l10n.shareErrorUnavailable,
      _ => l10n.sessionInvalidResponse,
    };
  }

  void _scheduleExpiry(OwnerSession owner) {
    _expiryTimer?.cancel();
    final remaining = owner.expiresAt.difference(DateTime.now().toUtc());
    _expiryTimer = Timer(
      remaining.isNegative ? Duration.zero : remaining,
      () => unawaited(_handleSessionExpiry()),
    );
  }

  Future<void> _handleSessionExpiry() async {
    final (session, _) = _detachSessions();
    if (mounted) {
      setState(() {
        _sessionFailure = SessionFailure.unauthorized;
        _phase = _CameraPhase.sessionError;
      });
    }
    await session?.dispose();
  }

  Future<void> _closeOwnerSession(OwnerSession owner) async {
    // The local camera has already stopped and the in-memory credential is
    // dropped before this runs, so a failing server never keeps the camera on.
    // Ending is attempted even if the consent withdrawal fails (e.g. a flaky
    // network): ending revokes every credential server-side.
    var current = owner;
    try {
      current = await _sessionGateway.replaceConsent(
        owner,
        const SessionConsent.none(),
      );
    } on SessionException {
      // Fall through to end().
    }
    try {
      await _sessionGateway.end(current);
    } on SessionException {
      // Unreachable/expired: the server-side TTL ends the session anyway.
    }
  }

  bool _voiceRecordEnabled(OwnerSession owner) {
    final capabilities = _capabilities;
    return owner.consent.microphone &&
        capabilities != null &&
        capabilities.canAskByVoice &&
        capabilities.hasVoiceAnswerProvider;
  }

  String _answerLanguageCode(BuildContext context) {
    final locale = Localizations.localeOf(context).languageCode;
    final capabilities = _capabilities;
    if (capabilities == null) return 'en';
    return AnswerLanguageGuard(capabilities).canRequestAnswersIn(locale)
        ? locale
        : 'en';
  }

  String? _voiceConfigurationError(AppLocalizations l10n) {
    if (_capabilitiesFailure != null) {
      return switch (_capabilitiesFailure!) {
        CapabilitiesFailure.notConfigured =>
          l10n.settingsConnectionNotConfigured,
        CapabilitiesFailure.unavailable => l10n.settingsConnectionUnavailable,
        CapabilitiesFailure.invalidResponse => l10n.settingsConnectionInvalid,
      };
    }
    final capabilities = _capabilities;
    if (capabilities == null) return null;
    if (!capabilities.voiceQuestionsEnabled) {
      return l10n.voiceQuestionsNotEnabled;
    }
    switch (capabilities.speechToText) {
      case ComponentAvailability.notConfigured:
        return l10n.voiceSpeechRecognitionNotConfigured;
      case ComponentAvailability.unavailable:
        return l10n.voiceSpeechRecognitionUnavailable(
          capabilities.speechToTextReason ?? 'runtime_failed',
        );
      case ComponentAvailability.ready:
      case ComponentAvailability.notLoaded:
        break;
    }
    if (!capabilities.hasVoiceAnswerProvider) {
      return l10n.voiceAnswerModelNotConfigured;
    }
    return null;
  }

  @override
  void dispose() {
    _alertBannerExpiry?.cancel();
    _warningQueueTimer?.cancel();
    _observationExpiry?.cancel();
    _readTextBoxesExpiry?.cancel();
    _answerExpiry?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _preferences.removeListener(_handlePreferencesChanged);
    _liveKitPublisher.phaseNotifier.removeListener(
      _handlePublisherPhaseChanged,
    );
    _liveKitPublisher.operatorInboxMessage.removeListener(_handleOperatorMessage);
    final (session, owner) = _detachSessions();
    if (session != null) unawaited(session.dispose());
    unawaited(_liveKitPublisher.stop());
    if (owner != null) unawaited(_closeOwnerSession(owner));
    if (_ownsAnswerPlayback && _answerPlayback is AnswerPlayback) {
      unawaited(_answerPlayback.dispose());
    }
    if (_ownsVoiceController) unawaited(_voice.dispose());
    unawaited(_warningSoundOutput.dispose());
    if (_ownsPreferences) _preferences.dispose();
    if (_ownsPermissions) _permissions.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_phase == _CameraPhase.active &&
        (_session != null || _ownerSession != null)) {
      return _buildActive(context);
    }
    return _buildStartScreen(context);
  }

  // ---------------------------------------------------------------------------
  // Start screen: one line of explanation and one large Start button.
  // ---------------------------------------------------------------------------

  Widget _buildStartScreen(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final easy = _preferences.easyMode;
    final starting = _phase == _CameraPhase.starting;
    final size = MediaQuery.sizeOf(context);
    final landscape = size.width > size.height;
    final errorMessage = switch (_phase) {
      _CameraPhase.denied => l10n.cameraPermissionDenied,
      _CameraPhase.restricted => l10n.cameraPermissionRestricted,
      _CameraPhase.unavailable => l10n.cameraUnavailable,
      _CameraPhase.sessionError => _sessionErrorMessage(l10n),
      _CameraPhase.streamConnectError => l10n.cameraStreamConnectError,
      _CameraPhase.error => l10n.cameraStartError,
      _ => null,
    };

    final intro = <Widget>[
      Center(child: AppLogo(width: landscape ? 88 : 112)),
      const SizedBox(height: AppSpace.m),
      Semantics(
        header: true,
        child: Text(
          l10n.appName,
          key: const Key('assist-title'),
          textAlign: TextAlign.center,
          style: theme.textTheme.headlineMedium,
        ),
      ),
      const SizedBox(height: AppSpace.s),
      Text(
        l10n.startLine,
        textAlign: TextAlign.center,
        style: theme.textTheme.bodyLarge?.copyWith(
          color: theme.colorScheme.onSurfaceVariant,
        ),
      ),
      if (errorMessage != null) ...[
        const SizedBox(height: AppSpace.l),
        Semantics(
          liveRegion: true,
          child: _StatusMessage(
            icon: Icons.info_outline,
            title: _phase == _CameraPhase.streamConnectError
                ? l10n.cameraStreamConnectErrorTitle
                : l10n.cameraCouldNotStart,
            body: errorMessage,
          ),
        ),
      ],
      const SizedBox(height: AppSpace.m),
    ];
    final actions = <Widget>[
      WithHint(
        hint: l10n.assistStartHint,
        child: FilledButton.icon(
          key: const Key('camera-start'),
          style: FilledButton.styleFrom(
            minimumSize: Size.fromHeight(easy ? 96 : 72),
            textStyle:
                (easy ? theme.textTheme.headlineSmall : theme.textTheme.titleLarge)
                    ?.copyWith(fontWeight: FontWeight.w800),
          ),
          onPressed: starting ? null : _onStartPressed,
          icon: starting
              ? const SizedBox.square(
                  dimension: 24,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : Icon(Icons.play_arrow_rounded, size: easy ? 40 : 32),
          label: Text(
            starting ? l10n.cameraStartingPreview : l10n.assistStart,
          ),
        ),
      ),
      const SizedBox(height: AppSpace.m),
      Card(
        child: SwitchListTile(
          key: const Key('start-easy-mode'),
          value: easy,
          onChanged: (value) {
            assistTick(true);
            _preferences.setEasyMode(value);
          },
          title: Text(l10n.easyModeTitle),
          subtitle: Text(
            l10n.startEasyModeHint,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(kCardRadius),
          ),
        ),
      ),
    ];

    Widget centered(List<Widget> children) => LayoutBuilder(
      builder: (context, constraints) => SingleChildScrollView(
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: constraints.maxHeight),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: children,
          ),
        ),
      ),
    );

    // Help sits at the top end with the same margin as the camera's top bar.
    // Portrait: logo and text scroll, Start and Easy mode stay pinned below.
    // Landscape: logo and text on one side, Start and Easy mode on the other,
    // so nothing overlaps at any text size.
    return SafeArea(
      key: const Key('assist-start-screen'),
      bottom: false,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(
              AppSpace.m, AppSpace.s, AppSpace.m, 0),
            child: Align(
              alignment: AlignmentDirectional.centerEnd,
              child: _helpButton(l10n, onCamera: false),
            ),
          ),
          Expanded(
            child: Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(
                AppSpace.l, 0, AppSpace.l, AppSpace.m),
              child: landscape
                  ? Row(
                      key: const Key('assist-start-landscape'),
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Expanded(child: centered(intro)),
                        const SizedBox(width: AppSpace.l),
                        Expanded(child: centered(actions)),
                      ],
                    )
                  : Center(
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 520),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Expanded(child: centered(intro)),
                            ...actions,
                          ],
                        ),
                      ),
                    ),
            ),
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------------------
  // Active session: the camera fills the screen, controls float on it.
  // ---------------------------------------------------------------------------

  Widget _buildActive(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final session = _session;
    final streaming = _liveKitPublisher.isConnected;
    final observation = _latestObservation;
    final readTextLines = _readTextLines;
    final size = MediaQuery.sizeOf(context);
    final landscape = size.width > size.height;
    final answer = _answer;

    final bottomInfo = answer != null
        ? _buildAnswerCard(l10n, answer)
        : streaming && _detectedSummary.isNotEmpty
        ? Align(
            alignment: AlignmentDirectional.bottomStart,
            child: _DetectedObjectsChip(
              text: l10n.cameraDetectedObjects(_detectedSummary.join(' · ')),
            ),
          )
        : null;
    final controls = _buildControls(context, l10n, size);

    return ColoredBox(
      color: Colors.black,
      child: Stack(
        fit: StackFit.expand,
        children: [
          KeyedSubtree(
            key: const Key('camera-viewfinder'),
            child: Semantics(
              label: l10n.cameraPreviewSemantics,
              image: true,
              child: ColoredBox(
                color: Colors.black,
                child: _buildViewfinderChild(session, streaming),
              ),
            ),
          ),
          if (streaming && (observation != null || readTextLines.isNotEmpty) && _preferences.showBoxes)
            DetectionOverlay(
              detections: observation?.detections ?? const [],
              // Yellow text boxes: the live frame's text, or what Read text just read.
              ocrLines: observation?.ocrLines.isNotEmpty == true ? observation!.ocrLines : readTextLines,
              sourceSize: observation?.sourceSize ?? _readTextSourceSize,
              labelTranslations: _labelLocalizer.arabicLabels,
              languageCode: Localizations.localeOf(context).languageCode,
              safePadding: MediaQuery.paddingOf(context),
              warnLargeObjects:
                  _serverAlertsEnabled &&
                  _preferences.automaticWarnings &&
                  observation != null &&
                  freshWarningObservation(observation, DateTime.now()),
            ),
          if (landscape)
            // Landscape: the top bar spans the width (⋮ and ? at the top end);
            // notices and the answer sit on the start side; the controls panel
            // sits on the end side below the top bar and scrolls if needed.
            Positioned.fill(
              child: SafeArea(
                child: Padding(
                  padding: const EdgeInsetsDirectional.fromSTEB(
                    AppSpace.m, AppSpace.s, AppSpace.m, AppSpace.m),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      _buildTopBar(l10n),
                      const SizedBox(height: AppSpace.s),
                      Expanded(
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  Expanded(
                                    child: SingleChildScrollView(
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.stretch,
                                        mainAxisSize: MainAxisSize.min,
                                        children: _buildNotices(context, l10n),
                                      ),
                                    ),
                                  ),
                                  if (bottomInfo != null) ...[
                                    const SizedBox(height: AppSpace.s),
                                    bottomInfo,
                                  ],
                                ],
                              ),
                            ),
                            const SizedBox(width: AppSpace.m),
                            SizedBox(
                              width: (size.width * 0.42).clamp(260.0, 360.0),
                              child: Align(
                                alignment: Alignment.bottomCenter,
                                child: SingleChildScrollView(child: controls),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            )
          else ...[
            // Top: status chip, help, warning banner and short notices.
            Positioned(
              top: 0,
              left: 0,
              right: 0,
              child: SafeArea(
                bottom: false,
                child: Padding(
                  padding: const EdgeInsetsDirectional.fromSTEB(
                    AppSpace.m,
                    AppSpace.s,
                    AppSpace.m,
                    0,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: _buildTopArea(context, l10n),
                  ),
                ),
              ),
            ),
            // Bottom: answer card and the floating control bar.
            Positioned(
              left: 0,
              right: 0,
              bottom: 0,
              child: SafeArea(
                top: false,
                child: Padding(
                  padding: const EdgeInsetsDirectional.all(AppSpace.m),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (bottomInfo != null) ...[
                        bottomInfo,
                        const SizedBox(height: AppSpace.s),
                      ],
                      controls,
                    ],
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// Status chip at the start; ⋮ and ? at the end, with the same margin on
  /// both sides and vertically centred. Labelled Easy mode buttons wrap onto a
  /// second line at the end instead of drifting to the middle.
  Widget _buildTopBar(AppLocalizations l10n) {
    final owner = _ownerSession;
    return Row(
      key: const Key('assist-top-bar'),
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        Flexible(
          flex: 2,
          child: Align(
            alignment: AlignmentDirectional.centerStart,
            child: _buildStatusChip(l10n),
          ),
        ),
        const SizedBox(width: AppSpace.s),
        Flexible(
          flex: 3,
          child: Align(
            alignment: AlignmentDirectional.centerEnd,
            child: Wrap(
              alignment: WrapAlignment.end,
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: AppSpace.s,
              runSpacing: AppSpace.s,
              children: [
                if (owner != null) _shareMenu(l10n),
                _helpButton(l10n, onCamera: true),
              ],
            ),
          ),
        ),
      ],
    );
  }

  List<Widget> _buildTopArea(BuildContext context, AppLocalizations l10n) =>
      [_buildTopBar(l10n), ..._buildNotices(context, l10n)];

  List<Widget> _buildNotices(BuildContext context, AppLocalizations l10n) {
    final streaming = _liveKitPublisher.isConnected;
    final owner = _ownerSession;
    final voiceStatus = owner == null
        ? null
        : voiceStatusText(
            l10n,
            _voice.state.phase,
            _voice.state.detail,
            includeIdle: false,
          );
    final configurationError = owner == null
        ? null
        : _voiceConfigurationError(l10n);
    return [
      if (_latestAlert case final alert?) ...[
        const SizedBox(height: AppSpace.s),
        ProactiveAlertBanner(alert: alert),
      ],
      if (_liveKitPublisher.phase == LiveKitPublisherPhase.error) ...[
        const SizedBox(height: AppSpace.s),
        OverlayNotice(
          icon: Icons.cloud_off_outlined,
          text: l10n.connectionLiveStreamError,
          action: FilledButton.icon(
            key: const Key('camera-stream-start-again'),
            onPressed: withEasyTick(_startAgainAfterStreamFailure),
            icon: const Icon(Icons.refresh),
            label: Text(l10n.cameraStartAgain),
          ),
        ),
      ],
      ValueListenableBuilder<OperatorMessage?>(
        valueListenable: _liveKitPublisher.operatorInboxMessage,
        builder: (context, message, _) {
          if (message == null || !streaming) return const SizedBox.shrink();
          return Padding(
            padding: const EdgeInsetsDirectional.only(top: AppSpace.s),
            child: OverlayNotice(
              key: const Key('camera-operator-message'),
              icon: Icons.chat_bubble_outline,
              title: l10n.cameraOperatorMessageTitle,
              text: message.text,
            ),
          );
        },
      ),
      if (_shareFailure case final failure?) ...[
        const SizedBox(height: AppSpace.s),
        OverlayNotice(
          key: const Key('camera-share-error'),
          icon: Icons.info_outline,
          title: l10n.shareErrorTitle,
          text: _shareErrorMessage(l10n, failure),
        ),
      ],
      if (configurationError != null) ...[
        const SizedBox(height: AppSpace.s),
        OverlayNotice(
          key: const Key('voice-configuration-error'),
          icon: Icons.mic_off_outlined,
          text: configurationError,
        ),
      ] else if (voiceStatus != null) ...[
        const SizedBox(height: AppSpace.s),
        OverlayNotice(
          key: const Key('voice-status'),
          icon: Icons.mic_none_outlined,
          text: voiceStatus,
        ),
      ],
    ];
  }

  Widget _buildStatusChip(AppLocalizations l10n) {
    final colors = Theme.of(context).colorScheme;
    if (_liveKitPublisher.isConnected) {
      return StatusChip(
        key: const Key('camera-live-indicator'),
        text: l10n.cameraLiveStreamActive,
        semanticLabel: l10n.cameraLiveStreamActiveTitle,
        icon: Icons.sensors,
        dotColor: AppColors.accent,
      );
    }
    if (_session != null) {
      return StatusChip(
        key: const Key('camera-local-indicator'),
        text: l10n.cameraPreviewActiveTitle,
        semanticLabel: l10n.cameraPreviewActiveTitle,
        icon: Icons.visibility_outlined,
        dotColor: Colors.white,
      );
    }
    if (_liveKitPublisher.phase == LiveKitPublisherPhase.error) {
      return StatusChip(
        key: const Key('camera-stream-disconnected'),
        text: l10n.statusNotConnected,
        semanticLabel: l10n.connectionLiveStreamError,
        icon: Icons.cloud_off_outlined,
        dotColor: colors.error,
      );
    }
    return StatusChip(
      key: const Key('camera-stream-reconnecting'),
      text: l10n.statusConnecting,
      semanticLabel: l10n.statusConnecting,
      icon: Icons.sync,
      dotColor: Colors.amber,
    );
  }

  Widget _helpButton(AppLocalizations l10n, {required bool onCamera}) {
    final easy = _preferences.easyMode;
    final foreground = onCamera
        ? Colors.white
        : Theme.of(context).colorScheme.primary;
    void open() {
      assistTick(easy);
      widget.onOpenHelp?.call();
    }

    final style = TextButton.styleFrom(
      minimumSize: const Size.square(kMinTouchTarget),
      foregroundColor: foreground,
      // A filled background on both screens, so the visible edge of the
      // button is the margin (an icon-only button looked inset by 12 px).
      backgroundColor: onCamera
          ? kOverlayScrim
          : Theme.of(context).colorScheme.surfaceContainerHighest,
      shape: const StadiumBorder(),
    );
    return WithHint(
      hint: l10n.helpButtonHint,
      child: easy
          ? TextButton.icon(
              key: const Key('assist-help'),
              style: style,
              onPressed: open,
              icon: const Icon(Icons.help_outline),
              label: Text(l10n.helpButton, maxLines: 1, overflow: TextOverflow.ellipsis),
            )
          : IconButton(
              key: const Key('assist-help'),
              style: style,
              onPressed: open,
              tooltip: l10n.helpButton,
              icon: const Icon(Icons.help_outline),
            ),
    );
  }

  Widget _shareMenu(AppLocalizations l10n) {
    final easy = _preferences.easyMode;
    return PopupMenuButton<String>(
      key: const Key('camera-menu'),
      tooltip: l10n.assistMoreOptions,
      padding: EdgeInsets.zero,
      style: IconButton.styleFrom(
        minimumSize: const Size.square(kMinTouchTarget),
        backgroundColor: kOverlayScrim,
      ),
      icon: easy ? null : const Icon(Icons.more_vert, color: Colors.white),
      onOpened: easyTick,
      onSelected: (value) {
        easyTick();
        if (value == 'share') unawaited(_shareWithDashboard());
      },
      itemBuilder: (context) => [
        PopupMenuItem(
          key: const Key('camera-share-dashboard'),
          value: 'share',
          enabled: !_shareInFlight,
          child: Text(l10n.shareDashboardButton),
        ),
      ],
      child: easy
          ? Container(
              constraints: const BoxConstraints(minHeight: kMinTouchTarget),
              padding: const EdgeInsetsDirectional.symmetric(
                horizontal: AppSpace.m,
              ),
              decoration: const ShapeDecoration(
                color: kOverlayScrim,
                shape: StadiumBorder(),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.qr_code_2, color: Colors.white),
                  const SizedBox(width: AppSpace.s),
                  Flexible(
                    child: Text(
                      l10n.assistMoreOptions,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(color: Colors.white),
                    ),
                  ),
                ],
              ),
            )
          : null,
    );
  }

  Widget _buildAnswerCard(AppLocalizations l10n, _AnswerView answer) {
    final playbackError = answer.fromVoice
        ? voicePlaybackErrorText(l10n, _voice.state.playbackError)
        : null;
    return Dismissible(
      key: ObjectKey(answer),
      direction: DismissDirection.down,
      onDismissed: (_) => _hideAnswer(),
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.sizeOf(context).height * 0.4,
        ),
        child: SingleChildScrollView(
          child: AnswerCard(
            key: const Key('assist-answer-card'),
            question: answer.question,
            questionDirection: _directionFor(answer.questionLanguage),
            answer: answer.answer,
            answerDirection: _directionFor(answer.language),
            error: playbackError,
            easy: _preferences.easyMode,
            onRepeat: () => unawaited(_repeatAnswer()),
            onClose: _hideAnswer,
          ),
        ),
      ),
    );
  }

  Widget _buildControls(BuildContext context, AppLocalizations l10n, Size size) {
    final easy = _preferences.easyMode;
    final owner = _ownerSession;
    final theme = Theme.of(context);
    final stackActions = easy && MediaQuery.textScalerOf(context).scale(10) / 10 >= 1.3;
    final landscape = size.width > size.height;

    final readText = AssistActionButton(
      key: const Key('camera-read-text'),
      icon: Icons.chrome_reader_mode_outlined,
      label: l10n.cameraReadText,
      hint: l10n.cameraReadTextHint,
      busy: _readTextInFlight,
      easy: easy,
      onPressed: owner == null || _readTextInFlight
          ? null
          : () => unawaited(_readAllText()),
    );
    final describe = AssistActionButton(
      key: const Key('camera-describe'),
      icon: Icons.image_search_outlined,
      label: _describeInFlight ? l10n.describeWorking : l10n.describeButton,
      semanticLabel: l10n.describeButton,
      hint: l10n.describeHint,
      busy: _describeInFlight,
      easy: easy,
      onPressed: owner == null || _describeInFlight
          ? null
          : () => unawaited(_describe()),
    );
    final ask = owner == null
        ? const SizedBox.shrink()
        : AskButton(
            session: owner,
            controller: _voice,
            sttLanguageCode: Localizations.localeOf(context).languageCode,
            answerLanguageCode: _answerLanguageCode(context),
            speakAnswers: _speakEverything,
            recordEnabled: _voiceRecordEnabled(owner),
            easy: easy,
            compactLabel: size.width > size.height,
            easyHeight: size.width > size.height
                ? (size.height * 0.36).clamp(140.0, 180.0)
                : (size.height * 0.26).clamp(140.0, 260.0),
          );
    final stop = WithHint(
      hint: l10n.assistStopHint,
      child: FilledButton.icon(
        key: const Key('camera-stop'),
        style: FilledButton.styleFrom(
          minimumSize: Size.fromHeight(easy ? 64 : kMinTouchTarget),
          backgroundColor: theme.colorScheme.error,
          foregroundColor: theme.colorScheme.onError,
          textStyle: (easy ? theme.textTheme.titleLarge : theme.textTheme.titleMedium)
              ?.copyWith(fontWeight: FontWeight.w800),
        ),
        onPressed: () {
          assistTick(easy);
          unawaited(_stopPreview());
        },
        icon: const Icon(Icons.stop_circle_outlined),
        label: Text(l10n.assistStop),
      ),
    );

    return DecoratedBox(
      key: const Key('assist-controls'),
      decoration: BoxDecoration(
        color: kOverlayScrim,
        borderRadius: BorderRadius.circular(28),
      ),
      child: Padding(
        padding: const EdgeInsetsDirectional.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: easy && landscape && !stackActions
              // Landscape: the huge Ask beside one column of Read text,
              // Describe and Stop, so everything fits below the top bar.
              // (Large text uses the single column below, which scrolls.)
              ? [
                  IntrinsicHeight(
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Expanded(child: ask),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              readText,
                              const SizedBox(height: 12),
                              describe,
                              const SizedBox(height: 12),
                              stop,
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                ]
              : easy
              ? [
                  ask,
                  const SizedBox(height: 12),
                  // Large text: one clean column, so labels are never cut.
                  if (stackActions) ...[
                    readText,
                    const SizedBox(height: 12),
                    describe,
                  ] else
                    // Equal heights, so the two buttons line up as one row.
                    IntrinsicHeight(
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Expanded(child: readText),
                          const SizedBox(width: 12),
                          Expanded(child: describe),
                        ],
                      ),
                    ),
                  const SizedBox(height: 12),
                  stop,
                ]
              : [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      Expanded(child: readText),
                      const SizedBox(width: 12),
                      ask,
                      const SizedBox(width: 12),
                      Expanded(child: describe),
                    ],
                  ),
                  const SizedBox(height: 12),
                  stop,
                ],
        ),
      ),
    );
  }

  List<String> get _objectNames {
    final names = <String>[];
    final seen = <String>{};
    for (final detection
        in _latestObservation?.detections ?? const <LiveDetection>[]) {
      final label = _labelLocalizer.translate(
        detection.label,
        Localizations.localeOf(context).languageCode,
      );
      if (label.isNotEmpty && seen.add(label.toLowerCase())) names.add(label);
    }
    return names;
  }

  List<String> get _detectedSummary {
    final values = <String>[..._objectNames];
    final seen = values.map((value) => value.toLowerCase()).toSet();
    for (final line in _latestObservation?.ocrLines ?? const <LiveOcrLine>[]) {
      final text = line.text.trim();
      if (text.isNotEmpty && seen.add(text.toLowerCase())) values.add(text);
    }
    return values.take(4).toList(growable: false);
  }

  Widget _buildViewfinderChild(LocalCameraSession? session, bool streaming) {
    if (streaming) {
      final livePreview = _liveKitPublisher.buildPreview();
      if (livePreview != null) {
        return ExcludeSemantics(child: livePreview);
      }
      return const Center(child: CircularProgressIndicator(strokeWidth: 2));
    }
    if (session == null) {
      if (_liveKitPublisher.isRecovering) {
        return const Center(child: CircularProgressIndicator(strokeWidth: 2));
      }
      return const Center(child: Icon(Icons.cloud_off, color: Colors.white));
    }
    return FittedBox(
      fit: BoxFit.cover,
      clipBehavior: Clip.hardEdge,
      child: SizedBox(
        width: _kPreviewLayoutWidth,
        child: ExcludeSemantics(child: session.buildPreview()),
      ),
    );
  }

  SessionFailure? _mapLiveKitTokenFailure(LiveKitTokenFailure failure) {
    return switch (failure) {
      LiveKitTokenFailure.unauthorized => SessionFailure.unauthorized,
      LiveKitTokenFailure.forbidden => SessionFailure.forbidden,
      LiveKitTokenFailure.rateLimited => SessionFailure.rateLimited,
      LiveKitTokenFailure.notConfigured => SessionFailure.notConfigured,
      LiveKitTokenFailure.streamingDisabled => SessionFailure.unavailable,
      LiveKitTokenFailure.unavailable => SessionFailure.unavailable,
      LiveKitTokenFailure.invalidResponse => SessionFailure.invalidResponse,
    };
  }

  String _sessionErrorMessage(AppLocalizations l10n) {
    return switch (_sessionFailure) {
      SessionFailure.notConfigured => l10n.sessionNotConfigured,
      SessionFailure.unauthorized => l10n.sessionExpired,
      SessionFailure.forbidden => l10n.sessionForbidden,
      SessionFailure.rateLimited =>
        _retryAfter == null
            ? l10n.sessionRateLimited
            : l10n.sessionRateLimitedSeconds(_retryAfter!.inSeconds),
      SessionFailure.capacityReached => l10n.sessionCapacityReached,
      SessionFailure.unavailable => l10n.sessionUnavailable,
      SessionFailure.invalidResponse => l10n.sessionInvalidResponse,
      null => l10n.sessionUnavailable,
    };
  }
}

class _DetectedObjectsChip extends StatelessWidget {
  const _DetectedObjectsChip({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      liveRegion: true,
      child: DecoratedBox(
        key: const Key('camera-detected-objects'),
        decoration: BoxDecoration(
          color: Colors.black.withValues(alpha: 0.78),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Padding(
          padding: const EdgeInsetsDirectional.symmetric(
            horizontal: 10,
            vertical: 6,
          ),
          child: Text(
            text,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: Theme.of(context).textTheme.labelLarge
                ?.copyWith(color: Colors.white),
          ),
        ),
      ),
    );
  }
}

class _StatusMessage extends StatelessWidget {
  const _StatusMessage({
    required this.icon,
    required this.title,
    required this.body,
  });

  final IconData icon;
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return MergeSemantics(
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: theme.colorScheme.primaryContainer,
          borderRadius: BorderRadius.circular(kCardRadius),
        ),
        child: Padding(
          padding: const EdgeInsetsDirectional.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              ExcludeSemantics(
                child: Icon(icon, color: theme.colorScheme.primary),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: theme.textTheme.titleMedium),
                    const SizedBox(height: 2),
                    Text(
                      body,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: theme.colorScheme.onPrimaryContainer,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
