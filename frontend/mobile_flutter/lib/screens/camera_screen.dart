import 'dart:async';

import 'package:flutter/material.dart';

import '../api/live_detections.dart';
import '../api/session_data_client.dart';
import '../api/viewer_grant_client.dart';
import '../camera/local_camera.dart';
import '../l10n/app_localizations.dart';
import '../livekit/livekit_publisher.dart';
import '../livekit/livekit_token_client.dart';
import '../livekit/operator_messages.dart';
import '../livekit/publisher_consent.dart';
import '../platform/screen_wake_lock.dart';
import '../session/capabilities.dart';
import '../session/owner_session.dart';
import '../speech/answer_playback.dart';
import '../speech/answer_playback_port.dart';
import '../theme/app_colors.dart';
import '../widgets/detection_overlay.dart';
import '../widgets/screen_layout.dart';
import '../widgets/viewer_grant_dialog.dart';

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
    this.onOwnerSessionChanged,
    this.isActive = true,
  });

  final LocalCameraGateway? gateway;
  final OwnerSessionGateway? sessionGateway;
  final LiveKitPublisherController? liveKitPublisher;
  final CapabilitiesClient? capabilitiesClient;
  final ViewerGrantClient? viewerGrantClient;
  final ScreenWakeLock? wakeLock;
  final SessionDataClient? sessionDataClient;
  final AnswerPlaybackPort? answerPlayback;
  final ValueChanged<OwnerSession?>? onOwnerSessionChanged;
  final bool isActive;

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
  late final LiveDetectionPoller _detectionPoller;
  final ObjectAnnouncementDeduplicator _announcementDeduplicator =
      ObjectAnnouncementDeduplicator();
  final ObjectAnnouncementDeduplicator _textAnnouncementDeduplicator =
      ObjectAnnouncementDeduplicator();
  bool _wakeLockHeld = false;
  bool _shareInFlight = false;
  bool _announceObjects = false;
  LiveObservation? _latestObservation;
  SessionDataException? _shareFailure;

  /// After the first capabilities fetch: `true` only when the backend enables streaming.
  /// Until then, and on failure, treat streaming as off (local-only).
  bool? _serverMediaStreamingEnabled;
  LocalCameraSession? _session;
  OwnerSession? _ownerSession;
  Timer? _expiryTimer;
  _CameraPhase _phase = _CameraPhase.consent;
  SessionFailure? _sessionFailure;
  Duration? _retryAfter;
  bool _cameraConsent = false;
  bool _microphoneConsent = false;
  bool _streamingConsent = false;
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
    _detectionPoller = LiveDetectionPoller(
      _sessionDataClient.latestObservation,
      _handleObservation,
    );
    unawaited(_loadServerCapabilities());
  }

  void _handleObservation(LiveObservation? observation) {
    if (!mounted ||
        _phase != _CameraPhase.active ||
        !_liveKitPublisher.isConnected) {
      return;
    }
    setState(() => _latestObservation = observation);
    if (_announceObjects && observation != null) {
      unawaited(_announceNewEvidence(observation));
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
    final l10n = AppLocalizations.of(context);
    final messages = <String>[
      if (labels.isNotEmpty) l10n.cameraAnnounceObjectsMessage(labels.join(', ')),
      if (texts.isNotEmpty) l10n.cameraAnnounceTextMessage(texts.join(', ')),
    ];
    await _answerPlayback.speakText(
      messages.join('. '),
      languageCode: Localizations.localeOf(context).languageCode,
    );
  }

  Future<void> _loadServerCapabilities() async {
    try {
      final caps = await _capabilitiesClient.fetch();
      if (!mounted) return;
      setState(() {
        _serverMediaStreamingEnabled = caps.liveStreamingEnabled;
        if (!_canOfferLiveStreaming) {
          _streamingConsent = false;
        }
      });
    } on CapabilitiesException {
      if (!mounted) return;
      setState(() {
        _serverMediaStreamingEnabled = false;
        _streamingConsent = false;
      });
    } on Object {
      if (!mounted) return;
      setState(() {
        _serverMediaStreamingEnabled = false;
        _streamingConsent = false;
      });
    }
  }

  // Switching tabs keeps the session (B3: operator messages and History need
  // it while streaming). Backgrounding and screen lock still stop it below.

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Stop whenever the app is no longer visible: Home, screen lock, app
    // switch (hidden/paused) or engine detach. `inactive` alone means the app
    // is still in the foreground and visible but lost window focus (Android:
    // the camera-permission dialog, the Samsung screenshot toolbar, the
    // notification shade). Stopping there cancelled the first start and
    // killed the preview on every screenshot (both reproduced on Samsung A51).
    switch (state) {
      case AppLifecycleState.hidden:
      case AppLifecycleState.paused:
      case AppLifecycleState.detached:
        unawaited(_stopPreview());
      case AppLifecycleState.inactive:
      case AppLifecycleState.resumed:
        break;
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

  Future<void> _stopPreview() async {
    final (session, owner) = _detachSessions();
    if (mounted) {
      setState(() {});
    }
    await session?.dispose();
    await _liveKitPublisher.stop();
    if (owner != null) await _closeOwnerSession(owner);
  }

  (LocalCameraSession?, OwnerSession?) _detachSessions() {
    _operation += 1;
    _detectionPoller.stop(clear: false);
    _latestObservation = null;
    _announceObjects = false;
    _announcementDeduplicator.clear();
    _textAnnouncementDeduplicator.clear();
    unawaited(_answerPlayback.stop());
    _releaseWakeLock();
    _expiryTimer?.cancel();
    _expiryTimer = null;
    final session = _session;
    final owner = _ownerSession;
    _session = null;
    _setOwnerSession(null);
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

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    final (session, owner) = _detachSessions();
    if (session != null) unawaited(session.dispose());
    unawaited(_liveKitPublisher.stop());
    if (owner != null) unawaited(_closeOwnerSession(owner));
    if (_ownsAnswerPlayback && _answerPlayback is AnswerPlayback) {
      unawaited(_answerPlayback.dispose());
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return ScreenLayout(
      children: [
        ScreenHeading(
          l10n.cameraTitle,
          description: _canOfferLiveStreaming
              ? l10n.cameraDescriptionStreaming
              : l10n.cameraDescription,
        ),
        const SizedBox(height: 20),
        if (_phase == _CameraPhase.active &&
            (_session != null || _liveKitPublisher.isConnected))
          _buildActivePreview(context)
        else
          _buildConsentPanel(context),
      ],
    );
  }

  Widget _buildActivePreview(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final session = _session;
    final streaming = _liveKitPublisher.isConnected;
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
            if (streaming && _objectNames.isNotEmpty)
              PositionedDirectional(
                start: 12,
                end: 12,
                bottom: 12,
                child: Align(
                  alignment: AlignmentDirectional.bottomStart,
                  child: _DetectedObjectsChip(
                    text: l10n.cameraDetectedObjects(_objectNames.join(', ')),
                  ),
                ),
              ),
          ],
        ),
      ),
    );

    final stopButton = FilledButton.tonalIcon(
      key: const Key('camera-stop'),
      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
      onPressed: _stopPreview,
      icon: const Icon(Icons.stop_circle_outlined),
      label: Text(
        streaming ? l10n.cameraStopLiveStream : l10n.cameraStopPreview,
        textAlign: TextAlign.center,
      ),
    );

    final controls = <Widget>[
      stopButton,
      const SizedBox(height: 16),
      _StatusMessage(
        icon: streaming ? Icons.wifi_tethering : Icons.visibility_outlined,
        title: streaming
            ? l10n.cameraLiveStreamActiveTitle
            : l10n.cameraPreviewActiveTitle,
        body: streaming
            ? l10n.cameraLiveStreamActiveBody
            : l10n.cameraPreviewActiveBody,
      ),
      if (streaming)
        SwitchListTile(
          key: const Key('camera-announce-objects'),
          contentPadding: EdgeInsetsDirectional.zero,
          value: _announceObjects,
          onChanged: (value) {
            setState(() => _announceObjects = value);
            if (!value) unawaited(_answerPlayback.stop());
          },
          title: Text(l10n.cameraAnnounceObjects),
          subtitle: Text(l10n.cameraAnnounceObjectsHint),
        ),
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
      if (_ownerSession != null) ...[
        const SizedBox(height: 16),
        Semantics(
          hint: l10n.shareDashboardButtonHint,
          child: FilledButton.tonalIcon(
            key: const Key('camera-share-dashboard'),
            style: FilledButton.styleFrom(
              minimumSize: const Size.fromHeight(56),
            ),
            onPressed: _shareInFlight ? null : _shareWithDashboard,
            icon: _shareInFlight
                ? const SizedBox.square(
                    dimension: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.share_outlined),
            label: Text(
              _shareInFlight
                  ? l10n.shareDashboardCreating
                  : l10n.shareDashboardButton,
            ),
          ),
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
      final label = detection.label.trim();
      if (label.isNotEmpty && seen.add(label.toLowerCase())) names.add(label);
    }
    return names;
  }

  Widget _buildViewfinderChild(LocalCameraSession? session, bool streaming) {
    if (streaming) {
      final livePreview = _liveKitPublisher.buildPreview();
      if (livePreview != null) {
        return FittedBox(
          fit: BoxFit.cover,
          clipBehavior: Clip.hardEdge,
          child: SizedBox(
            width: _kPreviewLayoutWidth,
            child: ExcludeSemantics(child: livePreview),
          ),
        );
      }
      return const Center(child: CircularProgressIndicator(strokeWidth: 2));
    }
    if (session == null) {
      return const SizedBox.shrink();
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
    // Streaming mode: the server allows it and the user ticked Live stream.
    final streamingMode = _canOfferLiveStreaming && _streamingConsent;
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
                l10n.cameraConsentTitle,
                style: theme.textTheme.titleLarge,
              ),
            ),
            const SizedBox(height: 8),
            Text(
              _canOfferLiveStreaming
                  ? l10n.cameraConsentBodyStreaming
                  : l10n.cameraConsentBody,
              key: const Key('camera-consent-body'),
              style: theme.textTheme.bodyLarge,
            ),
            const SizedBox(height: 8),
            Text(
              l10n.cameraConsentPolicyDraft,
              style: theme.textTheme.bodySmall?.copyWith(
                color: AppColors.textMuted,
              ),
            ),
            const SizedBox(height: 12),
            _PrivacyPoint(
              icon: Icons.no_photography_outlined,
              text: l10n.cameraNoCapture,
            ),
            if (streamingMode)
              _PrivacyPoint(
                icon: Icons.sensors,
                text: l10n.cameraStreamingTransfer,
              )
            else
              _PrivacyPoint(
                icon: Icons.cloud_off_outlined,
                text: l10n.cameraNoTransfer,
              ),
            if (streamingMode && _microphoneConsent)
              _PrivacyPoint(
                icon: Icons.mic_none_outlined,
                text: l10n.cameraStreamingAudio,
              )
            else
              _PrivacyPoint(
                icon: Icons.mic_off_outlined,
                text: l10n.cameraNoAudio,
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
              title: Text(l10n.cameraConsentCamera),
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
              title: Text(l10n.cameraConsentMicrophone),
              subtitle: Text(
                _canOfferLiveStreaming
                    ? l10n.cameraConsentMicrophoneStreaming
                    : l10n.cameraConsentMicrophoneUnavailable,
              ),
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
              title: Text(l10n.cameraConsentStreaming),
              subtitle: Text(
                _canOfferLiveStreaming
                    ? l10n.cameraConsentStreamingAvailable
                    : l10n.cameraConsentStreamingUnavailable,
              ),
            ),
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
                    : streamingMode
                    ? l10n.cameraAgreeAndStartStream
                    : l10n.cameraAgreeAndStart,
              ),
            ),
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

class _PrivacyPoint extends StatelessWidget {
  const _PrivacyPoint({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsetsDirectional.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ExcludeSemantics(
            child: Icon(icon, size: 22, color: AppColors.accentText),
          ),
          const SizedBox(width: 10),
          Expanded(child: Text(text)),
        ],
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
