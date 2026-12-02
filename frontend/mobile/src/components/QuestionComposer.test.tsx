import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { useIsFocused } from '@react-navigation/native';
import { AppState, Linking, Pressable, Text, type AppStateStatus } from 'react-native';

import type {
  RecognitionCallbacks,
  RecognitionPermission,
  SpeechRecognitionClient,
} from '../services/speechRecognition';
import { DeviceSpeechService } from '../services/speech';
import { LocalizationProvider, useLocalization } from '../localization/LocalizationProvider';
import { QuestionComposer } from './QuestionComposer';

jest.mock('expo-speech-recognition', () => ({
  ExpoSpeechRecognitionModule: {},
}));

jest.mock('expo-speech', () => ({
  getAvailableVoicesAsync: jest.fn(async () => []),
  isSpeakingAsync: jest.fn(async () => false),
  maxSpeechInputLength: 4000,
  speak: jest.fn(),
  stop: jest.fn(async () => undefined),
}));

jest.mock('@react-navigation/native', () => ({
  ...jest.requireActual<typeof import('@react-navigation/native')>(
    '@react-navigation/native',
  ),
  useIsFocused: jest.fn(),
}));

const granted: RecognitionPermission = {
  canAskAgain: true,
  granted: true,
  status: 'granted',
};
const requestable: RecognitionPermission = {
  canAskAgain: true,
  granted: false,
  status: 'undetermined',
};
const blocked: RecognitionPermission = {
  canAskAgain: false,
  granted: false,
  status: 'denied',
};

function createService(initialPermission = requestable) {
  let callbacks: RecognitionCallbacks | undefined;
  let active = false;
  const service: SpeechRecognitionClient = {
    get isActive() {
      return active;
    },
    abort: jest.fn(),
    getPermission: jest.fn(async () => initialPermission),
    requestPermission: jest.fn(async () => granted),
    start: jest.fn((nextCallbacks: RecognitionCallbacks) => {
      active = true;
      callbacks = nextCallbacks;
    }),
    stop: jest.fn(),
  };

  return {
    callbacks: () => callbacks,
    service,
    setActive: (value: boolean) => {
      active = value;
    },
  };
}

