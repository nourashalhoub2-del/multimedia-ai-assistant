import 'dart:async';

import 'package:flutter/material.dart';

import '../api/live_detections.dart';
import '../api/proactive_alert_poller.dart';
import '../api/session_data_client.dart';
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
import '../settings/app_preferences.dart';
import '../speech/answer_playback.dart';
import '../speech/answer_playback_port.dart';
import '../speech/proactive_alert_announcer.dart';
import '../speech/warning_sounds.dart';
import '../speech/voice_question_controller.dart';
import '../theme/app_colors.dart';
import '../widgets/detection_overlay.dart';
import '../widgets/proactive_alert_banner.dart';
import '../widgets/screen_layout.dart';
import '../widgets/viewer_grant_dialog.dart';
import '../widgets/voice_question_panel.dart';

/// Layout width given to the plugin preview before BoxFit.cover scales it.
const double _kPreviewLayoutWidth = 1000;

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
      widget.voiceController ?? VoiceQuestionController();
  late final bool _ownsVoiceController = widget.voiceController == null;
  late final AppPreferences _preferences =
      widget.preferences ?? AppPreferences();
  late final bool _ownsPreferences = widget.preferences == null;
  late final LiveDetectionPoller _detectionPoller;
  late final ProactiveAlertPoller _alertPoller;
  late final ProactiveAlertAnnouncer _alertAnnouncer = widget.warningAnnouncer ?? ProactiveAlertAnnouncer(
    _answerPlayback,
    haptics: _warningHaptics,
    sounds: _warningSoundOutput,
    translateLabel: _labelLocalizer.translate,
    audioBusy: () => _voice.isPlaying || _readTextInFlight ||
        _voice.state.phase == VoiceQuestionPhase.recording ||
        _voice.state.phase == VoiceQuestionPhase.thinking,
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
  _CameraPhase _phase = _CameraPhase.consent;
  SessionFailure? _sessionFailure;
  Duration? _retryAfter;
  bool _cameraConsent = false;
  bool _microphoneConsent = false;
  bool _streamingConsent = false;
  bool _imageStorageConsent = false;
  bool _imageStorageUpdateInFlight = false;
  String? _imageStorageStatus;
  int _operation = 0;
  final GlobalKey _viewfinderKey = GlobalKey();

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
    _voice.onStateChanged = (_) {
      if (!mounted) return;
      _alertAnnouncer.cancel();
      _warningHaptics.cancel();
      unawaited(_warningSoundOutput.stop());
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

  void _handlePublisherPhaseChanged() {
    if (mounted) setState(() {});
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
    final display = announced.lastWhere((alert) => alert.severity == 'warning', orElse: () => announced.last);
    if (_latestAlert?.severity != 'warning' || display.severity == 'warning') {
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
          .catchError((Object error) => warningDiagnostic('dispatch_failed ${error.runtimeType}')),
    );
  }

  void _handleObservation(LiveObservation? observation) {
    if (!mounted ||
        _phase != _CameraPhase.active ||
        !_liveKitPublisher.isConnected) {
      return;
    }
    _observationExpiry?.cancel();
    if (observation != null && !freshCurrentObservation(observation, DateTime.now())) observation = null;
    final current = observation;
    if (current != null) {
      final remaining = current.capturedAt.add(const Duration(seconds: 15)).difference(DateTime.now().toUtc());
      _observationExpiry = Timer(remaining.isNegative ? Duration.zero : remaining, () {
        if (mounted && identical(_latestObservation, current)) _handleObservation(null);
      });
    }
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
    if (!mounted || !_announceObjects || (labels.isEmpty && texts.isEmpty)) {
      return;
    }
    // Don't interrupt an answer or a text reading that is still being spoken.
    if (_answerPlayback.isPlaying || _readTextInFlight || _alertAnnouncer.isAnnouncing) return;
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

  Future<void> _readAllText() async {
    final owner = _ownerSession;
    if (owner == null || _readTextInFlight) return;
    setState(() => _readTextInFlight = true);
    _alertAnnouncer.cancel();
    _warningHaptics.cancel();
    await _warningSoundOutput.stop();
    try {
      final reading = await _sessionDataClient.readLatestText(owner);
      if (!mounted) return;
      final lines = reading.lines
          .where(
            (line) => line.text.trim().length >= 2 && line.confidence >= 0.5,
          )
          .toList(growable: false);
      if (lines.isEmpty) {
        await _answerPlayback.speakText(
          Localizations.localeOf(context).languageCode == 'ar'
              ? 'لا أستطيع قراءة أي نص الآن.'
              : "I can't read any text right now.",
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
          await _answerPlayback.speakText(
            group.value.join(' '),
            languageCode: group.key,
          );
        }
      }
    } on Object {
      if (mounted) {
        await _answerPlayback.speakText(
          Localizations.localeOf(context).languageCode == 'ar'
              ? 'لا أستطيع قراءة أي نص الآن.'
              : "I can't read any text right now.",
          languageCode: Localizations.localeOf(context).languageCode,
        );
      }
    } finally {
      if (mounted) setState(() => _readTextInFlight = false);
    }
  }

  Future<void> _loadServerCapabilities() async {
    try {
      final caps = await _capabilitiesClient.fetch();
      if (!mounted) return;
      setState(() {
        _capabilities = caps;
        _capabilitiesFailure = null;
        _serverMediaStreamingEnabled = caps.liveStreamingEnabled;
        _serverAlertsEnabled = caps.proactiveAlertsEnabled;
        if (!_canOfferLiveStreaming) {
          _streamingConsent = false;
        }
      });
      warningDiagnostic('capabilities alerts=${caps.proactiveAlertsEnabled}');
      final owner = _ownerSession;
      if (owner != null && _phase == _CameraPhase.active && _streamingConsent) {
        _startAlertPolling(owner);
      }
    } on CapabilitiesException catch (error) {
      if (!mounted) return;
      setState(() {
        _capabilities = null;
        _capabilitiesFailure = error.failure;
        _serverMediaStreamingEnabled = false;
        _serverAlertsEnabled = false;
        _streamingConsent = false;
      });
    } on Object {
      if (!mounted) return;
      setState(() {
        _capabilities = null;
        _capabilitiesFailure = CapabilitiesFailure.unavailable;
        _serverMediaStreamingEnabled = false;
        _serverAlertsEnabled = false;
        _streamingConsent = false;
      });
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
      owner = await _sessionGateway.create(consent);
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
      if (streamViaLiveKit) {
        _holdWakeLock();
        _detectionPoller.start(owner);
        _startAlertPolling(owner);
      }
      _revealViewfinder();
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

  /// Start may be pressed after scrolling (e.g. in landscape); bring the top of
  /// the viewfinder back on screen so the preview and the Stop control below
  /// (portrait) or beside it (landscape) are visible. Scrolls only when that
  /// top edge is above the visible area.
  void _revealViewfinder() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final target = _viewfinderKey.currentContext;
      if (!mounted || target == null) return;
      unawaited(
        Scrollable.ensureVisible(
          target,
          alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtStart,
        ),
      );
    });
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

  Future<void> _updateImageStorage(bool value) async {
    final owner = _ownerSession;
    if (owner == null || _imageStorageUpdateInFlight) return;
    setState(() {
      _imageStorageUpdateInFlight = true;
      _imageStorageStatus = null;
    });
    try {
      final updated = await _sessionGateway.replaceConsent(
        owner, owner.consent.copyWith(imageStorage: value),
      );
      if (!mounted || !identical(_ownerSession, owner)) return;
      setState(() {
        _setOwnerSession(updated);
        _imageStorageConsent = value;
        _imageStorageStatus = value ? null : 'revoked';
      });
    } on Object {
      if (mounted && identical(_ownerSession, owner)) {
        setState(() => _imageStorageStatus = 'failed');
      }
    } finally {
      if (mounted) setState(() => _imageStorageUpdateInFlight = false);
    }
  }

  Widget _imageStorageSwitch(AppLocalizations l10n, {bool active = false}) {
    final value = active
        ? _ownerSession?.consent.imageStorage == true
        : _imageStorageConsent;
    final available = _capabilities?.imageStorageEnabled == true;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SwitchListTile(
          key: Key(active ? 'camera-image-storage-active' : 'camera-consent-image-storage'),
          contentPadding: EdgeInsetsDirectional.zero,
          title: Text(l10n.imageStorageConsent),
          subtitle: Text(l10n.imageStorageExplanation),
          value: value,
          onChanged: _phase == _CameraPhase.starting ||
                  _imageStorageUpdateInFlight || (!available && !value)
              ? null
              : active
                  ? (next) => unawaited(_updateImageStorage(next))
                  : (next) => setState(() => _imageStorageConsent = next),
        ),
        if (!available) Text(l10n.imageStorageUnavailable),
        if (active && _imageStorageStatus != null)
          Semantics(
            liveRegion: true,
            child: Text(_imageStorageStatus == 'revoked'
                ? l10n.imageStorageRevoked
                : l10n.imageStorageUpdateFailed),
          ),
      ],
    );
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
    _alertPollingOwnerId = null;
    _latestObservation = null;
    _observationExpiry?.cancel();
    _latestAlert = null;
    _alertBannerExpiry?.cancel();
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
    _imageStorageStatus = null;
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
    _observationExpiry?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _preferences.removeListener(_handlePreferencesChanged);
    _liveKitPublisher.phaseNotifier.removeListener(
      _handlePublisherPhaseChanged,
    );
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
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Column(children: [
      if (_latestAlert case final alert?)
        SafeArea(bottom: false, child: Padding(padding: const EdgeInsetsDirectional.fromSTEB(16, 8, 16, 0),
          child: ProactiveAlertBanner(alert: alert))),
      Expanded(child: ScreenLayout(
      children: [
        Row(
          children: [
            Expanded(child: ScreenHeading(l10n.cameraTitle)),
            Tooltip(
              message: l10n.helpButtonHint,
              child: IconButton(
                key: const Key('assist-help'),
                onPressed: widget.onOpenHelp,
                tooltip: l10n.helpButton,
                icon: const Icon(Icons.help_outline),
              ),
            ),
          ],
        ),
        const SizedBox(height: 20),
        if (_phase == _CameraPhase.active &&
            (_session != null || _ownerSession != null))
          _buildActivePreview(context)
        else
          _buildConsentPanel(context),
      ],
      )),
    ]);
  }

  Widget _buildActivePreview(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final session = _session;
    final streaming = _liveKitPublisher.isConnected;
    final reconnecting = _liveKitPublisher.isRecovering;
    final localPreview = session != null;
    final size = MediaQuery.sizeOf(context);
    final landscape = size.width > size.height;
    // A tall viewfinder in portrait; most of the short side in landscape.
    // Large text makes the heading and Stop label taller, so the portrait
    // viewfinder gives up some height to keep Stop on screen without scrolling.
    final textScale = MediaQuery.textScalerOf(context)
        .scale(1.0)
        .clamp(1.0, 1.25);
    final viewfinderHeight = landscape
        ? (size.height * 0.75).clamp(160.0, 560.0)
        : (size.height * 0.6 / textScale).clamp(240.0, 760.0);

    final viewfinder = SizedBox(
      key: const Key('camera-viewfinder'),
      height: viewfinderHeight,
      child: ClipRRect(
        key: _viewfinderKey,
        borderRadius: BorderRadius.circular(24),
        child: Stack(
          fit: StackFit.expand,
          children: [
            Semantics(
              label: l10n.cameraPreviewSemantics,
              image: true,
              child: ColoredBox(
                color: Colors.black,
                child: _buildViewfinderChild(session, streaming),
              ),
            ),
            if (streaming && _latestObservation != null)
              DetectionOverlay(
                detections: _latestObservation!.detections,
                ocrLines: _latestObservation!.ocrLines,
                sourceSize: _latestObservation!.sourceSize,
                labelTranslations: _labelLocalizer.arabicLabels,
                languageCode: Localizations.localeOf(context).languageCode,
                  warnLargeObjects: _serverAlertsEnabled && _preferences.automaticWarnings &&
                      freshWarningObservation(_latestObservation!, DateTime.now()),
              ),
            if (streaming)
              PositionedDirectional(
                top: 12,
                start: 12,
                end: 12,
                child: Align(
                  alignment: AlignmentDirectional.topStart,
                  child: _LiveBadge(
                    key: const Key('camera-live-indicator'),
                    text: l10n.cameraLiveStreamActive,
                    semanticLabel: l10n.cameraLiveStreamActiveTitle,
                  ),
                ),
              ),
            if (_ownerSession != null)
              PositionedDirectional(
                top: 8,
                end: 8,
                child: PopupMenuButton<String>(
                  key: const Key('camera-menu'),
                  tooltip: l10n.assistMoreOptions,
                  style: IconButton.styleFrom(
                    minimumSize: const Size.square(56),
                  ),
                  icon: const Icon(Icons.more_vert, color: Colors.white),
                  onSelected: (value) {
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
                ),
              ),
            if (streaming && _detectedSummary.isNotEmpty)
              PositionedDirectional(
                start: 12,
                end: 12,
                bottom: 12,
                child: Align(
                  alignment: AlignmentDirectional.bottomStart,
                  child: _DetectedObjectsChip(
                    text: l10n.cameraDetectedObjects(
                      _detectedSummary.join(' · '),
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );

    final stopButton = FilledButton.icon(
      key: const Key('camera-stop'),
      style: FilledButton.styleFrom(
        minimumSize: const Size.fromHeight(64),
        backgroundColor: Theme.of(context).colorScheme.error,
        foregroundColor: Theme.of(context).colorScheme.onError,
      ),
      onPressed: _stopPreview,
      icon: const Icon(Icons.stop_circle_outlined),
      label: Text(l10n.assistStop),
    );

    final controls = <Widget>[
      stopButton,
      const SizedBox(height: 4),
      Text(l10n.assistStopHint, style: Theme.of(context).textTheme.bodySmall),
      const SizedBox(height: 12),
      OutlinedButton.icon(
        key: const Key('camera-read-text'),
        style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(56)),
        onPressed: _ownerSession == null || _readTextInFlight
            ? null
            : _readAllText,
        icon: _readTextInFlight
            ? const SizedBox.square(
                dimension: 20,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Icon(Icons.record_voice_over_outlined),
        label: Text(l10n.cameraReadText),
      ),
      const SizedBox(height: 4),
      Text(
        l10n.cameraReadTextHint,
        style: Theme.of(context).textTheme.bodySmall,
      ),
      const SizedBox(height: 16),
      _StatusMessage(
        key: reconnecting
            ? const Key('camera-stream-reconnecting')
            : _liveKitPublisher.phase == LiveKitPublisherPhase.error
            ? const Key('camera-stream-disconnected')
            : null,
        icon: localPreview
            ? Icons.visibility_outlined
            : streaming
            ? Icons.wifi_tethering
            : reconnecting
            ? Icons.sync
            : Icons.cloud_off_outlined,
        title: localPreview
            ? l10n.cameraPreviewActiveTitle
            : streaming
            ? l10n.cameraLiveStreamActiveTitle
            : reconnecting
            ? l10n.connectionLiveStreamReconnecting
            : l10n.connectionLiveStreamError,
        body: localPreview
            ? l10n.cameraPreviewActiveBody
            : streaming
            ? l10n.cameraLiveStreamActiveBody
            : reconnecting
            ? l10n.connectionLiveStreamReconnecting
            : l10n.connectionLiveStreamError,
      ),
      if (_liveKitPublisher.phase == LiveKitPublisherPhase.error) ...[
        const SizedBox(height: 12),
        FilledButton.icon(
          key: const Key('camera-stream-start-again'),
          onPressed: _startAgainAfterStreamFailure,
          icon: const Icon(Icons.refresh),
          label: Text(l10n.cameraStartAgain),
        ),
      ],
      ValueListenableBuilder<OperatorMessage?>(
        valueListenable: _liveKitPublisher.operatorInboxMessage,
        builder: (context, message, _) {
          if (message == null || !streaming) return const SizedBox.shrink();
          return Padding(
            padding: const EdgeInsetsDirectional.only(top: 16),
            child: Semantics(
              liveRegion: true,
              child: _StatusMessage(
                key: const Key('camera-operator-message'),
                icon: Icons.chat_bubble_outline,
                title: l10n.cameraOperatorMessageTitle,
                body: message.text,
              ),
            ),
          );
        },
      ),
      if (_ownerSession case final owner?) ...[
        _imageStorageSwitch(l10n, active: true),
        const SizedBox(height: 16),
        VoiceQuestionPanel(
          session: owner,
          controller: _voice,
          sttLanguageCode: Localizations.localeOf(context).languageCode,
          answerLanguageCode: _answerLanguageCode(context),
          speakAnswers: _preferences.speakAnswers,
          recordEnabled: _voiceRecordEnabled(owner),
          configurationError: _voiceConfigurationError(l10n),
        ),
        if (_shareFailure case final failure?) ...[
          const SizedBox(height: 12),
          Semantics(
            liveRegion: true,
            child: _StatusMessage(
              key: const Key('camera-share-error'),
              icon: Icons.error_outline,
              title: l10n.shareErrorTitle,
              body: _shareErrorMessage(l10n, failure),
            ),
          ),
        ],
      ],
    ];

    if (landscape) {
      // Landscape: controls beside the preview so Stop stays on screen
      // without scrolling (the body is short under the navigation bar).
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(flex: 3, child: viewfinder),
          const SizedBox(width: 16),
          Expanded(
            flex: 2,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: controls,
            ),
          ),
        ],
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [viewfinder, const SizedBox(height: 16), ...controls],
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

  Widget _buildConsentPanel(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final errorMessage = switch (_phase) {
      _CameraPhase.denied => l10n.cameraPermissionDenied,
      _CameraPhase.restricted => l10n.cameraPermissionRestricted,
      _CameraPhase.unavailable => l10n.cameraUnavailable,
      _CameraPhase.sessionError => _sessionErrorMessage(l10n),
      _CameraPhase.streamConnectError => l10n.cameraStreamConnectError,
      _CameraPhase.error => l10n.cameraStartError,
      _ => null,
    };

    return Material(
      color: AppColors.raised,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(24),
        side: const BorderSide(color: AppColors.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Padding(
        padding: const EdgeInsetsDirectional.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Semantics(
              header: true,
              child: Text(
                l10n.assistPermissions,
                style: theme.textTheme.titleLarge,
              ),
            ),
            const SizedBox(height: 8),
            CheckboxListTile(
              key: const Key('camera-consent-camera'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _cameraConsent,
              onChanged: _phase == _CameraPhase.starting
                  ? null
                  : (value) => setState(() => _cameraConsent = value ?? false),
              controlAffinity: ListTileControlAffinity.leading,
              title: Text(l10n.assistCameraPermission),
              subtitle: Text(l10n.cameraConsentCamera),
            ),
            CheckboxListTile(
              key: const Key('camera-consent-microphone'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _microphoneConsent,
              onChanged: _phase == _CameraPhase.starting
                  ? null
                  : (value) =>
                        setState(() => _microphoneConsent = value ?? false),
              controlAffinity: ListTileControlAffinity.leading,
              title: Text(l10n.assistMicrophonePermission),
              subtitle: Text(l10n.cameraConsentMicrophoneStreaming),
            ),
            CheckboxListTile(
              key: const Key('camera-consent-streaming'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _streamingConsent,
              onChanged:
                  _phase == _CameraPhase.starting || !_canOfferLiveStreaming
                  ? null
                  : (value) =>
                        setState(() => _streamingConsent = value ?? false),
              controlAffinity: ListTileControlAffinity.leading,
              title: Text(l10n.assistLiveStreamPermission),
              subtitle: Text(
                _canOfferLiveStreaming
                    ? l10n.cameraConsentStreamingAvailable
                    : l10n.cameraConsentStreamingUnavailable,
              ),
            ),
            _imageStorageSwitch(l10n),
            if (errorMessage != null) ...[
              const SizedBox(height: 8),
              _StatusMessage(
                icon: Icons.error_outline,
                title: _phase == _CameraPhase.streamConnectError
                    ? l10n.cameraStreamConnectErrorTitle
                    : l10n.cameraCouldNotStart,
                body: errorMessage,
              ),
            ],
            const SizedBox(height: 12),
            FilledButton.icon(
              key: const Key('camera-start'),
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(64),
              ),
              onPressed: _cameraConsent && _phase != _CameraPhase.starting
                  ? _startPreview
                  : null,
              icon: _phase == _CameraPhase.starting
                  ? const SizedBox.square(
                      dimension: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.photo_camera_outlined),
              label: Text(
                _phase == _CameraPhase.starting
                    ? l10n.cameraStartingPreview
                    : l10n.assistStart,
              ),
            ),
            const SizedBox(height: 4),
            Text(l10n.assistStartHint, style: theme.textTheme.bodySmall),
          ],
        ),
      ),
    );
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

/// LIVE indicator drawn over the preview. Screen readers hear the full
/// [semanticLabel] ("Live stream active") instead of the short visible text.
class _LiveBadge extends StatelessWidget {
  const _LiveBadge({
    super.key,
    required this.text,
    required this.semanticLabel,
  });

  final String text;
  final String semanticLabel;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: semanticLabel,
      liveRegion: true,
      excludeSemantics: true,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: Colors.black.withValues(alpha: 0.72),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Padding(
          padding: const EdgeInsetsDirectional.symmetric(
            horizontal: 10,
            vertical: 6,
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.sensors, color: AppColors.accentText, size: 18),
              const SizedBox(width: 6),
              Flexible(
                child: Text(
                  text,
                  style: Theme.of(context).textTheme.labelLarge
                      ?.copyWith(color: Colors.white),
                ),
              ),
            ],
          ),
        ),
      ),
    );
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
    super.key,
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
          color: AppColors.accentSoft,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Padding(
          padding: const EdgeInsetsDirectional.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              ExcludeSemantics(child: Icon(icon, color: AppColors.accentText)),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: theme.textTheme.titleMedium),
                    const SizedBox(height: 2),
                    Text(body, style: theme.textTheme.bodyMedium),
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
