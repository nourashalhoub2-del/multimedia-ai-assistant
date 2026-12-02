import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import '../api/voice_question_client.dart';
import '../session/owner_session.dart';
import 'answer_playback.dart';
import 'answer_playback_port.dart';
import 'pcm_wav.dart';
import 'record_voice_recorder.dart';
import 'voice_recorder_port.dart';
import '../diagnostics/warning_diagnostics.dart';

export 'record_voice_recorder.dart' show VoiceRecorderException;
export 'voice_recorder_port.dart' show VoiceRecorderFailure;

enum VoiceQuestionPhase {
  idle,
  recording,
  thinking,
  success,
  unavailable,
  error,
  consentRequired,
  permissionDenied,
}

class VoiceQuestionState {
  const VoiceQuestionState({
    this.phase = VoiceQuestionPhase.idle,
    this.detail,
    this.lastAnswer,
    this.playbackConsent = false,
    this.playbackError,
  });

  final VoiceQuestionPhase phase;
  final String? detail;
  final VoiceAnswer? lastAnswer;
  final bool playbackConsent;
  final String? playbackError;

  VoiceQuestionState copyWith({
    VoiceQuestionPhase? phase,
    String? detail,
    VoiceAnswer? lastAnswer,
    bool? playbackConsent,
    String? playbackError,
    bool clearAnswer = false,
    bool clearPlaybackError = false,
  }) {
    return VoiceQuestionState(
      phase: phase ?? this.phase,
      detail: detail,
      lastAnswer: clearAnswer ? null : (lastAnswer ?? this.lastAnswer),
      playbackConsent: playbackConsent ?? this.playbackConsent,
      playbackError: clearPlaybackError
          ? null
          : (playbackError ?? this.playbackError),
    );
  }
}

/// Consent-gated record → upload → optional playback (Task 35).
class VoiceQuestionController {
  VoiceQuestionController({
    VoiceRecorderPort? recorder,
    VoiceQuestionClient? client,
    AnswerPlaybackPort? playback,
    this.useDeviceSpeech = false,
    this.canPlay,
    this._maxRecord = const Duration(seconds: 30),
  }) : _recorder = recorder ?? RecordVoiceRecorder(),
       _client = client ?? VoiceQuestionClient(),
       _playback = playback ?? AnswerPlayback(),
       _ownPlayback = playback == null;

  final VoiceRecorderPort _recorder;
  final VoiceQuestionClient _client;
  final AnswerPlaybackPort _playback;
  /// The mobile app uses its selected voice and skips server synthesis.
  final bool useDeviceSpeech;
  final bool Function()? canPlay;
  final Duration _maxRecord;
  final bool _ownPlayback;
  Timer? _maxTimer;
  bool _submitting = false;

  VoiceQuestionController.test({
    required this._recorder,
    required this._client,
    required this._playback,
    this.useDeviceSpeech = false,
    this.canPlay,
  }) : _maxRecord = const Duration(seconds: 30),
       _ownPlayback = false;

  VoiceQuestionState state = const VoiceQuestionState();
  bool get isPlaying => _playback.isPlaying;
  bool get isBusy => _submitting || isPlaying || state.phase == VoiceQuestionPhase.recording;
  void Function(VoiceQuestionState)? onStateChanged;

  void _emit(VoiceQuestionState next) {
    state = next;
    onStateChanged?.call(next);
  }

  bool _micConsent(OwnerSession session) => session.consent.microphone;

  Future<void> startRecording(OwnerSession session, {
    String sttLanguageCode = 'en',
    String answerLanguageCode = 'en',
    bool speak = true,
  }) async {
    if (!_micConsent(session)) {
      _emit(state.copyWith(phase: VoiceQuestionPhase.consentRequired));
      return;
    }
    await _playback.stop();
    try {
      await _recorder.requestMicPermission();
      await _recorder.start();
      _maxTimer?.cancel();
      _maxTimer = Timer(
        _maxRecord,
        () => unawaited(stopAndSubmit(session, sttLanguageCode,
            answerLanguageCode: answerLanguageCode, speak: speak)),
      );
      _emit(
        state.copyWith(
          phase: VoiceQuestionPhase.recording,
          detail: null,
          clearPlaybackError: true,
        ),
      );
    } on VoiceRecorderException catch (e) {
      if (e.failure == VoiceRecorderFailure.permissionDenied) {
        _emit(state.copyWith(phase: VoiceQuestionPhase.permissionDenied));
      } else {
        _emit(
          state.copyWith(
            phase: VoiceQuestionPhase.error,
            detail: e.failure.name,
          ),
        );
      }
    } on Object {
      _emit(state.copyWith(phase: VoiceQuestionPhase.unavailable));
    }
  }

  Future<void> cancelRecording() async {
    _maxTimer?.cancel();
    await _recorder.cancel();
    _emit(state.copyWith(phase: VoiceQuestionPhase.idle, detail: null));
  }

