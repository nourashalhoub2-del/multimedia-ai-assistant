import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react-native';
import { AccessibilityInfo } from 'react-native';
import { Camera, type PermissionStatus } from 'expo-camera';

import App from './App';
import { getHealth } from './src/api/health';

jest.mock('./src/api/health', () => ({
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

  it('shows loading and then the connected backend details', async () => {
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

    await render(<App />);
    expect(
      screen.getByRole('header', {
        name: 'ViewSense. Visual voice assistant.',
      }),
    ).toBeOnTheScreen();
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

    await render(<App />);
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

  it('switches between the camera permission foundation and History', async () => {
    mockedGetHealth.mockResolvedValue({
      status: 'ok',
      service: 'multimedia-ai-assistant-api',
      version: '0.1.0',
      environment: 'development',
    });

    render(<App />);
    expect(await screen.findByText('Backend connected')).toBeOnTheScreen();

    fireEvent.press(screen.getByTestId('stream-tab'));
    expect(
      screen.getByRole('header', { name: 'Camera permission' }),
    ).toBeOnTheScreen();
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
  });

  it('exposes selected tab state without repeating the health request', async () => {
    mockedGetHealth.mockResolvedValue({
      status: 'ok',
      service: 'multimedia-ai-assistant-api',
      version: '0.1.0',
      environment: 'development',
    });

    render(<App />);
    expect(await screen.findByText('Backend connected')).toBeOnTheScreen();

    const homeTab = screen.getByTestId('home-tab');
    const streamTab = screen.getByTestId('stream-tab');
    expect(homeTab.props.accessibilityState).toEqual(
      expect.objectContaining({ selected: true }),
    );
    expect(streamTab.props.accessibilityState).toEqual(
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

    fireEvent.press(streamTab);
    expect(screen.getByTestId('home-tab').props.accessibilityState).toEqual(
      expect.objectContaining({ selected: false }),
    );
    expect(screen.getByTestId('stream-tab').props.accessibilityState).toEqual(
      expect.objectContaining({ selected: true }),
    );

    fireEvent.press(screen.getByTestId('home-tab'));
    expect(await screen.findByText('Backend connected')).toBeOnTheScreen();
    expect(mockedGetHealth).toHaveBeenCalledTimes(1);
  });
});
