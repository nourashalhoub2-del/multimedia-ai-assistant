import 'package:flutter/material.dart';

import '../livekit/livekit_publisher.dart';
import '../l10n/app_localizations.dart';

/// Honest API / LiveKit status (Task 62). Never implies delivery or live stream when disconnected.
class ConnectionStatusBanner extends StatelessWidget {
  const ConnectionStatusBanner({
    super.key,
    required this.liveKitPublisher,
    this.apiDegraded = false,
    this.pendingQuestions = 0,
  });

  final LiveKitPublisherController liveKitPublisher;
  final bool apiDegraded;
  final int pendingQuestions;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final phase = liveKitPublisher.phase;
    String? message;
    Color? color;

    if (phase == LiveKitPublisherPhase.connected) {
      message = l10n.connectionLiveStreamActive;
      color = Colors.green.shade800;
    } else if (phase == LiveKitPublisherPhase.reconnecting ||
        liveKitPublisher.isRecovering) {
      message = l10n.connectionLiveStreamReconnecting;
      color = Colors.orange.shade900;
    } else if (phase == LiveKitPublisherPhase.error) {
      message = l10n.connectionLiveStreamError;
      color = Theme.of(context).colorScheme.error;
    }

    if (apiDegraded) {
      message = l10n.connectionApiDegraded(pendingQuestions);
      color ??= Colors.orange.shade900;
    }

    if (message == null) return const SizedBox.shrink();

    return Semantics(
      liveRegion: true,
      child: Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(
          message,
          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: color),
        ),
      ),
    );
  }
}