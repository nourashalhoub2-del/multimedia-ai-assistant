import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react-native';
import {
  Camera,
  type PermissionStatus,
  type PermissionResponse,
} from 'expo-camera';
import { useIsFocused } from '@react-navigation/native';
import {
  AccessibilityInfo,
  AppState,
  type AppStateStatus,
  Linking,
} from 'react-native';

import { StreamScreen } from './StreamScreen';

jest.mock('expo-camera', () => ({
  Camera: {
    getCameraPermissionsAsync: jest.fn(),
    requestCameraPermissionsAsync: jest.fn(),
  },
  CameraView: (props: Record<string, unknown>) => {
    const react = jest.requireActual<typeof import('react')>('react');
    const reactNative = jest.requireActual<typeof import('react-native')>(
      'react-native',
    );
    return react.createElement(reactNative.View, props);
  },
}));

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

jest.mock('@react-navigation/native', () => ({
  ...jest.requireActual<typeof import('@react-navigation/native')>(
    '@react-navigation/native',
  ),
  useIsFocused: jest.fn(),
}));

jest.mock('react-native-safe-area-context', () => {
  const reactNative = jest.requireActual<typeof import('react-native')>(
    'react-native',
  );

  return {
    SafeAreaView: reactNative.View,
  };
});

const requestablePermission: PermissionResponse = {
  canAskAgain: true,
  expires: 'never',
  granted: false,
  status: 'undetermined' as PermissionStatus,
};
const deniedPermission: PermissionResponse = {
  ...requestablePermission,
  status: 'denied' as PermissionStatus,
};
const blockedPermission: PermissionResponse = {
  ...deniedPermission,
  canAskAgain: false,
};
const grantedPermission: PermissionResponse = {
  ...requestablePermission,
  granted: true,
  status: 'granted' as PermissionStatus,
};

const mockedGetPermission = jest.mocked(Camera.getCameraPermissionsAsync);
const mockedRequestPermission = jest.mocked(
  Camera.requestCameraPermissionsAsync,
);
const mockedUseIsFocused = jest.mocked(useIsFocused);

