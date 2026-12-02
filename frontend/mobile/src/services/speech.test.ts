import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import * as Speech from 'expo-speech';

import { DeviceSpeechService } from './speech';

jest.mock('expo-speech', () => ({
  getAvailableVoicesAsync: jest.fn(),
  isSpeakingAsync: jest.fn(async () => false),
  maxSpeechInputLength: 4000,
  speak: jest.fn(),
  stop: jest.fn(async () => undefined),
}));

const callbacks = {
  onDone: jest.fn(),
  onError: jest.fn(),
  onStart: jest.fn(),
  onStopped: jest.fn(),
};

describe('DeviceSpeechService languages', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('selects an installed Arabic voice for the Lebanese Arabic locale', async () => {
    jest.mocked(Speech.getAvailableVoicesAsync).mockResolvedValue([
      { identifier: 'arabic-voice', language: 'ar-SA', name: 'Arabic' } as Speech.Voice,
    ]);
    const service = new DeviceSpeechService();

    await service.speak({ ...callbacks, language: 'ar-LB', text: 'مرحبًا', uiLanguage: 'ar' });

    expect(Speech.speak).toHaveBeenCalledWith(
      'مرحبًا',
      expect.objectContaining({ language: 'ar-LB', voice: 'arabic-voice' }),
    );
  });

  it('reports an honest Arabic error when no Arabic voice is installed', async () => {
    jest.mocked(Speech.getAvailableVoicesAsync).mockResolvedValue([
      { identifier: 'english-voice', language: 'en-US', name: 'English' } as Speech.Voice,
    ]);
    const service = new DeviceSpeechService();

    await expect(
      service.speak({ ...callbacks, language: 'ar-LB', text: 'مرحبًا', uiLanguage: 'ar' }),
    ).rejects.toEqual(
      expect.objectContaining({
        code: 'language-unavailable',
        message: 'لا يدعم أي صوت مثبت اللغة المحددة.',
      }),
    );
  });

  it('prevents overlapping speech while voice validation is pending', async () => {
    let resolveVoices!: (voices: Speech.Voice[]) => void;
    jest.mocked(Speech.getAvailableVoicesAsync).mockReturnValue(
      new Promise((resolve) => {
        resolveVoices = resolve;
      }),
    );
    const service = new DeviceSpeechService();
    const first = service.speak({ ...callbacks, language: 'en-US', text: 'First' });

    await expect(
      service.speak({ ...callbacks, language: 'en-US', text: 'Second' }),
    ).rejects.toEqual(expect.objectContaining({ code: 'already-speaking' }));

    resolveVoices([
      { identifier: 'english-voice', language: 'en-US', name: 'English' } as Speech.Voice,
    ]);
    await first;
    expect(Speech.speak).toHaveBeenCalledTimes(1);
  });

  it('stops active speech and ignores a late native completion callback', async () => {
    jest.mocked(Speech.getAvailableVoicesAsync).mockResolvedValue([
      { identifier: 'english-voice', language: 'en-US', name: 'English' } as Speech.Voice,
    ]);
    const service = new DeviceSpeechService();
    await service.speak({ ...callbacks, language: 'en-US', text: 'Read this' });
    const options = jest.mocked(Speech.speak).mock.calls[0]?.[1];

    await service.stop();
    options?.onDone?.();

    expect(Speech.stop).toHaveBeenCalledTimes(1);
    expect(callbacks.onDone).not.toHaveBeenCalled();
    expect(service.isActive).toBe(false);
  });

  it('reports a localized native output error and becomes recoverable', async () => {
    jest.mocked(Speech.getAvailableVoicesAsync).mockResolvedValue([
      { identifier: 'arabic-voice', language: 'ar-LB', name: 'Arabic' } as Speech.Voice,
    ]);
    const service = new DeviceSpeechService();
    await service.speak({ ...callbacks, language: 'ar-LB', text: 'مرحبًا', uiLanguage: 'ar' });
    const options = jest.mocked(Speech.speak).mock.calls[0]?.[1];

    options?.onError?.(new Error('native failure'));

    expect(callbacks.onError).toHaveBeenCalledWith('تعذّر على الجهاز نطق النص.');
    expect(service.isActive).toBe(false);
  });
});
