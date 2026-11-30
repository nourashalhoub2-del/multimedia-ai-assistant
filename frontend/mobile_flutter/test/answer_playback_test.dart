import 'dart:async';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:viewsense_flutter/speech/answer_playback.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const tts = MethodChannel('flutter_tts');

  for (final failure in [
    'error',
    'missing completion',
    'hung start',
    'stream error',
  ]) {
    test('WAV $failure releases busy and a later playback completes', () async {
      final player = _Player();
      final playback = AnswerPlayback(
        player: player,
        playbackTimeout: const Duration(milliseconds: 30),
      );
      player.onPlay = () async {
        if (failure == 'error') throw StateError('play failed');
        if (failure == 'hung start') await Completer<void>().future;
        if (failure == 'stream error') {
          player.completed.addError(StateError('stream failed'));
        }
      };
      await expectLater(
        playback.playWav(Uint8List(0)),
        throwsA(anyOf(isA<TimeoutException>(), isA<StateError>())),
      );
      expect(playback.isPlaying, isFalse);
      expect(player.completed.hasListener, isFalse);
      player.onPlay = () async => player.completed.add(null);
      await playback.playWav(Uint8List(0));
      expect(playback.isPlaying, isFalse);
      await player.completed.close();
    });
  }

  test(
    'stop cancels a missing WAV completion and does not reset a newer playback',
    () async {
      final player = _Player();
      final playback = AnswerPlayback(player: player);
      final first = playback.playWav(Uint8List(0));
      await Future<void>.delayed(Duration.zero);
      expect(playback.isPlaying, isTrue);
      await playback.stop();
      await first;
      final second = playback.playWav(Uint8List(0));
      await Future<void>.delayed(Duration.zero);
      expect(playback.isPlaying, isTrue);
      player.completed.add(null);
      await second;
      expect(playback.isPlaying, isFalse);
      await player.completed.close();
    },
  );

  for (final failure in ['error', 'hang']) {
    test('TTS $failure releases busy and permits the next warning', () async {
      var fail = true;
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(tts, (call) async {
            if (call.method == 'speak' && fail) {
              if (failure == 'error') {
                throw PlatformException(code: 'tts_failed');
              }
              return Completer<Object?>().future;
            }
            if (call.method == 'getDefaultEngine') return 'test.engine';
            return 1;
          });
      final playback = AnswerPlayback(
        playbackTimeout: const Duration(milliseconds: 30),
      );
      await expectLater(
        playback.speakText('Door ahead.', languageCode: 'en'),
        throwsA(anything),
      );
      expect(playback.isPlaying, isFalse);
      fail = false;
      await playback.speakText('Wall close ahead.', languageCode: 'en');
      expect(playback.isPlaying, isFalse);
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(tts, null);
    });
  }
}

class _Player implements AudioPlayer {
  final completed = StreamController<void>.broadcast(sync: true);
  Future<void> Function()? onPlay;
  @override
  Stream<void> get onPlayerComplete => completed.stream;
  @override
  Future<void> play(
    Source source, {
    double? volume,
    double? balance,
    AudioContext? ctx,
    Duration? position,
    PlayerMode? mode,
  }) async => onPlay?.call();
  @override
  Future<void> stop() async {}
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}