describe('StreamScreen camera permission flow', () => {
  beforeEach(() => {
    jest.restoreAllMocks();
    mockedGetPermission.mockReset();
    mockedRequestPermission.mockReset();
    mockedGetPermission.mockResolvedValue(requestablePermission);
    mockedUseIsFocused.mockReturnValue(true);
    jest
      .spyOn(AccessibilityInfo, 'announceForAccessibility')
      .mockImplementation((_announcement: string) => undefined);
  });

  it('checks without prompting and requests only after button activation', async () => {
    let resolveRequest!: (permission: PermissionResponse) => void;
    mockedRequestPermission.mockReturnValue(
      new Promise((resolve) => {
        resolveRequest = resolve;
      }),
    );

    render(<StreamScreen />);

    expect(screen.getByText('Checking camera access')).toBeOnTheScreen();
    expect(
      await screen.findByRole('button', { name: 'Allow camera access' }),
    ).toBeOnTheScreen();
    expect(mockedRequestPermission).not.toHaveBeenCalled();

    const allowButton = screen.getByRole('button', {
      name: 'Allow camera access',
    });
    fireEvent.press(allowButton);
    fireEvent.press(allowButton);
    expect(mockedRequestPermission).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Requesting camera access')).toBeOnTheScreen();

    await act(async () => resolveRequest(grantedPermission));
    expect(
      await screen.findByText('Camera permission granted'),
    ).toBeOnTheScreen();
    expect(
      screen.getByText(
        'Camera access is ready. Start the local preview only when you choose.',
      ),
    ).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Start preview' }),
    ).toBeOnTheScreen();
  });

  it('shows a user-triggered retry after a requestable denial', async () => {
    mockedRequestPermission.mockResolvedValue(deniedPermission);
    render(<StreamScreen />);

    fireEvent.press(
      await screen.findByRole('button', { name: 'Allow camera access' }),
    );

    expect(await screen.findByText('Camera access denied')).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Try camera permission again' }),
    ).toBeOnTheScreen();
    expect(mockedRequestPermission).toHaveBeenCalledTimes(1);
  });

  it('opens settings and refreshes permission when the app becomes active', async () => {
    let appStateListener: ((state: AppStateStatus) => void) | undefined;
    const removeListener = jest.fn();
    jest
      .spyOn(AppState, 'addEventListener')
      .mockImplementation((_type, listener) => {
        appStateListener = listener;
        return { remove: removeListener };
      });
    jest.spyOn(Linking, 'openSettings').mockResolvedValue(undefined);
    mockedGetPermission
      .mockResolvedValueOnce(blockedPermission)
      .mockResolvedValueOnce(grantedPermission);

    const view = render(<StreamScreen />);
    fireEvent.press(
      await screen.findByRole('button', { name: 'Open settings' }),
    );
    await waitFor(() => expect(Linking.openSettings).toHaveBeenCalledTimes(1));

    await act(async () => {
      appStateListener?.('background');
      appStateListener?.('active');
    });

    expect(
      await screen.findByText('Camera permission granted'),
    ).toBeOnTheScreen();
    expect(mockedGetPermission).toHaveBeenCalledTimes(2);

    view.unmount();
    expect(removeListener).toHaveBeenCalledTimes(1);
  });

  it('starts with the rear camera, switches after ready, and stops', async () => {
    mockedGetPermission.mockResolvedValue(grantedPermission);
    render(<StreamScreen />);

    expect(screen.queryByTestId('camera-preview')).toBeNull();
    fireEvent.press(
      await screen.findByRole('button', { name: 'Start preview' }),
    );

    const camera = screen.getByTestId('camera-preview');
    expect(camera.props.facing).toBe('back');
    expect(screen.getByText('Starting camera preview…')).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Switch camera' }).props
        .accessibilityState,
    ).toEqual({ disabled: true });

    fireEvent(camera, 'cameraReady');
    expect(screen.getByText('Rear camera preview active')).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Switch camera' }).props
        .accessibilityState,
    ).toEqual({ disabled: false });

    fireEvent.press(screen.getByRole('button', { name: 'Switch camera' }));
    expect(screen.getByTestId('camera-preview').props.facing).toBe('front');

    fireEvent.press(screen.getByRole('button', { name: 'Stop preview' }));
    expect(screen.queryByTestId('camera-preview')).toBeNull();
    expect(
      screen.getByRole('button', { name: 'Start preview' }),
    ).toBeOnTheScreen();
  });

  it('unmounts on blur and requires an explicit restart after refocus', async () => {
    mockedGetPermission.mockResolvedValue(grantedPermission);
    const view = render(<StreamScreen />);
    fireEvent.press(
      await screen.findByRole('button', { name: 'Start preview' }),
    );
    expect(screen.getByTestId('camera-preview')).toBeOnTheScreen();

    mockedUseIsFocused.mockReturnValue(false);
    view.rerender(<StreamScreen />);
    expect(screen.queryByTestId('camera-preview')).toBeNull();

    mockedUseIsFocused.mockReturnValue(true);
    view.rerender(<StreamScreen />);
    expect(screen.queryByTestId('camera-preview')).toBeNull();
    expect(
      await screen.findByRole('button', { name: 'Start preview' }),
    ).toBeOnTheScreen();
  });

  it('unmounts in the background and stays stopped after foregrounding', async () => {
    let appStateListener: ((state: AppStateStatus) => void) | undefined;
    jest
      .spyOn(AppState, 'addEventListener')
      .mockImplementation((_type, listener) => {
        appStateListener = listener;
        return { remove: jest.fn() };
      });
    mockedGetPermission.mockResolvedValue(grantedPermission);
    render(<StreamScreen />);
    fireEvent.press(
      await screen.findByRole('button', { name: 'Start preview' }),
    );
    expect(screen.getByTestId('camera-preview')).toBeOnTheScreen();

    act(() => appStateListener?.('background'));
    expect(screen.queryByTestId('camera-preview')).toBeNull();

    await act(async () => appStateListener?.('active'));
    expect(screen.queryByTestId('camera-preview')).toBeNull();
    expect(
      await screen.findByRole('button', { name: 'Start preview' }),
    ).toBeOnTheScreen();
  });

  it('stays unmounted and restores recovery when permission is revoked', async () => {
    let appStateListener: ((state: AppStateStatus) => void) | undefined;
    jest
      .spyOn(AppState, 'addEventListener')
      .mockImplementation((_type, listener) => {
        appStateListener = listener;
        return { remove: jest.fn() };
      });
    mockedGetPermission
      .mockResolvedValueOnce(grantedPermission)
      .mockResolvedValueOnce(deniedPermission);
    render(<StreamScreen />);
    fireEvent.press(
      await screen.findByRole('button', { name: 'Start preview' }),
    );
    expect(screen.getByTestId('camera-preview')).toBeOnTheScreen();

    act(() => appStateListener?.('background'));
    await act(async () => appStateListener?.('active'));

    expect(screen.queryByTestId('camera-preview')).toBeNull();
    expect(await screen.findByText('Camera access denied')).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Try camera permission again' }),
    ).toBeOnTheScreen();
  });

  it('invalidates a previous grant when foreground permission refresh fails', async () => {
    let appStateListener: ((state: AppStateStatus) => void) | undefined;
    jest
      .spyOn(AppState, 'addEventListener')
      .mockImplementation((_type, listener) => {
        appStateListener = listener;
        return { remove: jest.fn() };
      });
    mockedGetPermission
      .mockResolvedValueOnce(grantedPermission)
      .mockRejectedValueOnce(new Error('Permission check failed'));
    render(<StreamScreen />);
    fireEvent.press(
      await screen.findByRole('button', { name: 'Start preview' }),
    );
    expect(screen.getByTestId('camera-preview')).toBeOnTheScreen();

    act(() => appStateListener?.('background'));
    await act(async () => appStateListener?.('active'));

    expect(screen.queryByTestId('camera-preview')).toBeNull();
    expect(
      await screen.findByText('Camera permission unavailable'),
    ).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Check permission again' }),
    ).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: 'Start preview' })).toBeNull();
  });

  it('shows a recoverable error when camera initialization fails', async () => {
    mockedGetPermission.mockResolvedValue(grantedPermission);
    render(<StreamScreen />);
    fireEvent.press(
      await screen.findByRole('button', { name: 'Start preview' }),
    );

    fireEvent(screen.getByTestId('camera-preview'), 'mountError', {
      message: 'Camera unavailable',
    });

    expect(screen.queryByTestId('camera-preview')).toBeNull();
    expect(
      screen.getByText('Camera preview unavailable'),
    ).toBeOnTheScreen();
    expect(
      screen.getByRole('button', { name: 'Try preview again' }),
    ).toBeOnTheScreen();
  });
});
