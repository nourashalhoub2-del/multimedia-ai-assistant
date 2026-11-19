import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../session/owner_session.dart';
import '../speech/voice_question_controller.dart';

class VoiceQuestionPanel extends StatelessWidget {
  const VoiceQuestionPanel({
    required this.session,
    required this.controller,
    required this.sttLanguageCode,
    required this.answerLanguageCode,
    this.recordEnabled = true,
    this.configurationError,
    super.key,
  });

  final OwnerSession session;
  final VoiceQuestionController controller;
  final String sttLanguageCode;
  final String answerLanguageCode;
  final bool recordEnabled;
  final String? configurationError;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final state = controller.state;
    final phase = state.phase;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(l10n.voiceAskTitle, style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        CheckboxListTile(
          value: state.playbackConsent,
          onChanged: session.consent.microphone
              ? (v) => controller.setPlaybackConsent(v ?? false)
              : null,
          title: Text(l10n.voicePlaybackConsent),
          controlAffinity: ListTileControlAffinity.leading,
        ),
        Semantics(
          liveRegion: true,
          child: Row(
            children: [
              if (phase == VoiceQuestionPhase.recording) ...[
                const Icon(Icons.mic, key: Key('voice-listening-mic')),
                const SizedBox(width: 8),
                const Expanded(
                  child: LinearProgressIndicator(
                    key: Key('voice-listening-level'),
                  ),
                ),
                const SizedBox(width: 8),
              ],
              Flexible(child: Text(_statusText(l10n, phase, state.detail))),
            ],
          ),
        ),
        if (configurationError != null) ...[
          const SizedBox(height: 8),
          Text(
            configurationError!,
            key: const Key('voice-configuration-error'),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ],
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: FilledButton.icon(
                key: const Key('voice-record-start'),
                onPressed: !recordEnabled ||
                        phase == VoiceQuestionPhase.recording ||
                        phase == VoiceQuestionPhase.thinking
                    ? null
                    : () => controller.startRecording(session),
                icon: const Icon(Icons.mic),
                label: Text(l10n.voiceRecordStart),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: OutlinedButton.icon(
                key: const Key('voice-record-stop'),
                onPressed: recordEnabled && phase == VoiceQuestionPhase.recording
                    ? () => controller.stopAndSubmit(
                          session,
                          sttLanguageCode,
                          answerLanguageCode: answerLanguageCode,
                        )
                    : null,
                icon: const Icon(Icons.stop),
                label: Text(l10n.voiceRecordStop),
              ),
            ),
          ],
        ),
        TextButton(
          key: const Key('voice-record-cancel'),
          onPressed: phase == VoiceQuestionPhase.recording
              ? controller.cancelRecording
              : null,
          child: Text(l10n.voiceRecordCancel),
        ),
        if (state.lastAnswer != null) ...[
          const SizedBox(height: 12),
          Text(l10n.voiceTranscriptLabel, style: Theme.of(context).textTheme.titleSmall),
          Text(state.lastAnswer!.transcript),
          Text(l10n.historyLatestAnswer, style: Theme.of(context).textTheme.titleSmall),
          Text(state.lastAnswer!.answerText),
          if (state.lastAnswer!.speechError != null)
            Text(
              l10n.voiceSpeechUnavailable(state.lastAnswer!.speechError!),
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
        ],
      ],
    );
  }

  String _statusText(AppLocalizations l10n, VoiceQuestionPhase phase, String? detail) {
    return switch (phase) {
      VoiceQuestionPhase.idle => l10n.voiceStatusIdle,
      VoiceQuestionPhase.recording => l10n.voiceStatusRecording,
      VoiceQuestionPhase.thinking => l10n.voiceStatusUploading,
      VoiceQuestionPhase.success => l10n.voiceStatusSuccess,
      VoiceQuestionPhase.consentRequired => l10n.voiceStatusConsentRequired,
      VoiceQuestionPhase.permissionDenied => l10n.voiceStatusPermissionDenied,
      VoiceQuestionPhase.unavailable => l10n.voiceStatusUnavailable,
      VoiceQuestionPhase.error => l10n.voiceStatusError(detail ?? ''),
    };
  }
}
