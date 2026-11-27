import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../session/owner_session.dart';
import '../api/voice_question_client.dart';
import '../speech/voice_question_controller.dart';

class VoiceQuestionPanel extends StatelessWidget {
  const VoiceQuestionPanel({
    required this.session,
    required this.controller,
    required this.sttLanguageCode,
    required this.answerLanguageCode,
    this.recordEnabled = true,
    this.speakAnswers = true,
    this.configurationError,
    super.key,
  });

  final OwnerSession session;
  final VoiceQuestionController controller;
  final String sttLanguageCode;
  final String answerLanguageCode;
  final bool recordEnabled;
  final bool speakAnswers;
  final String? configurationError;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final state = controller.state;
    final phase = state.phase;
    final canStart =
        recordEnabled &&
        phase != VoiceQuestionPhase.thinking &&
        phase != VoiceQuestionPhase.recording;

    Future<void> start() async {
      controller.setPlaybackConsent(speakAnswers);
      await controller.startRecording(session,
          sttLanguageCode: sttLanguageCode,
          answerLanguageCode: answerLanguageCode, speak: speakAnswers);
    }

    Future<void> stop() => controller.stopAndSubmit(
      session,
      sttLanguageCode,
      answerLanguageCode: answerLanguageCode,
      speak: speakAnswers,
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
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
              if (phase != VoiceQuestionPhase.recording)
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
        const SizedBox(height: 12),
        Semantics(
          button: true,
          enabled: canStart || phase == VoiceQuestionPhase.recording,
          label: phase == VoiceQuestionPhase.recording
              ? l10n.voiceRecordStop
              : l10n.voiceHoldToAsk,
          hint: l10n.voiceHoldToAskHint,
          child: GestureDetector(
            key: const Key('voice-hold-to-ask'),
            onTap: phase == VoiceQuestionPhase.recording
                ? stop
                : canStart
                ? start
                : null,
            onLongPressStart: canStart ? (_) => start() : null,
            onLongPressEnd: recordEnabled
                ? (_) {
                    if (controller.state.phase ==
                        VoiceQuestionPhase.recording) {
                      stop();
                    }
                  }
                : null,
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 150),
              constraints: const BoxConstraints(minHeight: 72),
              decoration: BoxDecoration(
                color: phase == VoiceQuestionPhase.recording
                    ? Theme.of(context).colorScheme.secondary
                    : canStart
                    ? Theme.of(context).colorScheme.primary
                    : Theme.of(context).disabledColor,
                borderRadius: BorderRadius.circular(24),
              ),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(
                    phase == VoiceQuestionPhase.recording
                        ? Icons.stop_circle_outlined
                        : Icons.mic,
                    color: Colors.white,
                    size: 32,
                  ),
                  const SizedBox(width: 12),
                  Flexible(
                    child: Text(
                      phase == VoiceQuestionPhase.recording
                          ? l10n.voiceStatusRecording
                          : l10n.voiceHoldToAsk,
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.titleMedium?.copyWith(
                        color: Colors.white,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
        if (state.lastAnswer != null) ...[
          const SizedBox(height: 12),
          Card(
            key: const Key('voice-answer-card'),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    '${l10n.voiceTranscriptLabel} ${state.lastAnswer!.transcript}',
                    textDirection: sttLanguageCode.startsWith('ar') ? TextDirection.rtl : TextDirection.ltr,
                    textAlign: TextAlign.start,
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                  const SizedBox(height: 8),
                  Text(state.lastAnswer!.answerText,
                    textDirection: state.lastAnswer!.language.startsWith('ar') ? TextDirection.rtl : TextDirection.ltr,
                    textAlign: TextAlign.start),
                  if (state.playbackError != null)
                    Text(
                      state.playbackError == 'arabic_voice_missing'
                          ? l10n.voiceArabicVoiceMissing : l10n.voiceDeviceTtsUnavailable,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }

  String? _failureText(AppLocalizations l10n, String? detail) {
    final failure = VoiceQuestionFailure.values
        .where((f) => f.name == detail)
        .firstOrNull;
    if (failure == null) return null;
    return voiceQuestionErrorMessage(failure, l10n.localeName);
  }

  String _statusText(
    AppLocalizations l10n,
    VoiceQuestionPhase phase,
    String? detail,
  ) {
    return switch (phase) {
      VoiceQuestionPhase.idle => l10n.voiceStatusIdle,
      VoiceQuestionPhase.recording => l10n.voiceStatusRecording,
      VoiceQuestionPhase.thinking => l10n.voiceStatusUploading,
      VoiceQuestionPhase.success => l10n.voiceStatusSuccess,
      VoiceQuestionPhase.consentRequired => l10n.voiceStatusConsentRequired,
      VoiceQuestionPhase.permissionDenied => l10n.voiceStatusPermissionDenied,
      VoiceQuestionPhase.unavailable => l10n.voiceStatusUnavailable,
      VoiceQuestionPhase.error =>
        _failureText(l10n, detail) ??
            (l10n.localeName.startsWith('ar')
                ? l10n.voiceStatusUnavailable
                : l10n.voiceStatusError(detail ?? '')),
    };
  }
}
