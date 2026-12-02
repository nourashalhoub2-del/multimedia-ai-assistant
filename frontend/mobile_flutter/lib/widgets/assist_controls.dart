import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../l10n/app_localizations.dart';
import '../platform/warning_haptics.dart';
import '../session/owner_session.dart';
import '../speech/voice_question_controller.dart';
import '../theme/app_colors.dart';
import '../theme/app_theme.dart';

/// Whether Easy mode is on, kept in sync with AppPreferences by AppShell, so
/// any button can give the Easy mode tick without access to the preferences.
final ValueNotifier<bool> easyModeHaptics = ValueNotifier<bool>(false);

/// Haptic tick for a button press in Easy mode: the system click plus a short
/// (~20 ms) vibration as a reliable fallback (the click is often muted).
void assistTick(bool enabled) {
  if (!enabled) return;
  HapticFeedback.selectionClick();
  SystemWarningHaptics.tick();
}

/// [assistTick] when Easy mode is on.
void easyTick() => assistTick(easyModeHaptics.value);

/// Wraps a callback so it ticks first in Easy mode.
VoidCallback? withEasyTick(VoidCallback? action) =>
    action == null ? null : () { easyTick(); action(); };

ValueChanged<T>? withEasyTickValue<T>(ValueChanged<T>? action) =>
    action == null ? null : (T value) { easyTick(); action(value); };

/// Adds a TalkBack hint to a button, merged into the button's own node so it
/// is read together with the button's label.
class WithHint extends StatelessWidget {
  const WithHint({super.key, required this.hint, required this.child});

  final String hint;
  final Widget child;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Semantics(hint: hint, child: child),
  );
}

/// The "Hold to ask" voice button. Shows Listening / Thinking on itself.
///
/// Hold to record and release to send; a tap (or a TalkBack double tap)
/// starts, and a second one stops and sends.
class AskButton extends StatelessWidget {
  const AskButton({
    super.key,
    required this.session,
    required this.controller,
    required this.sttLanguageCode,
    required this.answerLanguageCode,
    this.recordEnabled = true,
    this.speakAnswers = true,
    this.easy = false,
    this.easyHeight = 200,
    this.onDark = true,
    this.compactLabel = false,
  });

  /// Smaller label for a narrow Easy mode Ask (landscape, beside the buttons).
  final bool compactLabel;

  final OwnerSession session;
  final VoiceQuestionController controller;
  final String sttLanguageCode;
  final String answerLanguageCode;
  final bool recordEnabled;
  final bool speakAnswers;

  /// Easy mode: a huge full-width button instead of the round one.
  final bool easy;
  final double easyHeight;

  /// Drawn over the camera image (white label under the round button).
  final bool onDark;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final colors = Theme.of(context).colorScheme;
    final phase = controller.state.phase;
    final recording = phase == VoiceQuestionPhase.recording;
    final thinking = phase == VoiceQuestionPhase.thinking;
    final canStart = recordEnabled && !thinking && !recording;

    Future<void> start() async {
      assistTick(easy);
      controller.setPlaybackConsent(speakAnswers);
      await controller.startRecording(
        session,
        sttLanguageCode: sttLanguageCode,
        answerLanguageCode: answerLanguageCode,
        speak: speakAnswers,
      );
    }

    Future<void> stop() {
      assistTick(easy);
      return controller.stopAndSubmit(
        session,
        sttLanguageCode,
        answerLanguageCode: answerLanguageCode,
        speak: speakAnswers,
      );
    }

    final label = recording
        ? l10n.voiceStatusRecording
        : thinking
        ? l10n.voiceStatusUploading
        : l10n.voiceHoldToAsk;
    final background = recording
        ? colors.secondary
        : canStart || thinking
        ? colors.primary
        : Theme.of(context).disabledColor;
    final foreground = recording ? colors.onSecondary : colors.onPrimary;

    final Widget glyph = thinking
        ? SizedBox.square(
            dimension: easy ? 48 : 32,
            child: CircularProgressIndicator(strokeWidth: 3, color: foreground),
          )
        : Icon(
            recording ? Icons.mic : Icons.mic_none_rounded,
            key: recording ? const Key('voice-listening-mic') : null,
            color: foreground,
            size: easy ? 64 : 40,
          );
    final level = recording
        ? const SizedBox(
            width: 72,
            child: LinearProgressIndicator(key: Key('voice-listening-level')),
          )
        : null;