describe('QuestionComposer', () => {
  beforeEach(() => {
    jest.restoreAllMocks();
    jest.mocked(useIsFocused).mockReturnValue(true);
    Object.defineProperty(AppState, 'currentState', {
      configurable: true,
      value: 'active',
      writable: true,
    });
  });

  it('does not prompt automatically and starts only after user activation', async () => {
    const fake = createService();
    render(<QuestionComposer service={fake.service} />);

    await screen.findByText(
      'Microphone access is needed only when you start listening.',
    );
    expect(fake.service.requestPermission).not.toHaveBeenCalled();
    expect(fake.service.start).not.toHaveBeenCalled();

    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.requestPermission).toHaveBeenCalledTimes(1));
    expect(fake.service.start).toHaveBeenCalledTimes(1);

    act(() => fake.callbacks()?.onStart());
    expect(screen.getByText('Listening for English speech.')).toBeOnTheScreen();
    act(() => fake.callbacks()?.onResult('Recognized test words'));
    expect(screen.getByDisplayValue('Recognized test words')).toBeOnTheScreen();

    fireEvent.press(screen.getByRole('button', { name: 'Stop listening' }));
    expect(fake.service.stop).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Stopping listening.')).toBeOnTheScreen();
  });

  it('shows settings after denial and refreshes permission on return', async () => {
    let appStateListener: ((state: AppStateStatus) => void) | undefined;
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, listener) => {
      appStateListener = listener;
      return { remove: jest.fn() };
    });
    jest.spyOn(Linking, 'openSettings').mockResolvedValue(undefined);
    const fake = createService(blocked);
    const getPermission = jest.mocked(fake.service.getPermission);

    render(<QuestionComposer service={fake.service} />);
    const settingsButton = await screen.findByRole('button', {
      name: 'Open settings for microphone permission',
    });
    fireEvent.press(settingsButton);
    expect(Linking.openSettings).toHaveBeenCalledTimes(1);

    getPermission.mockResolvedValue(granted);
    act(() => appStateListener?.('active'));
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: 'Start listening' }).props
          .accessibilityState,
      ).toEqual(expect.objectContaining({ disabled: false })),
    );
  });

  it.each(['navigation', 'background', 'unmount', 'device speech'] as const)(
    'does not start after pending permission completes following %s',
    async (interruption) => {
      let resolvePermission!: (permission: RecognitionPermission) => void;
      let appStateListener: ((state: AppStateStatus) => void) | undefined;
      jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, listener) => {
        appStateListener = listener;
        return { remove: jest.fn() };
      });
      const fake = createService(granted);
      const view = render(<QuestionComposer service={fake.service} />);
      await screen.findByText('Ready to listen when you choose.');
      jest.mocked(fake.service.getPermission).mockReturnValueOnce(
        new Promise((resolve) => {
          resolvePermission = resolve;
        }),
      );

      fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
      if (interruption === 'navigation') {
        jest.mocked(useIsFocused).mockReturnValue(false);
        view.rerender(<QuestionComposer service={fake.service} />);
      } else if (interruption === 'background') {
        act(() => appStateListener?.('background'));
      } else if (interruption === 'unmount') {
        view.unmount();
      } else {
        view.rerender(
          <QuestionComposer outputSpeechActive service={fake.service} />,
        );
      }

      await act(async () => resolvePermission(granted));
      expect(fake.service.start).not.toHaveBeenCalled();
    },
  );

  it('retains existing text without a result and replaces it on a non-empty result', async () => {
    const fake = createService(granted);
    render(<QuestionComposer service={fake.service} />);
    await screen.findByText('Ready to listen when you choose.');

    const transcript = screen.getByLabelText('Question');
    fireEvent.changeText(transcript, 'Keep this previous question');
    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.start).toHaveBeenCalledTimes(1));
    act(() => fake.callbacks()?.onStart());
    fake.setActive(false);
    act(() => fake.callbacks()?.onEnd());
    expect(
      screen.getByDisplayValue('Keep this previous question'),
    ).toBeOnTheScreen();

    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.start).toHaveBeenCalledTimes(2));
    act(() => fake.callbacks()?.onStart());
    fake.setActive(false);
    act(() => fake.callbacks()?.onError('noSpeech'));
    act(() => fake.callbacks()?.onEnd());
    expect(
      screen.getByDisplayValue('Keep this previous question'),
    ).toBeOnTheScreen();

    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.start).toHaveBeenCalledTimes(3));
    act(() => fake.callbacks()?.onStart());
    expect(screen.getByLabelText('Question').props.editable).toBe(false);
    act(() => fake.callbacks()?.onResult('A new recognized question'));
    expect(
      screen.getByDisplayValue('A new recognized question'),
    ).toBeOnTheScreen();
  });

  it('blocks recognition during device speech and aborts on background', async () => {
    let appStateListener: ((state: AppStateStatus) => void) | undefined;
    jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, listener) => {
      appStateListener = listener;
      return { remove: jest.fn() };
    });
    const fake = createService(granted);
    const view = render(
      <QuestionComposer outputSpeechActive service={fake.service} />,
    );
    await screen.findByText('Stop device speech before starting speech input.');
    expect(
      screen.getByLabelText(
        'Question input status: Stop device speech before starting speech input.',
      ),
    ).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Start listening' }).props
        .accessibilityState,
    ).toEqual(expect.objectContaining({ disabled: true }));

    view.rerender(<QuestionComposer service={fake.service} />);
    fireEvent.changeText(
      screen.getByLabelText('Question'),
      'Keep this cancelled question',
    );
    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.start).toHaveBeenCalledTimes(1));
    act(() => fake.callbacks()?.onStart());
    act(() => appStateListener?.('background'));

    expect(fake.service.abort).toHaveBeenCalledTimes(1);
    expect(
      screen.getByText('Stopping listening.'),
    ).toBeOnTheScreen();
    fake.setActive(false);
    act(() => fake.callbacks()?.onEnd());
    expect(
      screen.getByDisplayValue('Keep this cancelled question'),
    ).toBeOnTheScreen();
    expect(
      screen.getByText('Listening stopped. Start again when you are ready.'),
    ).toBeOnTheScreen();
  });

  it('aborts recognition when Home loses focus', async () => {
    const fake = createService(granted);
    const view = render(<QuestionComposer service={fake.service} />);
    await screen.findByText('Ready to listen when you choose.');
    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.start).toHaveBeenCalledTimes(1));

    jest.mocked(useIsFocused).mockReturnValue(false);
    view.rerender(<QuestionComposer service={fake.service} />);
    expect(fake.service.abort).toHaveBeenCalledTimes(1);
    fake.setActive(false);
    act(() => fake.callbacks()?.onEnd());
    expect(
      screen.getByText('Listening stopped. Start again when you are ready.'),
    ).toBeOnTheScreen();
  });

  it('keeps error and button state accurate through the following end event', async () => {
    const fake = createService(granted);
    render(<QuestionComposer service={fake.service} />);
    await screen.findByText('Ready to listen when you choose.');
    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.start).toHaveBeenCalledTimes(1));
    act(() => fake.callbacks()?.onStart());
    act(() =>
      fake.callbacks()?.onError('noSpeech'),
    );

    expect(
      screen.getByRole('button', { name: 'Start listening' }).props
        .accessibilityState,
    ).toEqual(expect.objectContaining({ disabled: true }));
    expect(
      screen.getByRole('button', { name: 'Stop listening' }).props
        .accessibilityState,
    ).toEqual(expect.objectContaining({ disabled: true }));

    fake.setActive(false);
    act(() => fake.callbacks()?.onEnd());
    expect(
      screen.getByText('No speech was recognized. Try again when you are ready.'),
    ).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Start listening' }).props
        .accessibilityState,
    ).toEqual(expect.objectContaining({ disabled: false }));
    expect(screen.getByLabelText('Question').props.editable).toBe(true);
  });

  it('does not replace an idle status when navigation changes without a session', async () => {
    const fake = createService(granted);
    const view = render(<QuestionComposer service={fake.service} />);
    await screen.findByText('Ready to listen when you choose.');
    jest.mocked(useIsFocused).mockReturnValue(false);
    view.rerender(<QuestionComposer service={fake.service} />);

    expect(screen.getByText('Ready to listen when you choose.')).toBeOnTheScreen();
  });

  it('translates a stored recognition error when the interface language changes', async () => {
    const fake = createService(granted);
    render(
      <LocalizationProvider>
        <QuestionComposer service={fake.service} />
        <LanguageSwitch />
      </LocalizationProvider>,
    );
    await screen.findByText('Ready to listen when you choose.');
    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    await waitFor(() => expect(fake.service.start).toHaveBeenCalledTimes(1));
    act(() => fake.callbacks()?.onStart());
    fake.setActive(false);
    act(() => fake.callbacks()?.onError('noSpeech'));
    act(() => fake.callbacks()?.onEnd());
    expect(
      screen.getByText('No speech was recognized. Try again when you are ready.'),
    ).toBeOnTheScreen();

    await act(async () => fireEvent.press(screen.getByTestId('switch-ar')));
    expect(
      await screen.findByText('لم يتم التعرّف على كلام. حاول مجددًا عندما تكون جاهزًا.'),
    ).toBeOnTheScreen();
  });

  it('returns to a recoverable idle state if device speech starts during permission checking', async () => {
    let resolvePermission!: (permission: RecognitionPermission) => void;
    const fake = createService(granted);
    const outputService = new DeviceSpeechService();
    let outputActive = false;
    jest.spyOn(outputService, 'isActive', 'get').mockImplementation(() => outputActive);
    render(<QuestionComposer outputService={outputService} service={fake.service} />);
    await screen.findByText('Ready to listen when you choose.');
    jest.mocked(fake.service.getPermission).mockReturnValueOnce(
      new Promise((resolve) => {
        resolvePermission = resolve;
      }),
    );

    fireEvent.press(screen.getByRole('button', { name: 'Start listening' }));
    outputActive = true;
    await act(async () => resolvePermission(granted));

    expect(fake.service.start).not.toHaveBeenCalled();
    expect(
      screen.getByText('Stop device speech before starting speech input.'),
    ).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Start listening' }).props.accessibilityState,
    ).toEqual(expect.objectContaining({ disabled: true }));
  });
});

function LanguageSwitch() {
  const { changeLanguage } = useLocalization();
  return (
    <Pressable onPress={() => void changeLanguage('ar')} testID="switch-ar">
      <Text>Arabic</Text>
    </Pressable>
  );
}