  Future<void> stopAndSubmit(
    OwnerSession session,
    String sttLanguageCode, {
    String answerLanguageCode = 'en',
    bool speak = true,
  }) async {
    if (_submitting) return;
    if (state.phase != VoiceQuestionPhase.recording &&
        state.phase != VoiceQuestionPhase.thinking) {
      if (!_recorder.isRecording) return;
    }
    _maxTimer?.cancel();
    _submitting = true;
    _emit(state.copyWith(phase: VoiceQuestionPhase.thinking));
    try {
      final pcm = await _recorder.stopToPcm();
      final wav = pcmToWav(pcm);
      final invalid = validateWavBytes(wav);
      if (invalid != null) {
        _emit(
          state.copyWith(phase: VoiceQuestionPhase.error, detail: invalid.name),
        );
        return;
      }
      if (!_client.isConfigured) {
        _emit(
          state.copyWith(
            phase: VoiceQuestionPhase.unavailable,
            detail: 'not_configured',
          ),
        );
        return;
      }
      final requestClock = Stopwatch()..start();
      final answer = await _client.askWithWav(
        session,
        wavBytes: wav,
        sttLanguageCode: sttLanguageCode,
        answerLanguageCode: answerLanguageCode,
        speak: speak && state.playbackConsent && !useDeviceSpeech,
      );
      warningDiagnostic('voice_answer_ready elapsed_ms=${requestClock.elapsedMilliseconds} device_speech=$useDeviceSpeech');
      _emit(
        state.copyWith(
          phase: VoiceQuestionPhase.success,
          lastAnswer: answer,
          clearPlaybackError: true,
        ),
      );
      if (speak && state.playbackConsent && (canPlay?.call() ?? true)) {
        try {
          await _playAnswer(answer, answer.language);
        } on ArabicVoiceUnavailable {
          _emit(state.copyWith(playbackError: 'arabic_voice_missing'));
        } on Object {
          _emit(state.copyWith(playbackError: 'device_tts_failed'));
        }
      }
    } on VoiceQuestionException catch (e) {
      final phase = switch (e.failure) {
        VoiceQuestionFailure.unavailable ||
        VoiceQuestionFailure.routeDisabled => VoiceQuestionPhase.unavailable,
        _ => VoiceQuestionPhase.error,
      };
      _emit(state.copyWith(phase: phase, detail: e.failure.name));
      final message = voiceNotUnderstoodMessage(e.failure, sttLanguageCode);
      if (message != null && (canPlay?.call() ?? true)) {
        try {
          await _playback.speakText(message, languageCode: sttLanguageCode);
        } on Object {
          // The message is still shown on screen.
        }
      }
    } on VoiceRecorderException catch (e) {
      _emit(
        state.copyWith(phase: VoiceQuestionPhase.error, detail: e.failure.name),
      );
    } on Object {
      _emit(state.copyWith(phase: VoiceQuestionPhase.unavailable));
    } finally {
      _submitting = false;
      onStateChanged?.call(state);
    }
  }

  Future<void> _playAnswer(VoiceAnswer answer, String languageCode) async {
    final b64 = answer.speechWavBase64;
    if (!useDeviceSpeech && b64 != null && b64.isNotEmpty) {
      try {
        final wav = Uint8List.fromList(base64Decode(b64));
        await _playback.playWav(wav);
        return;
      } on Object {
        // Fall through to TTS when Piper bytes are invalid.
      }
    }
    final fallbackText = (answer.spokenText ?? '').trim().isNotEmpty
        ? answer.spokenText!
        : answer.answerText;
    await _playback.speakText(fallbackText, languageCode: languageCode);
  }

  void setPlaybackConsent(bool value) {
    if (!value) unawaited(_playback.stop());
    _emit(state.copyWith(playbackConsent: value));
  }

  Future<void> onSessionEnded() async {
    _maxTimer?.cancel();
    await _recorder.cancel();
    await _playback.stop();
    _emit(const VoiceQuestionState());
  }

  Future<void> dispose() async {
    await onSessionEnded();
    if (_ownPlayback && _playback is AnswerPlayback) {
      await _playback.dispose();
    }
  }
}

/// Spoken + on-screen message when the question was not understood, in the app language.
/// Returns null for other failures.
String? voiceNotUnderstoodMessage(VoiceQuestionFailure failure, String languageCode) {
  final arabic = languageCode.toLowerCase().startsWith('ar');
  switch (failure) {
    case VoiceQuestionFailure.languageMismatch:
      return arabic
          ? 'عذرًا، لم أفهم. يرجى التحدث بالعربية.'
          : "Sorry, I couldn't understand. Please speak English.";
    case VoiceQuestionFailure.notUnderstood:
      return arabic
          ? 'عذرًا، لم أفهم. يرجى المحاولة مرة أخرى.'
          : "Sorry, I couldn't understand. Please try again.";
    default:
      return null;
  }
}

/// Localize transport failures without showing internal enum names to listeners.
String? voiceQuestionErrorMessage(VoiceQuestionFailure failure, String languageCode) {
  final understood = voiceNotUnderstoodMessage(failure, languageCode);
  if (understood != null || !languageCode.toLowerCase().startsWith('ar')) {
    return understood;
  }
  return switch (failure) {
    VoiceQuestionFailure.unauthorized || VoiceQuestionFailure.notFound ||
    VoiceQuestionFailure.sessionMismatch => 'انتهت الجلسة أو تعذر الوصول إليها. يرجى بدء جلسة جديدة.',
    VoiceQuestionFailure.forbidden => 'يرجى التحقق من موافقة الميكروفون والكاميرا ثم المحاولة مجدداً.',
    VoiceQuestionFailure.rateLimited => 'يرجى الانتظار قليلاً قبل طرح سؤال آخر.',
    VoiceQuestionFailure.validationError => 'تعذر معالجة التسجيل. يرجى تسجيل السؤال مرة أخرى.',
    _ => 'الأسئلة الصوتية غير متاحة حالياً. تحقق من الاتصال ثم حاول مجدداً.',
  };
}