    final Widget visual;
    if (easy) {
      // Keeps its huge size at every text size; grows only if a very large
      // label needs more room (never clips).
      // Full width with the glyph and label centred on it (also in RTL and at
      // Extra large text); the label wraps rather than being cut.
      visual = AnimatedContainer(
        key: const Key('voice-ask-easy'),
        duration: const Duration(milliseconds: 150),
        width: double.infinity,
        alignment: Alignment.center,
        constraints: BoxConstraints(minHeight: easyHeight),
        padding: const EdgeInsets.all(AppSpace.m),
        decoration: BoxDecoration(
          color: background,
          borderRadius: BorderRadius.circular(28),
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          crossAxisAlignment: CrossAxisAlignment.center,
          mainAxisSize: MainAxisSize.min,
          children: [
            glyph,
            const SizedBox(height: AppSpace.s),
            // A narrow Ask (landscape, side by side) uses a smaller heading
            // so a long label (Arabic) still fits without being cut.
            Text(
              label,
              key: const Key('voice-ask-label'),
              textAlign: TextAlign.center,
              maxLines: 4,
              overflow: TextOverflow.ellipsis,
              style: (compactLabel
                      ? Theme.of(context).textTheme.titleLarge
                      : Theme.of(context).textTheme.headlineSmall)
                  ?.copyWith(color: foreground, fontWeight: FontWeight.w800),
            ),
            if (level != null) ...[const SizedBox(height: AppSpace.s), level],
          ],
        ),
      );
    } else {
      visual = Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          AnimatedContainer(
            duration: const Duration(milliseconds: 150),
            width: 88,
            height: 88,
            decoration: BoxDecoration(
              color: background,
              shape: BoxShape.circle,
              border: Border.all(color: Colors.white, width: 3),
            ),
            child: Center(child: glyph),
          ),
          const SizedBox(height: AppSpace.s),
          // Wraps onto at most two lines, then ellipsizes; the full label is
          // in the Semantics node below.
          SizedBox(
            width: 104,
            child: Text(
              label,
              textAlign: TextAlign.center,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.labelLarge?.copyWith(
                color: onDark ? Colors.white : colors.onSurface,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
          if (level != null) ...[const SizedBox(height: AppSpace.s), level],
        ],
      );
    }

    return Semantics(
      button: true,
      enabled: canStart || recording,
      liveRegion: true,
      label: recording
          ? l10n.voiceRecordStop
          : thinking
          ? l10n.voiceStatusUploading
          : l10n.voiceHoldToAsk,
      hint: l10n.voiceHoldToAskHint,
      excludeSemantics: true,
      child: GestureDetector(
        key: const Key('voice-hold-to-ask'),
        behavior: HitTestBehavior.opaque,
        onTap: recording
            ? stop
            : canStart
            ? start
            : null,
        onLongPressStart: canStart ? (_) => start() : null,
        onLongPressEnd: recordEnabled
            ? (_) {
                if (controller.state.phase == VoiceQuestionPhase.recording) {
                  stop();
                }
              }
            : null,
        child: visual,
      ),
    );
  }
}

/// A labelled control floating over the camera (icon above a short label).
/// In easy mode it becomes a large filled button with the label beside the
/// icon. Never icon-only: every button shows and speaks its name.
class AssistActionButton extends StatelessWidget {
  const AssistActionButton({
    super.key,
    required this.icon,
    required this.label,
    required this.hint,
    required this.onPressed,
    this.busy = false,
    this.danger = false,
    this.easy = false,
    this.semanticLabel,
  });

  final IconData icon;
  final String label;
  final String hint;
  final VoidCallback? onPressed;
  final bool busy;
  final bool danger;
  final bool easy;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final enabled = onPressed != null && !busy;
    void press() {
      assistTick(easy);
      onPressed?.call();
    }

    final Color fill = danger
        ? colors.error
        : easy
        ? colors.primaryContainer
        : Colors.white.withValues(alpha: 0.14);
    final Color ink = danger
        ? colors.onError
        : easy
        ? colors.onPrimaryContainer
        : Colors.white;
    final iconWidget = busy
        ? SizedBox.square(
            dimension: 24,
            child: CircularProgressIndicator(strokeWidth: 2.5, color: ink),
          )
        : Icon(icon, color: ink.withValues(alpha: enabled ? 1 : 0.5), size: 28);
    final text = Text(
      label,
      textAlign: TextAlign.center,
      maxLines: 2,
      overflow: TextOverflow.ellipsis,
      style:
          (easy
                  ? Theme.of(context).textTheme.titleLarge
                  : Theme.of(context).textTheme.labelLarge)
              ?.copyWith(
                color: ink.withValues(alpha: enabled ? 1 : 0.6),
                fontWeight: FontWeight.w700,
              ),
    );

