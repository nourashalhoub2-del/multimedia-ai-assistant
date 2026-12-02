import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../session/owner_session.dart';
import '../api/voice_question_client.dart';
import '../speech/voice_question_controller.dart';
import 'assist_controls.dart';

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
    final status = voiceStatusText(l10n, phase, state.detail);
    final answer = state.lastAnswer;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (status != null)
          Semantics(liveRegion: true, child: Text(status)),
        if (configurationError != null) ...[
          const SizedBox(height: 8),
          Text(
            configurationError!,
            key: const Key('voice-configuration-error'),
            style: Theme.of(context).textTheme.bodyMedium,
          ),
        ],
        const SizedBox(height: 12),
        Center(
          child: AskButton(
            session: session,
            controller: controller,
            sttLanguageCode: sttLanguageCode,
            answerLanguageCode: answerLanguageCode,
            recordEnabled: recordEnabled,
            speakAnswers: speakAnswers,
            onDark: false,
          ),
        ),
        if (answer != null) ...[
          const SizedBox(height: 12),
          AnswerCard(
            key: const Key('voice-answer-card'),
            question: '${l10n.voiceTranscriptLabel} ${answer.transcript}',
            questionDirection: sttLanguageCode.startsWith('ar')
                ? TextDirection.rtl
                : TextDirection.ltr,
            answer: answer.answerText,
            answerDirection: answer.language.startsWith('ar')
                ? TextDirection.rtl
                : TextDirection.ltr,
            error: voicePlaybackErrorText(l10n, state.playbackError),
          ),
        ],
      ],
    );
  }
}

/// Spoken-answer playback problem, or `null`.
String? voicePlaybackErrorText(AppLocalizations l10n, String? playbackError) {
  if (playbackError == null) return null;
  return playbackError == 'arabic_voice_missing'
      ? l10n.voiceArabicVoiceMissing
      : l10n.voiceDeviceTtsUnavailable;
}

/// Status line for phases not shown on the Ask button itself (Listening and
/// Thinking are shown on the button). `null` when there is nothing to say.
String? voiceStatusText(
  AppLocalizations l10n,
  VoiceQuestionPhase phase,
  String? detail, {
  bool includeIdle = true,
}) {
  return switch (phase) {
    VoiceQuestionPhase.recording || VoiceQuestionPhase.thinking => null,
    VoiceQuestionPhase.idle => includeIdle ? l10n.voiceStatusIdle : null,
    VoiceQuestionPhase.success => includeIdle ? l10n.voiceStatusSuccess : null,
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

String? _failureText(AppLocalizations l10n, String? detail) {
  final failure = VoiceQuestionFailure.values
      .where((f) => f.name == detail)
      .firstOrNull;
  if (failure == null) return null;
  return voiceQuestionErrorMessage(failure, l10n.localeName);
}
