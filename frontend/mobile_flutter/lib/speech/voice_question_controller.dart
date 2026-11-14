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

export 'record_voice_recorder.dart' show VoiceRecorderException;
export 'voice_recorder_port.dart' show VoiceRecorderFailure;

enum VoiceQuestionPhase {
  idle,
  recording,
  uploading,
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
  });

  final VoiceQuestionPhase phase;
  final String? detail;
  final VoiceAnswer? lastAnswer;
  final bool playbackConsent;

  VoiceQuestionState copyWith({
    VoiceQuestionPhase? phase,
    String? detail,
    VoiceAnswer? lastAnswer,
    bool? playbackConsent,
    bool clearAnswer = false,
  }) {
    return VoiceQuestionState(
      phase: phase ?? this.phase,
      detail: detail,
      lastAnswer: clearAnswer ? null : (lastAnswer ?? this.lastAnswer),
      playbackConsent: playbackConsent ?? this.playbackConsent,
    );
  }
}

/// Consent-gated record → upload → optional playback (Task 35).
class VoiceQuestionController {
  VoiceQuestionController({
    VoiceRecorderPort? recorder,
    VoiceQuestionClient? client,
    AnswerPlaybackPort? playback,
    Duration maxRecord = const Duration(seconds: 30),
  })  : _recorder = recorder ?? RecordVoiceRecorder(),
        _client = client ?? VoiceQuestionClient(),
        _playback = playback ?? AnswerPlayback(),
        _maxRecord = maxRecord,
        _ownPlayback = playback == null;

  final VoiceRecorderPort _recorder;
  final VoiceQuestionClient _client;
  final AnswerPlaybackPort _playback;
  final Duration _maxRecord;
  final bool _ownPlayback;
  Timer? _maxTimer;

  VoiceQuestionController.test({
    required VoiceRecorderPort recorder,
    required VoiceQuestionClient client,
    required AnswerPlaybackPort playback,
  })  : _recorder = recorder,
        _client = client,
        _playback = playback,
        _maxRecord = const Duration(seconds: 30),
        _ownPlayback = false;

  VoiceQuestionState state = const VoiceQuestionState();
  void Function(VoiceQuestionState)? onStateChanged;

  void _emit(VoiceQuestionState next) {
    state = next;
    onStateChanged?.call(next);
  }

  bool _micConsent(OwnerSession session) => session.consent.microphone;

  Future<void> startRecording(OwnerSession session) async {
    if (!_micConsent(session)) {
      _emit(state.copyWith(phase: VoiceQuestionPhase.consentRequired));
      return;
    }
    await _playback.stop();
    try {
      await _recorder.requestMicPermission();
      await _recorder.start();
      _maxTimer?.cancel();
      _maxTimer = Timer(_maxRecord, () => unawaited(stopAndSubmit(session, 'en')));
      _emit(state.copyWith(phase: VoiceQuestionPhase.recording, detail: null));
    } on VoiceRecorderException catch (e) {
      if (e.failure == VoiceRecorderFailure.permissionDenied) {
        _emit(state.copyWith(phase: VoiceQuestionPhase.permissionDenied));
      } else {
        _emit(state.copyWith(phase: VoiceQuestionPhase.error, detail: e.failure.name));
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
    if (state.phase != VoiceQuestionPhase.recording &&
        state.phase != VoiceQuestionPhase.uploading) {
      if (!_recorder.isRecording) return;
    }
    _maxTimer?.cancel();
    _emit(state.copyWith(phase: VoiceQuestionPhase.uploading));
    try {
      final pcm = await _recorder.stopToPcm();
      final wav = pcmToWav(pcm);
      final invalid = validateWavBytes(wav);
      if (invalid != null) {
        _emit(state.copyWith(phase: VoiceQuestionPhase.error, detail: invalid.name));
        return;
      }
      if (!_client.isConfigured) {
        _emit(state.copyWith(phase: VoiceQuestionPhase.unavailable, detail: 'not_configured'));
        return;
      }
      final answer = await _client.askWithWav(
        session,
        wavBytes: wav,
        sttLanguageCode: sttLanguageCode,
        answerLanguageCode: answerLanguageCode,
        speak: speak && state.playbackConsent,
      );
      _emit(state.copyWith(phase: VoiceQuestionPhase.success, lastAnswer: answer));
      if (state.playbackConsent) {
        await _playAnswer(answer, answer.language);
      }
    } on VoiceQuestionException catch (e) {
      final phase = switch (e.failure) {
        VoiceQuestionFailure.unavailable || VoiceQuestionFailure.routeDisabled =>
          VoiceQuestionPhase.unavailable,
        _ => VoiceQuestionPhase.error,
      };
      _emit(state.copyWith(phase: phase, detail: e.failure.name));
    } on VoiceRecorderException catch (e) {
      _emit(state.copyWith(phase: VoiceQuestionPhase.error, detail: e.failure.name));
    } on Object {
      _emit(state.copyWith(phase: VoiceQuestionPhase.unavailable));
    }
  }

  Future<void> _playAnswer(VoiceAnswer answer, String languageCode) async {
    final b64 = answer.speechWavBase64;
    if (b64 != null && b64.isNotEmpty) {
      try {
        final wav = Uint8List.fromList(base64Decode(b64));
        await _playback.playWav(wav);
        return;
      } on Object {
        // Fall through to TTS when Piper bytes are invalid.
      }
    }
    if (answer.speechError != null && (answer.spokenText ?? '').isNotEmpty) {
      await _playback.speakText(answer.spokenText!, languageCode: languageCode);
    }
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
