import 'dart:typed_data';
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/api/voice_question_client.dart';
import 'package:viewsense_flutter/session/owner_session.dart';
import 'package:viewsense_flutter/speech/answer_playback_port.dart';
import 'package:viewsense_flutter/speech/pcm_wav.dart';
import 'package:viewsense_flutter/speech/speech_audio_limits.dart';
import 'package:viewsense_flutter/speech/voice_question_controller.dart';
import 'package:viewsense_flutter/speech/voice_recorder_port.dart';
import 'package:viewsense_flutter/l10n/app_localizations.dart';
import 'package:viewsense_flutter/widgets/voice_question_panel.dart';

void main() {
  test('Arabic voice failures never expose English transport enum names', () {
    for (final failure in VoiceQuestionFailure.values) {
      final message = voiceQuestionErrorMessage(failure, 'ar')!;
      expect(RegExp(r'[\u0600-\u06ff]').hasMatch(message), isTrue);
      expect(RegExp(r'[A-Za-z]').hasMatch(message), isFalse);
    }
    expect(voiceQuestionErrorMessage(VoiceQuestionFailure.rateLimited, 'en'), isNull);
  });

  final sessionWithMic = OwnerSession(
    sessionId: '22222222-2222-4222-8222-222222222222',
    accessToken: 'token',
    expiresAt: DateTime.utc(2030, 1, 1),
    consent: const SessionConsent(
      camera: true,
      microphone: true,
      liveStream: false,
    ),
  );
  final sessionNoMic = OwnerSession(
    sessionId: '33333333-3333-4333-8333-333333333333',
    accessToken: 'token',
    expiresAt: DateTime.utc(2030, 1, 1),
    consent: const SessionConsent(
      camera: true,
      microphone: false,
      liveStream: false,
    ),
  );

  for (final language in ['en', 'ar']) {
    test('selected device $language voice skips server synthesis and ignores returned server audio', () async {
      final playback = _FakePlayback();
      final client = _FakeClient(answer: VoiceAnswer(
        transcript: 'question', answerText: 'Answer.', language: language,
        speechWavBase64: 'AA==',
      ));
      final controller = VoiceQuestionController.test(
        recorder: _FakeRecorder(), client: client, playback: playback,
        useDeviceSpeech: true,
      );
      controller.setPlaybackConsent(true);
      await controller.startRecording(sessionWithMic);
      await controller.stopAndSubmit(sessionWithMic, language);
      expect(client.lastSpeak, isFalse);
      expect(playback.wavCalls, 0);
      expect(playback.spoken, ['$language:Answer.']);
      await controller.dispose();
    });
  }
  test('blocks recording without microphone consent', () async {
    final recorder = _FakeRecorder();
    final controller = VoiceQuestionController.test(
      recorder: recorder,
      client: _FakeClient(),
      playback: _FakePlayback(),
    );
    await controller.startRecording(sessionNoMic);
    expect(controller.state.phase, VoiceQuestionPhase.consentRequired);
    expect(recorder.isRecording, isFalse);
  });

  test('uploads wav after stop', () async {
    final recorder = _FakeRecorder();
    final client = _FakeClient();
    final controller = VoiceQuestionController.test(
      recorder: recorder,
      client: client,
      playback: _FakePlayback(),
    );
    await controller.startRecording(sessionWithMic);
    await controller.stopAndSubmit(sessionWithMic, 'en', speak: false);
    expect(controller.state.phase, VoiceQuestionPhase.success);
    expect(client.lastWav, isNotNull);
    expect(validateWavBytes(Uint8List.fromList(client.lastWav!)), isNull);
  });

  for (final language in ['en', 'ar']) {
    testWidgets('30 second limit preserves $language request languages', (tester) async {
      final client = _FakeClient();
      final controller = VoiceQuestionController.test(
        recorder: _FakeRecorder(), client: client, playback: _FakePlayback());
      await controller.startRecording(sessionWithMic,
          sttLanguageCode: language, answerLanguageCode: language, speak: false);
      await tester.pump(const Duration(seconds: 31));
      await tester.pump();
      expect(client.lastSttLanguage, language);
      expect(client.lastAnswerLanguage, language);
      await controller.dispose();
    });
  }

  for (final (language, answerText) in [
    ('en', 'A bottle is visible.'),
    ('ar', 'توجد زجاجة.'),
  ]) {
    test('uses on-device $language TTS when backend audio is absent', () async {
      final recorder = _FakeRecorder();
      final playback = _FakePlayback();
      final client = _FakeClient(
        answer: VoiceAnswer(
          transcript: 'question',
          answerText: answerText,
          language: language,
          speechError: 'tts_unavailable',
        ),
      );
      final controller = VoiceQuestionController.test(
        recorder: recorder,
        client: client,
        playback: playback,
      );
      controller.setPlaybackConsent(true);

      await controller.startRecording(sessionWithMic);
      await controller.stopAndSubmit(
        sessionWithMic,
        language,
        answerLanguageCode: language,
      );

      expect(playback.spoken, ['$language:$answerText']);
      expect(controller.state.playbackError, isNull);
      expect(controller.state.phase, VoiceQuestionPhase.success);
    });
  }

  test('prefers backend spoken text for the device TTS fallback', () async {
    final playback = _FakePlayback();
    final controller = VoiceQuestionController.test(
      recorder: _FakeRecorder(),
      client: _FakeClient(
        answer: const VoiceAnswer(
          transcript: 'question',
          answerText: 'Long answer.',
          spokenText: 'Short spoken answer.',
          language: 'en',
          speechError: 'tts_unavailable',
        ),
      ),
      playback: playback,
    );
    controller.setPlaybackConsent(true);

    await controller.startRecording(sessionWithMic);
    await controller.stopAndSubmit(sessionWithMic, 'en');

    expect(playback.spoken, ['en:Short spoken answer.']);
  });

  test('keeps the text answer and reports only a device TTS failure', () async {
    final controller = VoiceQuestionController.test(
      recorder: _FakeRecorder(),
      client: _FakeClient(
        answer: const VoiceAnswer(
          transcript: 'question',
          answerText: 'A bottle is visible.',
          language: 'en',
          speechError: 'tts_unavailable',
        ),
      ),
      playback: _FakePlayback(failSpeak: true),
    );
    controller.setPlaybackConsent(true);

    await controller.startRecording(sessionWithMic);
    await controller.stopAndSubmit(sessionWithMic, 'en');

    expect(controller.state.phase, VoiceQuestionPhase.success);
    expect(controller.state.lastAnswer?.answerText, 'A bottle is visible.');
    expect(controller.state.playbackError, 'device_tts_failed');
  });

  test(
    'moves from listening to thinking before showing transcript and answer',
    () async {
      final recorder = _FakeRecorder();
      final client = _BlockingClient();
      final states = <VoiceQuestionPhase>[];
      final controller = VoiceQuestionController.test(
        recorder: recorder,
        client: client,
        playback: _FakePlayback(),
      )..onStateChanged = (state) => states.add(state.phase);

      await controller.startRecording(sessionWithMic);
      final submission = controller.stopAndSubmit(
        sessionWithMic,
        'en',
        speak: false,
      );
      await Future<void>.delayed(Duration.zero);
      expect(controller.state.phase, VoiceQuestionPhase.thinking);
      expect(controller.isBusy, isTrue);
      await controller.stopAndSubmit(sessionWithMic, 'en', speak: false);
      expect(client.calls, 1, reason: 'a repeated submit must not queue duplicate inference');
      client.complete();
      await submission;
      expect(controller.isBusy, isFalse);

      expect(
        states,
        containsAllInOrder([
          VoiceQuestionPhase.recording,
          VoiceQuestionPhase.thinking,
          VoiceQuestionPhase.success,
        ]),
      );
      expect(controller.state.lastAnswer?.transcript, 'where is the bottle');
      expect(controller.state.lastAnswer?.answerText, 'bottle');
    },
  );

  test('an answer arriving while Settings owns audio remains silent', () async {
    final client = _BlockingClient();
    final playback = _FakePlayback();
    var active = true;
    final controller = VoiceQuestionController.test(
      recorder: _FakeRecorder(), client: client, playback: playback,
      useDeviceSpeech: true, canPlay: () => active,
    );
    controller.setPlaybackConsent(true);
    await controller.startRecording(sessionWithMic);
    final pending = controller.stopAndSubmit(sessionWithMic, 'en');
    await Future<void>.delayed(Duration.zero);
    active = false;
    client.complete();
    await pending;
    expect(controller.state.lastAnswer?.answerText, 'bottle');
    expect(playback.spoken, isEmpty);
    expect(controller.isBusy, isFalse);
    await controller.dispose();
  });

  testWidgets(
    'panel shows listening indicator, thinking, transcript, and config error',
    (tester) async {
      final controller = VoiceQuestionController.test(
        recorder: _FakeRecorder(),
        client: _FakeClient(),
        playback: _FakePlayback(),
      );

      Future<void> pump(
        VoiceQuestionState state, {
        String? configurationError,
        String sttLanguageCode = 'en',
        String uiLanguageCode = 'en',
      }) async {
        controller.state = state;
        await tester.pumpWidget(
          MaterialApp(
            locale: Locale(uiLanguageCode),
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: Scaffold(
              body: VoiceQuestionPanel(
                session: sessionWithMic,
                controller: controller,
                sttLanguageCode: sttLanguageCode,
                answerLanguageCode: 'en',
                configurationError: configurationError,
              ),
            ),
          ),
        );
      }

      await pump(const VoiceQuestionState(phase: VoiceQuestionPhase.recording));
      expect(find.text('Listening…'), findsOneWidget);
      expect(find.byKey(const Key('voice-listening-mic')), findsOneWidget);
      expect(find.byKey(const Key('voice-listening-level')), findsOneWidget);

      await pump(const VoiceQuestionState(phase: VoiceQuestionPhase.success,
        lastAnswer: VoiceAnswer(transcript: 'ماذا أمامي؟', answerText: 'أرى كرسيًا.', language: 'ar'),
        playbackError: 'arabic_voice_missing'), sttLanguageCode: 'ar');
      expect(tester.widget<Text>(find.text('أرى كرسيًا.')).textDirection, TextDirection.rtl);
      expect(tester.widget<Text>(find.text('You asked: ماذا أمامي؟')).textDirection, TextDirection.rtl);
      expect(find.textContaining('No installed Arabic phone voice'), findsOneWidget);

      await pump(const VoiceQuestionState(phase: VoiceQuestionPhase.thinking));
      expect(find.text('Thinking…'), findsOneWidget);

      for (final detail in ['rateLimited', 'unknown_internal_error']) {
        await pump(VoiceQuestionState(phase: VoiceQuestionPhase.error, detail: detail),
            sttLanguageCode: 'ar', uiLanguageCode: 'ar');
        expect(find.textContaining(detail), findsNothing);
        expect(find.textContaining(detail == 'rateLimited'
            ? 'يرجى الانتظار' : 'الأسئلة الصوتية غير متاحة'), findsOneWidget);
      }

      await pump(
        const VoiceQuestionState(
          phase: VoiceQuestionPhase.success,
          lastAnswer: VoiceAnswer(
            transcript: 'where is the bottle',
            answerText: 'bottle',
            language: 'en',
          ),
        ),
        configurationError:
            'Speech recognition is not configured on the backend.',
      );
      expect(find.text('You asked: where is the bottle'), findsOneWidget);
      expect(find.text('bottle'), findsOneWidget);
      expect(find.byKey(const Key('voice-answer-card')), findsOneWidget);
      expect(
        find.byKey(const Key('voice-configuration-error')),
        findsOneWidget,
      );

      await pump(
        const VoiceQuestionState(
          phase: VoiceQuestionPhase.success,
          lastAnswer: VoiceAnswer(
            transcript: 'where is the bottle',
            answerText: 'bottle',
            language: 'en',
            speechError: 'tts_unavailable',
          ),
        ),
      );
      expect(
        find.textContaining('Spoken answer audio unavailable'),
        findsNothing,
      );

      await pump(
        const VoiceQuestionState(
          phase: VoiceQuestionPhase.success,
          playbackError: 'device_tts_failed',
          lastAnswer: VoiceAnswer(
            transcript: 'where is the bottle',
            answerText: 'bottle',
            language: 'en',
          ),
        ),
      );
      expect(
        find.text('Phone speech is unavailable. Text answer is still shown.'),
        findsOneWidget,
      );
    },
  );

  test('cancel releases recorder', () async {
    final recorder = _FakeRecorder();
    final controller = VoiceQuestionController.test(
      recorder: recorder,
      client: _FakeClient(),
      playback: _FakePlayback(),
    );
    await controller.startRecording(sessionWithMic);
    await controller.cancelRecording();
    expect(recorder.cancelled, isTrue);
    expect(controller.state.phase, VoiceQuestionPhase.idle);
  });
}

