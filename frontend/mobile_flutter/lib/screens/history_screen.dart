import 'dart:async';

import 'package:flutter/material.dart';

import '../api/resilient_session_data_client.dart';
import '../api/session_data_client.dart';
import '../l10n/app_localizations.dart';
import '../session/active_owner_session.dart';
import '../session/owner_session.dart';
import '../livekit/livekit_publisher.dart';
import '../widgets/placeholder_card.dart';
import '../widgets/screen_layout.dart';
import '../widgets/connection_status_banner.dart';

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({
    super.key,
    this.dataClient,
    this.resilientDataClient,
    this.liveKitPublisher,
  });

  final SessionDataClient? dataClient;
  final ResilientSessionDataClient? resilientDataClient;
  final LiveKitPublisherController? liveKitPublisher;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  late final ResilientSessionDataClient _resilient =
      widget.resilientDataClient ??
      ResilientSessionDataClient(inner: widget.dataClient);
  bool _loading = false;

  SessionDataFailure? _failure;
  List<FramePreview> _frames = const [];
  List<HistoryEntry> _history = const [];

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

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final session = ActiveOwnerSessionScope.read(context);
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
        if (_failure != null) ...[
          const SizedBox(height: 12),
          Text(
            _failureText(l10n, _failure!),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ],
        const SizedBox(height: 24),
        Text(
          l10n.historyFramesSection(_frames.length),
          style: Theme.of(context).textTheme.titleMedium,
        ),
        if (_frames.isEmpty)
          Text(l10n.historyFramesEmpty)
        else
          ..._frames
              .take(10)
              .map(
                (f) => ListTile(
                  title: Text(
                    f.detectionPreview.join(', ').isEmpty
                        ? l10n.historyObjectsNone
                        : f.detectionPreview.join(', '),
                  ),
                  subtitle: Text(
                    f.ocrPreview.isEmpty
                        ? l10n.historyTextNone
                        : f.ocrPreview.join(' · '),
                  ),
                ),
              ),
        const SizedBox(height: 16),
        Text(
          l10n.historyAnswersSection(_history.length),
          style: Theme.of(context).textTheme.titleMedium,
        ),
        if (_history.isEmpty)
          Text(l10n.historyAnswersEmpty)
        else
          ..._history
              .take(10)
              .map(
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
      SessionDataFailure.unsupportedLanguage =>
        l10n.historyErrorUnsupportedLanguage,
      SessionDataFailure.invalidResponse ||
      SessionDataFailure.viewerGrantLimit => l10n.sessionInvalidResponse,
    };
  }
}
