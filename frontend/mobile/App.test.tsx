import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react-native';
import { AccessibilityInfo, StyleSheet } from 'react-native';
import { Camera, type PermissionStatus } from 'expo-camera';

import App from './App';
import { getHealth } from './src/api/health';

jest.mock('./src/api/health', () => ({
  ...jest.requireActual<typeof import('./src/api/health')>('./src/api/health'),
  getHealth: jest.fn(),
}));

jest.mock('expo-camera', () => ({
  Camera: {
    getCameraPermissionsAsync: jest.fn(),
    requestCameraPermissionsAsync: jest.fn(),
  },
  CameraView: () => null,
}));

jest.mock('expo-status-bar', () => ({
  StatusBar: () => null,
}));

jest.mock('expo-speech', () => ({
  getAvailableVoicesAsync: jest.fn(async () => []),
  isSpeakingAsync: jest.fn(async () => false),
  maxSpeechInputLength: 4000,
  speak: jest.fn(),
  stop: jest.fn(async () => undefined),
}));

jest.mock('expo-speech-recognition', () => ({
  ExpoSpeechRecognitionModule: {
    abort: jest.fn(),
    addListener: jest.fn(() => ({ remove: jest.fn() })),
    getPermissionsAsync: jest.fn(() => new Promise(() => undefined)),
    isRecognitionAvailable: jest.fn(() => true),
    requestPermissionsAsync: jest.fn(),
    start: jest.fn(),
    stop: jest.fn(),
  },
}));

jest.mock('react-native-safe-area-context', () => {
  const react = jest.requireActual<typeof import('react')>('react');
  const reactNative = jest.requireActual<typeof import('react-native')>(
    'react-native',
  );
  const insets = { bottom: 0, left: 0, right: 0, top: 0 };
  const frame = { height: 844, width: 390, x: 0, y: 0 };

  return {
    initialWindowMetrics: { frame, insets },
    SafeAreaFrameContext: react.createContext(frame),
    SafeAreaInsetsContext: react.createContext(insets),
    SafeAreaProvider: reactNative.View,
    SafeAreaView: reactNative.View,
    useSafeAreaFrame: () => frame,
    useSafeAreaInsets: () => insets,
  };
});

const mockedGetHealth = jest.mocked(getHealth);
const mockedGetCameraPermission = jest.mocked(
  Camera.getCameraPermissionsAsync,
);

function openSettings() {
  fireEvent.press(screen.getByTestId('settings-tab'));
}

