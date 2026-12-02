import 'dart:async';

import 'package:flutter/material.dart';

import '../api/resilient_session_data_client.dart';
import '../api/session_data_client.dart';
import '../l10n/app_localizations.dart';
import '../livekit/livekit_publisher.dart';
import '../session/active_owner_session.dart';
import '../session/owner_session.dart';
import '../widgets/assist_controls.dart';
import '../widgets/connection_status_banner.dart';
import '../widgets/screen_layout.dart';

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({
    super.key,
    this.dataClient,
    this.resilientDataClient,
    this.liveKitPublisher,
    this.onOpenAssist,
  });

  final SessionDataClient? dataClient;
  final ResilientSessionDataClient? resilientDataClient;
  final LiveKitPublisherController? liveKitPublisher;
  final VoidCallback? onOpenAssist;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  late final SessionDataClient _client;
  late final ResilientSessionDataClient _resilient;
  bool _loading = false;
  String? _loadedSessionId;
  SessionDataFailure? _failure;
  List<HistoryEntry> _history = const [];
  List<ProactiveAlert> _alerts = const [];

  @override
  void initState() {
    super.initState();
    _client = widget.dataClient ?? SessionDataClient();
    _resilient =
        widget.resilientDataClient ??
        ResilientSessionDataClient(inner: _client);
  }

  Future<void> _refresh(OwnerSession session) async {
    if (_loading) return;
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      await _resilient.flushPending(session);
      final results = await Future.wait([
        _resilient.listHistory(session),
        _client.listProactiveAlerts(session),
      ]);
      if (!mounted) return;
      final history = List<HistoryEntry>.from(results[0] as List<HistoryEntry>)
        ..sort((a, b) => b.createdAt.compareTo(a.createdAt));
      final alerts = List<ProactiveAlert>.from(
        (results[1] as ProactiveAlertBatch).alerts,
      )..sort((a, b) => b.timestamp.compareTo(a.timestamp));
      setState(() {
        _history = history;
        _alerts = alerts;
        _loadedSessionId = session.sessionId;
        _loading = false;
      });
    } on SessionDataException catch (error) {
      if (!mounted) return;
      setState(() {
        _failure = error.failure;
        _loadedSessionId = session.sessionId;
        _loading = false;
      });
    }
  }

  void _clear() {
    setState(() {
      _history = const [];
      _alerts = const [];
      _failure = null;
      _loadedSessionId = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final session = ActiveOwnerSessionScope.read(context);
    if (session != null && session.sessionId != _loadedSessionId && !_loading) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) unawaited(_refresh(session));
      });
    }
    final hasActivity = _history.isNotEmpty || _alerts.isNotEmpty;
    if (session == null && !hasActivity) {
      return ScreenLayout(
        children: [
          ScreenHeading(l10n.historyTitle),
          const SizedBox(height: 20),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Icon(Icons.history, size: 44),
                  const SizedBox(height: 12),
                  Text(
                    l10n.historyEmptyTitle,
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const SizedBox(height: 8),
                  Text(l10n.historyEmptyBody, textAlign: TextAlign.center),
                  const SizedBox(height: 16),
                  Semantics(
                    button: true,
                    hint: l10n.historyOpenAssistHint,
                    child: FilledButton.icon(
                      key: const Key('history-open-assist'),
                      onPressed: withEasyTick(widget.onOpenAssist),
                      icon: const Icon(Icons.photo_camera_outlined),
                      label: Text(l10n.historyOpenAssist),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      );
    }

    return ScreenLayout(
      children: [
        Row(
          children: [
            Expanded(child: ScreenHeading(l10n.historyTitle)),
            if (session == null)
              Tooltip(
                message: l10n.historyClearHint,
                child: IconButton(
                  key: const Key('history-clear'),
                  onPressed: withEasyTick(_clear),
                  tooltip: l10n.historyClear,
                  icon: const Icon(Icons.delete_outline),
                ),
              ),
          ],
        ),
        if (widget.liveKitPublisher != null && session != null)
          ConnectionStatusBanner(
            liveKitPublisher: widget.liveKitPublisher!,
            apiDegraded: !_resilient.pending.isEmpty,
            pendingQuestions: _resilient.pending.length,
          ),
        const SizedBox(height: 12),
        Text(
          session == null
              ? l10n.historyLastSessionLabel
              : l10n.historyActiveSessionLabel(session.sessionId),
          style: Theme.of(context).textTheme.bodyMedium,
        ),
        if (session != null) ...[
          const SizedBox(height: 12),
          FilledButton.icon(
            key: const Key('history-refresh'),
            onPressed: _loading ? null : withEasyTick(() => _refresh(session)),
            icon: _loading
                ? const SizedBox.square(
                    dimension: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.refresh),
            label: Text(l10n.historyRefresh),
          ),
          const SizedBox(height: 4),
          Text(
            l10n.historyRefreshHint,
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
        const SizedBox(height: 24),
        Text(
          l10n.historyAnswersSection(_history.length),
          style: Theme.of(context).textTheme.titleMedium,
        ),
        if (_history.isEmpty)
          Text(l10n.historyAnswersEmpty)
        else
          ..._history.map(
            (item) => ListTile(
              contentPadding: EdgeInsetsDirectional.zero,
              leading: const Icon(Icons.question_answer_outlined),
              title: Text(l10n.historyQuestionLabel(item.questionText)),
              subtitle: Text(
                '${l10n.historyAnswerLabel(item.answerText)}\n${_time(context, item.createdAt)}',
              ),
            ),
          ),
        const SizedBox(height: 16),
        Text(
          l10n.historyWarningsSection(_alerts.length),
          style: Theme.of(context).textTheme.titleMedium,
        ),
        if (_alerts.isEmpty)
          Text(l10n.historyWarningsEmpty)
        else
          ..._alerts.map(
            (alert) => ListTile(
              contentPadding: EdgeInsetsDirectional.zero,
              leading: const Icon(Icons.warning_amber_outlined),
              title: Text(alert.message),
              subtitle: Text(_time(context, alert.timestamp)),
            ),
          ),
      ],
    );
  }

  String _time(BuildContext context, DateTime value) {
    return MaterialLocalizations.of(context).formatTimeOfDay(
      TimeOfDay.fromDateTime(value.toLocal()),
      alwaysUse24HourFormat: MediaQuery.alwaysUse24HourFormatOf(context),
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
      SessionDataFailure.unsupportedLanguage =>
        l10n.historyErrorUnsupportedLanguage,
      SessionDataFailure.invalidResponse ||
      SessionDataFailure.viewerGrantLimit => l10n.sessionInvalidResponse,
    };
  }
}
