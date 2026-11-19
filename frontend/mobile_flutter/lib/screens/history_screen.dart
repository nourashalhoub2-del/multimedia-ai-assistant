import 'dart:async';

import 'package:flutter/material.dart';

import '../api/resilient_session_data_client.dart';
import '../api/session_data_client.dart';
import '../l10n/app_localizations.dart';
import '../session/active_owner_session.dart';
import '../session/answer_language_guard.dart';
import '../session/capabilities.dart';
import '../session/owner_session.dart';
import '../livekit/livekit_publisher.dart';
import '../livekit/operator_messages.dart';
import '../livekit/session_events.dart';
import '../speech/voice_question_controller.dart';
import '../widgets/placeholder_card.dart';
import '../widgets/screen_layout.dart';
import '../widgets/connection_status_banner.dart';
import '../widgets/voice_question_panel.dart';

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({
    super.key,
    this.dataClient,
    this.resilientDataClient,
    this.voiceController,
    this.liveKitPublisher,
    this.capabilitiesClient,
  });

  final SessionDataClient? dataClient;
  final ResilientSessionDataClient? resilientDataClient;
  final VoiceQuestionController? voiceController;
  final LiveKitPublisherController? liveKitPublisher;
  final CapabilitiesClient? capabilitiesClient;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  late final ResilientSessionDataClient _resilient = widget.resilientDataClient ??
      ResilientSessionDataClient(inner: widget.dataClient);
  late final VoiceQuestionController _voice =
      widget.voiceController ?? VoiceQuestionController();
  late final CapabilitiesClient _capabilitiesClient =
      widget.capabilitiesClient ?? CapabilitiesClient();
  bool _loading = false;
  OwnerSession? _lastSession;
  BackendCapabilities? _capabilities;

  @override
  void initState() {
    super.initState();
    unawaited(_loadCapabilities());
    _voice.onStateChanged = (_) {
      if (mounted) setState(() {});
      if (_voice.state.phase == VoiceQuestionPhase.success) {
        final session = _lastSession;
        if (session != null) {
          unawaited(_notifyQuestionSubmitted(
            session,
            WidgetsBinding.instance.platformDispatcher.locale.languageCode,
            voice: true,
          ));
        }
      }
    };
  }

  SessionDataFailure? _failure;
  List<FramePreview> _frames = const [];
  List<HistoryEntry> _history = const [];
  final _questionController = TextEditingController();
  QuestionAnswer? _lastAnswer;
  bool _questionQueuedNotice = false;

  @override
  void dispose() {
    _questionController.dispose();
    unawaited(_voice.dispose());
    super.dispose();
  }

  Future<void> _loadCapabilities() async {
    try {
      final caps = await _capabilitiesClient.fetch();
      if (!mounted) return;
      setState(() => _capabilities = caps);
    } on CapabilitiesException {
      if (!mounted) return;
      setState(() => _capabilities = null);
    }
  }

  Future<void> _refresh(OwnerSession session) async {
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      await _resilient.flushPending(session);
      final results = await Future.wait([
        _resilient.listFrames(session),
        _resilient.listHistory(session),
      ]);
      if (!mounted) return;
      setState(() {
        _frames = results[0] as List<FramePreview>;
        _history = results[1] as List<HistoryEntry>;
        _loading = false;
        _questionQueuedNotice = !_resilient.pending.isEmpty;
      });
    } on SessionDataException catch (error) {
      if (!mounted) return;
      setState(() {
        _failure = error.failure;
        _loading = false;
        if (error.failure == SessionDataFailure.unauthorized) {
          _frames = const [];
          _history = const [];
        }
      });
    }
  }

  Future<void> _notifyQuestionSubmitted(
    OwnerSession session,
    String languageCode, {
    required bool voice,
  }) async {
    final publisher = widget.liveKitPublisher;
    if (publisher == null) return;
    final bytes = LiveKitSessionEvents.encodeQuestionSubmitted(
      sessionId: session.sessionId,
      language: languageCode,
      voice: voice,
    );
    await publisher.publishSessionEvent(bytes);
  }

  Future<void> _ask(OwnerSession session, String languageCode) async {
    final text = _questionController.text;
    if (text.trim().isEmpty) return;
    final guard = AnswerLanguageGuard(_capabilities);
    if (!guard.canRequestAnswersIn(languageCode)) return;
    setState(() => _loading = true);
    try {
      final outcome = await _resilient.askQuestionResilient(
        session,
        questionText: text,
        language: languageCode,
      );
      if (!mounted) return;
      switch (outcome) {
        case DeliveredOutcome(:final answer):
          _questionController.clear();
          setState(() {
            _lastAnswer = answer;
            _questionQueuedNotice = false;
          });
          await _notifyQuestionSubmitted(session, languageCode, voice: false);
          await _refresh(session);
        case QueuedOutcome():
          setState(() {
            _loading = false;
            _questionQueuedNotice = true;
            _failure = SessionDataFailure.unavailable;
          });
        case FailedOutcome(:final failure):
          setState(() {
            _failure = failure;
            _loading = false;
          });
          if (failure == SessionDataFailure.unauthorized) {
            _resilient.pending.clear();
          }
        case StillPendingOutcome():
          setState(() {
            _loading = false;
            _questionQueuedNotice = true;
          });
      }
    } on SessionDataException catch (error) {
      if (!mounted) return;
      setState(() {
        _failure = error.failure;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final session = ActiveOwnerSessionScope.read(context);
    final locale = Localizations.localeOf(context).languageCode;
    final answerGuard = AnswerLanguageGuard(_capabilities);
    final answersAllowed = answerGuard.canRequestAnswersIn(locale);
    final answerLanguageCode =
        answersAllowed ? locale : 'en';

    if (session == null && _lastSession != null) {
      _lastSession = null;
      unawaited(_voice.onSessionEnded());
    } else if (session != null && session.sessionId != _lastSession?.sessionId) {
      _lastSession = session;
      if (!session.consent.microphone) {
        unawaited(_voice.onSessionEnded());
      }
    }

    if (session == null) {
      return ScreenLayout(
        children: [
          ScreenHeading(l10n.historyTitle),
          const SizedBox(height: 20),
          PlaceholderCard(
            icon: Icons.history_toggle_off,
            title: l10n.historyPlaceholderTitle,
            body: l10n.historyNoActiveSessionBody,
          ),
        ],
      );
    }

    final voiceRecordEnabled = session.consent.microphone &&
        (_capabilities?.canAskByVoice ?? false) &&
        (_capabilities?.answerProvider == 'local_smol');
    final voiceConfigurationErrors = <String>[
      if (_capabilities != null &&
          _capabilities!.speechToText != ComponentAvailability.ready)
        l10n.voiceSpeechRecognitionNotConfigured,
      if (_capabilities != null &&
          _capabilities!.answerProvider != 'local_smol')
        l10n.voiceAnswerModelNotConfigured,
      if (_capabilities != null && !_capabilities!.voiceQuestionsEnabled)
        l10n.voiceQuestionsNotEnabled,
    ];
    return ScreenLayout(
      children: [
        ScreenHeading(l10n.historyTitle),
        if (widget.liveKitPublisher != null) ...[
          ConnectionStatusBanner(
            liveKitPublisher: widget.liveKitPublisher!,
            apiDegraded: !_resilient.pending.isEmpty,
            pendingQuestions: _resilient.pending.length,
          ),
        ],
        const SizedBox(height: 12),
        Semantics(
          liveRegion: true,
          child: Text(
            l10n.historyActiveSessionLabel(session.sessionId),
            style: Theme.of(context).textTheme.bodyMedium,
          ),
        ),
        const SizedBox(height: 12),
        FilledButton.icon(
          onPressed: _loading ? null : () => _refresh(session),
          icon: const Icon(Icons.refresh),
          label: Text(l10n.historyRefresh),
        ),
        if (_questionQueuedNotice) ...[
          const SizedBox(height: 8),
          Text(
            l10n.historyQuestionQueued,
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
        if (_failure != null) ...[
          const SizedBox(height: 12),
          Text(
            _failureText(l10n, _failure!),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ],
        const SizedBox(height: 20),
        VoiceQuestionPanel(
          session: session,
          controller: _voice,
          sttLanguageCode: locale,
          answerLanguageCode: answerLanguageCode,
          recordEnabled: voiceRecordEnabled,
          configurationError: voiceConfigurationErrors.isEmpty
              ? null
              : voiceConfigurationErrors.join('\n'),
        ),
        const SizedBox(height: 20),
        if (widget.liveKitPublisher != null)
          ValueListenableBuilder<OperatorMessage?>(
            valueListenable: widget.liveKitPublisher!.operatorInboxMessage,
            builder: (context, operatorMsg, _) {
              if (operatorMsg == null) return const SizedBox.shrink();
              return Semantics(
                liveRegion: true,
                child: Card(
                  child: ListTile(
                    title: const Text('Operator message'),
                    subtitle: Text(operatorMsg.text),
                  ),
                ),
              );
            },
          ),
        if (!answersAllowed && locale != 'en') ...[
          Semantics(
            liveRegion: true,
            child: Text(
              l10n.historyAnswerLanguageNotCertified,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
          const SizedBox(height: 12),
        ],
        Text(l10n.historyAskTitle, style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        TextField(
          controller: _questionController,
          decoration: InputDecoration(
            labelText: l10n.historyAskFieldLabel,
            border: const OutlineInputBorder(),
          ),
          textInputAction: TextInputAction.done,
          enabled: answersAllowed,
          onSubmitted: answersAllowed ? (_) => _ask(session, locale) : null,
        ),
        const SizedBox(height: 8),
        FilledButton(
          onPressed: _loading || !answersAllowed ? null : () => _ask(session, locale),
          child: Text(l10n.historyAskSubmit),
        ),
        if (_lastAnswer != null) ...[
          const SizedBox(height: 16),
          Text(l10n.historyLatestAnswer, style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 4),
          Text(_lastAnswer!.answerText),
          Text(
            l10n.historyUncertaintyLabel(_lastAnswer!.answerUncertaintyLevel),
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
        const SizedBox(height: 24),
        Text(l10n.historyFramesSection(_frames.length),
            style: Theme.of(context).textTheme.titleMedium),
        if (_frames.isEmpty)
          Text(l10n.historyFramesEmpty)
        else
          ..._frames.take(10).map(
            (f) => ListTile(
              title: Text(f.detectionPreview.join(', ').isEmpty
                  ? l10n.historyObjectsNone
                  : f.detectionPreview.join(', ')),
              subtitle: Text(
                f.ocrPreview.isEmpty
                    ? l10n.historyTextNone
                    : f.ocrPreview.join(' · '),
              ),
            ),
          ),
        const SizedBox(height: 16),
        Text(l10n.historyAnswersSection(_history.length),
            style: Theme.of(context).textTheme.titleMedium),
        if (_history.isEmpty)
          Text(l10n.historyAnswersEmpty)
        else
          ..._history.take(10).map(
            (h) => ListTile(
              title: Text(h.questionText),
              subtitle: Text(h.answerText),
            ),
          ),
      ],
    );
  }

  String _failureText(AppLocalizations l10n, SessionDataFailure failure) {
    return switch (failure) {
      SessionDataFailure.unauthorized => l10n.historyErrorUnauthorized,
      SessionDataFailure.forbidden => l10n.historyErrorForbidden,
      SessionDataFailure.notConfigured => l10n.settingsConnectionNotConfigured,
      SessionDataFailure.unavailable => l10n.sessionUnavailable,
      SessionDataFailure.rateLimited => l10n.sessionRateLimited,
      SessionDataFailure.sessionMismatch => l10n.historyErrorMismatch,
      SessionDataFailure.notFound => l10n.historyErrorNotFound,
      SessionDataFailure.validationError => l10n.historyErrorValidation,
      SessionDataFailure.unsupportedLanguage => l10n.historyErrorUnsupportedLanguage,
      SessionDataFailure.invalidResponse ||
      SessionDataFailure.viewerGrantLimit => l10n.sessionInvalidResponse,
    };
  }
}