class _FakeRecorder implements VoiceRecorderPort {
  bool cancelled = false;
  bool _recording = false;

  @override
  bool get isRecording => _recording;

  @override
  Future<void> cancel() async {
    cancelled = true;
    _recording = false;
  }

  @override
  Future<bool> hasMicPermission() async => true;

  @override
  Future<void> requestMicPermission() async {}

  @override
  Future<void> start() async {
    _recording = true;
  }

  @override
  Future<Uint8List> stopToPcm() async {
    _recording = false;
    return Uint8List(
      SpeechAudioLimits.sampleRate * SpeechAudioLimits.sampleWidthBytes ~/ 2,
    );
  }
}

class _FakeClient extends VoiceQuestionClient {
  _FakeClient({
    this.answer = const VoiceAnswer(
      transcript: 'hello',
      answerText: 'ok',
      language: 'en',
    ),
  }) : super(apiBaseUrl: 'http://127.0.0.1:8000/api/v1/');

  final VoiceAnswer answer;
  List<int>? lastWav;
  String? lastSttLanguage;
  String? lastAnswerLanguage;
  bool? lastSpeak;

  @override
  Future<VoiceAnswer> askWithWav(
    OwnerSession session, {
    required List<int> wavBytes,
    required String sttLanguageCode,
    String answerLanguageCode = 'en',
    bool speak = true,
  }) async {
    lastWav = wavBytes;
    lastSttLanguage = sttLanguageCode;
    lastAnswerLanguage = answerLanguageCode;
    lastSpeak = speak;
    return answer;
  }
}

class _BlockingClient extends VoiceQuestionClient {
  _BlockingClient() : super(apiBaseUrl: 'http://127.0.0.1:8000/api/v1/');

  final Completer<VoiceAnswer> _answer = Completer<VoiceAnswer>();
  int calls = 0;

  void complete() => _answer.complete(
    const VoiceAnswer(
      transcript: 'where is the bottle',
      answerText: 'bottle',
      language: 'en',
    ),
  );

  @override
  Future<VoiceAnswer> askWithWav(
    OwnerSession session, {
    required List<int> wavBytes,
    required String sttLanguageCode,
    String answerLanguageCode = 'en',
    bool speak = true,
  }) {
    calls++;
    return _answer.future;
  }
}

class _FakePlayback implements AnswerPlaybackPort {
  _FakePlayback({this.failSpeak = false});

  final bool failSpeak;
  final List<String> spoken = [];
  int wavCalls = 0;

  @override
  bool get isPlaying => false;

  @override
  Future<void> playWav(Uint8List wav) async { wavCalls++; }

  @override
  Future<void> speakText(String text, {required String languageCode}) async {
    if (failSpeak) throw StateError('device tts unavailable');
    spoken.add('$languageCode:$text');
  }

  @override
  Future<void> stop() async {}
}