    return Semantics(
      button: true,
      enabled: enabled,
      label: semanticLabel ?? label,
      hint: hint,
      excludeSemantics: true,
      child: Material(
        color: fill,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(kCardRadius),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: enabled ? press : null,
          child: ConstrainedBox(
            constraints: BoxConstraints(
              minHeight: easy ? 72 : kMinTouchTarget + 8,
              minWidth: kMinTouchTarget + 8,
            ),
            child: Padding(
              padding: const EdgeInsets.all(AppSpace.s),
              child: easy
                  ? Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        iconWidget,
                        const SizedBox(width: AppSpace.s),
                        Flexible(child: text),
                      ],
                    )
                  : Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        iconWidget,
                        const SizedBox(height: AppSpace.s),
                        text,
                      ],
                    ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Small connection chip at the top of the camera (Live / Connecting / …).
/// Screen readers hear [semanticLabel] as a live region.
class StatusChip extends StatelessWidget {
  const StatusChip({
    super.key,
    required this.text,
    required this.semanticLabel,
    required this.icon,
    required this.dotColor,
  });

  final String text;
  final String semanticLabel;
  final IconData icon;
  final Color dotColor;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: semanticLabel,
      liveRegion: true,
      excludeSemantics: true,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: kOverlayScrim,
          borderRadius: BorderRadius.circular(20),
        ),
        child: Padding(
          padding: const EdgeInsetsDirectional.symmetric(
            horizontal: AppSpace.m,
            vertical: AppSpace.s,
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Icon(icon, color: dotColor, size: 18),
              const SizedBox(width: AppSpace.s),
              Flexible(
                child: Text(
                  text,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.labelLarge?.copyWith(
                    color: Colors.white,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Neutral information message shown over the camera (never red).
class OverlayNotice extends StatelessWidget {
  const OverlayNotice({
    super.key,
    required this.icon,
    required this.text,
    this.title,
    this.action,
  });

  final IconData icon;
  final String? title;
  final String text;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Semantics(
      liveRegion: true,
      container: true,
      child: Card(
        child: Padding(
          padding: const EdgeInsetsDirectional.all(AppSpace.m),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  ExcludeSemantics(
                    child: Icon(icon, color: theme.colorScheme.primary),
                  ),
                  const SizedBox(width: AppSpace.s),
                  Expanded(
                    child: MergeSemantics(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          if (title != null)
                            Text(title!, style: theme.textTheme.titleMedium),
                          Text(
                            text,
                            style: theme.textTheme.bodyMedium?.copyWith(
                              color: theme.colorScheme.onSurface,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
              if (action != null) ...[
                const SizedBox(height: AppSpace.s),
                action!,
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// Answer card: "You asked: …" and the answer, with Repeat and Close.
/// It is a live region, so TalkBack reads a new answer automatically.
class AnswerCard extends StatelessWidget {
  const AnswerCard({
    super.key,
    required this.question,
    required this.answer,
    this.questionDirection,
    this.answerDirection,
    this.error,
    this.onRepeat,
    this.onClose,
    this.easy = false,
  });

  final String question;
  final String answer;
  final TextDirection? questionDirection;
  final TextDirection? answerDirection;
  final String? error;
  final VoidCallback? onRepeat;
  final VoidCallback? onClose;
  final bool easy;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    return Semantics(
      liveRegion: true,
      container: true,
      child: Card(
        child: Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(16, 12, 16, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                question,
                textDirection: questionDirection,
                textAlign: TextAlign.start,
                style: theme.textTheme.titleSmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: AppSpace.s),
              Text(
                answer,
                textDirection: answerDirection,
                textAlign: TextAlign.start,
                style:
                    (easy
                            ? theme.textTheme.headlineSmall
                            : theme.textTheme.titleMedium)
                        ?.copyWith(color: theme.colorScheme.onSurface),
              ),
              if (error != null) ...[
                const SizedBox(height: AppSpace.s),
                Text(error!, style: theme.textTheme.bodyMedium),
              ],
              if (onRepeat != null || onClose != null) ...[
                const SizedBox(height: AppSpace.s),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: [
                    if (onRepeat != null)
                      Flexible(
                        child: WithHint(
                          hint: l10n.answerRepeatHint,
                          child: TextButton.icon(
                            key: const Key('answer-repeat'),
                            onPressed: () {
                              assistTick(easy);
                              onRepeat!();
                            },
                            icon: const Icon(Icons.replay),
                            label: Text(
                              l10n.answerRepeat,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ),
                    const Spacer(),
                    if (onClose != null)
                      Flexible(
                        child: WithHint(
                          hint: l10n.answerCloseHint,
                          child: TextButton.icon(
                            key: const Key('answer-close'),
                            onPressed: () {
                              assistTick(easy);
                              onClose!();
                            },
                            icon: const Icon(Icons.close),
                            label: Text(
                              l10n.answerClose,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
