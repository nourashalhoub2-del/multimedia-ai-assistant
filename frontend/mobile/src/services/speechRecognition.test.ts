import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { ExpoSpeechRecognitionModule } from 'expo-speech-recognition';

import { DeviceSpeechRecognitionService } from './speechRecognition';

type Listener = (event?: any) => void;

const mockListeners = new Map<string, Set<Listener>>();
const mockListenerHistory = new Map<string, Listener[]>();

jest.mock('expo-speech-recognition', () => ({
  ExpoSpeechRecognitionModule: {
    abort: jest.fn(),
    addListener: jest.fn((event: string, listener: Listener) => {
      const activeListeners = mockListeners.get(event) ?? new Set<Listener>();
      activeListeners.add(listener);
      mockListeners.set(event, activeListeners);
      const history = mockListenerHistory.get(event) ?? [];
      history.push(listener);
      mockListenerHistory.set(event, history);
      return { remove: jest.fn(() => activeListeners.delete(listener)) };
    }),
    getPermissionsAsync: jest.fn(),
    isRecognitionAvailable: jest.fn(() => true),
    requestPermissionsAsync: jest.fn(),
    start: jest.fn(),
    stop: jest.fn(),
  },
}));

function emit(event: string, value?: unknown) {
  [...(mockListeners.get(event) ?? [])].forEach((listener) => listener(value));
}

function callbacks(onResult = jest.fn()) {
  return {
    onEnd: jest.fn(),
    onError: jest.fn(),
    onResult,
    onStart: jest.fn(),
  };
}

describe('DeviceSpeechRecognitionService sessions', () => {
  beforeEach(() => {
    mockListeners.clear();
    mockListenerHistory.clear();
    jest.clearAllMocks();
    jest.mocked(ExpoSpeechRecognitionModule.isRecognitionAvailable).mockReturnValue(true);
  });

  it('drains cancellation before restart and ignores events while draining', () => {
    const service = new DeviceSpeechRecognitionService();
    const first = callbacks();
    const second = callbacks();

    service.start(first);
    service.abort();
    emit('result', {
      isFinal: false,
      results: [{ transcript: 'late old text' }],
    });

    expect(first.onResult).not.toHaveBeenCalled();
    expect(() => service.start(second)).toThrow('alreadyActive');

    emit('end');
    expect(first.onEnd).toHaveBeenCalledTimes(1);
    expect(service.isActive).toBe(false);

    service.start(second);
    emit('result', {
      isFinal: false,
      results: [{ transcript: 'current text' }],
    });
    expect(second.onResult).toHaveBeenCalledWith('current text');

    const removedOldResultListener = mockListenerHistory.get('result')?.[0];
    removedOldResultListener?.({
      isFinal: false,
      results: [{ transcript: 'very late old text' }],
    });
    expect(second.onResult).toHaveBeenCalledTimes(1);
  });

  it('stays active through error, ends cleanly, and can restart', () => {
    const service = new DeviceSpeechRecognitionService();
    const first = callbacks();

    service.start(first);
    emit('error', { error: 'no-speech', message: 'No speech' });
    expect(first.onError).toHaveBeenCalledWith('noSpeech');
    expect(service.isActive).toBe(true);
    expect(() => service.start(callbacks())).toThrow('alreadyActive');

    emit('end');
    expect(first.onEnd).toHaveBeenCalledTimes(1);
    expect(service.isActive).toBe(false);
    expect(() => service.start(callbacks())).not.toThrow();
  });

  it('uses Lebanese Arabic and returns a stable unsupported-language code', () => {
    const service = new DeviceSpeechRecognitionService();
    const session = callbacks();

    service.start(session, 'ar');

    expect(ExpoSpeechRecognitionModule.start).toHaveBeenCalledWith(
      expect.objectContaining({ lang: 'ar-LB' }),
    );
    emit('error', { error: 'language-not-supported' });
    expect(session.onError).toHaveBeenCalledWith('language');
  });
});