describe('App', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockedGetCameraPermission.mockResolvedValue({
      canAskAgain: true,
      expires: 'never',
      granted: false,
      status: 'undetermined' as PermissionStatus,
    });
    jest
      .spyOn(AccessibilityInfo, 'announceForAccessibility')
      .mockImplementation((_announcement: string) => undefined);
  });

  it('shows the honest question composer on Home without checking health', () => {
    render(<App />);

    expect(
      screen.getByRole('header', {
        name: 'ViewSense. Visual voice assistant.',
      }),
    ).toBeOnTheScreen();
    expect(screen.getByRole('header', { name: 'Ask ViewSense' })).toBeOnTheScreen();
    expect(
      screen.getByText('Question answering is not connected yet.'),
    ).toBeOnTheScreen();
    expect(screen.getByLabelText('Question')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: /ask|send/i })).toBeNull();
    expect(mockedGetHealth).not.toHaveBeenCalled();
  });

  it('shows loading and then the connected backend details in Settings', async () => {
    const health = {
      status: 'ok',
      service: 'multimedia-ai-assistant-api',
      version: '0.1.0',
      environment: 'development',
    };
    let resolveHealth!: (value: typeof health) => void;
    mockedGetHealth.mockReturnValue(
      new Promise((resolve) => {
        resolveHealth = resolve;
      }),
    );

    render(<App />);
    openSettings();
    expect(screen.getByText('Checking connection')).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Checking connection' }).props
        .accessibilityState,
    ).toEqual(expect.objectContaining({ busy: true, disabled: true }));

    await act(async () => {
      resolveHealth(health);
    });

    expect(await screen.findByText('Backend connected')).toBeOnTheScreen();
    expect(screen.queryByText('0.1.0')).toBeNull();

    const disclosure = screen.getByRole('button', {
      name: 'Connection details',
    });
    expect(disclosure.props.accessibilityState).toEqual({ expanded: false });
    fireEvent.press(disclosure);

    expect(screen.getByText('0.1.0')).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Connection details' }).props
        .accessibilityState,
    ).toEqual({ expanded: true });
    expect(AccessibilityInfo.announceForAccessibility).toHaveBeenCalledWith(
      'Backend connected.',
    );
  });

  it('shows unavailable and retries the request', async () => {
    let rejectHealth!: (reason: Error) => void;
    mockedGetHealth
      .mockReturnValueOnce(
        new Promise((_resolve, reject) => {
          rejectHealth = reject;
        }),
      )
      .mockResolvedValueOnce({
        status: 'ok',
        service: 'multimedia-ai-assistant-api',
        version: '0.1.0',
        environment: 'development',
      });

    render(<App />);
    openSettings();
    await act(async () => {
      rejectHealth(new Error('Network request failed'));
    });
    expect(await screen.findByText('Backend unavailable')).toBeOnTheScreen();
    expect(
      screen.getByText(
        'The assistant service could not be reached. Check your connection and try again.',
      ),
    ).toBeOnTheScreen();

    await act(async () => {
      fireEvent.press(screen.getByRole('button', { name: 'Check again' }));
    });

    await waitFor(() => expect(mockedGetHealth).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('Backend connected')).toBeOnTheScreen();
  });

  it('does not repeat a status announcement during an ordinary re-render', async () => {
    const health = {
      status: 'ok',
      service: 'multimedia-ai-assistant-api',
      version: '0.1.0',
      environment: 'development',
    };
    let resolveHealth!: (value: typeof health) => void;
    mockedGetHealth.mockReturnValue(
      new Promise((resolve) => {
        resolveHealth = resolve;
      }),
    );

    const view = render(<App />);
    openSettings();
    await act(async () => {
      resolveHealth(health);
    });

    expect(await screen.findByText('Backend connected')).toBeOnTheScreen();

    const connectedAnnouncements = () =>
      jest
        .mocked(AccessibilityInfo.announceForAccessibility)
        .mock.calls.filter(([message]) => message === 'Backend connected.');

    expect(connectedAnnouncements()).toHaveLength(1);
    view.rerender(<App />);
    expect(connectedAnnouncements()).toHaveLength(1);
  });

  it('switches between Camera, History, and Settings destinations', async () => {
    render(<App />);
    expect(screen.getByRole('header', { name: 'Ask ViewSense' })).toBeOnTheScreen();

    fireEvent.press(screen.getByTestId('camera-tab'));
    expect(screen.getByRole('header', { name: 'Camera' })).toBeOnTheScreen();
    expect(
      await screen.findByText('Camera access is optional'),
    ).toBeOnTheScreen();

    fireEvent.press(screen.getByTestId('history-tab'));
    expect(screen.getByRole('header', { name: 'History' })).toBeOnTheScreen();
    expect(
      screen.getByText(
        'Question history is not connected yet. No sessions, questions, or answers are available on this screen.',
      ),
    ).toBeOnTheScreen();

    mockedGetHealth.mockResolvedValue({
      status: 'ok',
      service: 'multimedia-ai-assistant-api',
      version: '0.1.0',
      environment: 'development',
    });
    openSettings();
    expect(screen.getByRole('header', { name: 'Settings' })).toBeOnTheScreen();
    expect(await screen.findByText('Backend connected')).toBeOnTheScreen();
  });

  it('exposes selected state and visible labels for all four tabs', () => {
    render(<App />);

    const homeTab = screen.getByTestId('home-tab');
    const cameraTab = screen.getByTestId('camera-tab');
    expect(homeTab.props.accessibilityState).toEqual(
      expect.objectContaining({ selected: true }),
    );
    expect(cameraTab.props.accessibilityState).toEqual(
      expect.objectContaining({ selected: false }),
    );
    expect(
      screen.getAllByTestId('tab-icon-home', { includeHiddenElements: true }),
    ).not.toHaveLength(0);
    expect(
      screen.getAllByTestId('tab-icon-stream', { includeHiddenElements: true }),
    ).not.toHaveLength(0);
    expect(
      screen.getAllByTestId('tab-icon-history', { includeHiddenElements: true }),
    ).not.toHaveLength(0);
    expect(
      screen.getAllByTestId('tab-icon-settings', { includeHiddenElements: true }),
    ).not.toHaveLength(0);

    fireEvent.press(cameraTab);
    expect(screen.getByTestId('home-tab').props.accessibilityState).toEqual(
      expect.objectContaining({ selected: false }),
    );
    expect(screen.getByTestId('camera-tab').props.accessibilityState).toEqual(
      expect.objectContaining({ selected: true }),
    );

    fireEvent.press(screen.getByTestId('home-tab'));
    expect(screen.getByRole('header', { name: 'Ask ViewSense' })).toBeOnTheScreen();
    expect(mockedGetHealth).not.toHaveBeenCalled();
  });

  it('switches the interface to Arabic and preserves the question transcript', async () => {
    mockedGetHealth.mockResolvedValue({
      status: 'ok',
      service: 'multimedia-ai-assistant-api',
      version: '0.1.0',
      environment: 'development',
    });
    render(<App />);
    fireEvent.changeText(screen.getByLabelText('Question'), 'Keep this question');

    openSettings();
    await screen.findByText('Backend connected');
    await act(async () => {
      fireEvent.press(screen.getByTestId('language-ar'));
    });

    await waitFor(() =>
      expect(screen.getByTestId('language-ar').props.accessibilityState).toEqual(
        expect.objectContaining({ checked: true }),
      ),
    );
    expect(screen.getByTestId('home-tab').props.accessibilityLabel).toBe(
      'تبويب الرئيسية',
    );
    expect(screen.getAllByText('الإعدادات').length).toBeGreaterThan(0);
    expect(StyleSheet.flatten(screen.getByRole('tablist').parent?.props.style)).toEqual(
      expect.objectContaining({ direction: 'rtl' }),
    );

    fireEvent.press(screen.getByTestId('home-tab'));
    expect(screen.getByLabelText('السؤال')).toHaveDisplayValue('Keep this question');
    expect(
      screen.getByText('الإجابة عن الأسئلة غير متصلة بعد.'),
    ).toBeOnTheScreen();
  });
});
