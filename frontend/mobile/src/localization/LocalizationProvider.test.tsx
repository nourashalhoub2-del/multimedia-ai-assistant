import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { Pressable, Text } from 'react-native';

import { deviceSpeechService } from '../services/speech';
import { deviceSpeechRecognitionService } from '../services/speechRecognition';
import { LocalizationProvider, useLocalization } from './LocalizationProvider';

jest.mock('expo-speech', () => ({
  getAvailableVoicesAsync: jest.fn(async () => []),
  isSpeakingAsync: jest.fn(async () => false),
  maxSpeechInputLength: 4000,
  speak: jest.fn(),
  stop: jest.fn(async () => undefined),
}));

jest.mock('expo-speech-recognition', () => ({
  ExpoSpeechRecognitionModule: {},
}));

function LanguageSwitch() {
  const { changeLanguage, copy, direction } = useLocalization();
  return (
    <>
      <Text>{copy.settings.title}</Text>
      <Text>{direction}</Text>
      <Pressable accessibilityRole="button" onPress={() => void changeLanguage('ar').catch(() => undefined)}>
        <Text>Arabic</Text>
      </Pressable>
    </>
  );
}

describe('LocalizationProvider', () => {
  beforeEach(() => {
    jest.restoreAllMocks();
  });

  it('defaults to English and stops active speech before switching to Arabic RTL', async () => {
    const abort = jest.spyOn(deviceSpeechRecognitionService, 'abort').mockImplementation(() => undefined);
    jest.spyOn(deviceSpeechRecognitionService, 'isActive', 'get').mockReturnValue(true);
    const stop = jest.spyOn(deviceSpeechService, 'stop').mockResolvedValue(undefined);
    render(
      <LocalizationProvider>
        <LanguageSwitch />
      </LocalizationProvider>,
    );

    expect(screen.getByText('Settings')).toBeOnTheScreen();
    expect(screen.getByText('ltr')).toBeOnTheScreen();
    fireEvent.press(screen.getByRole('button'));

    await waitFor(() => expect(screen.getByText('الإعدادات')).toBeOnTheScreen());
    expect(screen.getByText('rtl')).toBeOnTheScreen();
    expect(abort).toHaveBeenCalledTimes(1);
    expect(stop).toHaveBeenCalledTimes(1);
  });

  it('keeps English when active speech cannot be stopped', async () => {
    jest.spyOn(deviceSpeechRecognitionService, 'isActive', 'get').mockReturnValue(false);
    jest.spyOn(deviceSpeechService, 'stop').mockRejectedValue(new Error('stop failed'));
    render(
      <LocalizationProvider>
        <LanguageSwitch />
      </LocalizationProvider>,
    );

    fireEvent.press(screen.getByRole('button'));

    await waitFor(() => expect(screen.getByText('Settings')).toBeOnTheScreen());
    expect(screen.getByText('ltr')).toBeOnTheScreen();
    expect(screen.queryByText('الإعدادات')).toBeNull();
  });
});
