import { Camera, type PermissionResponse } from 'expo-camera';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState, Linking, type AppStateStatus } from 'react-native';

export type CameraPermissionPhase =
  | 'checking'
  | 'requesting'
  | 'requestable'
  | 'denied'
  | 'blocked'
  | 'granted'
  | 'error';

type Operation = 'checking' | 'requesting' | 'settings' | null;

export function useCameraPermission() {
  const initialAppState =
    typeof AppState.currentState === 'string'
      ? AppState.currentState
      : 'active';
  const [permission, setPermission] = useState<PermissionResponse | null>(null);
  const [operation, setOperation] = useState<Operation>('checking');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [appState, setAppState] = useState<AppStateStatus>(initialAppState);
  const mounted = useRef(true);
  const activeOperation = useRef<Exclude<Operation, null> | null>(null);
  const currentAppState = useRef<AppStateStatus>(initialAppState);

  const refreshPermission = useCallback(async () => {
    if (activeOperation.current) {
      return;
    }

    activeOperation.current = 'checking';
    if (mounted.current) {
      setOperation('checking');
      setErrorMessage(null);
    }

    try {
      const response = await Camera.getCameraPermissionsAsync();
      if (mounted.current) {
        setPermission(response);
      }
    } catch {
      if (mounted.current) {
        setPermission(null);
        setErrorMessage(
          'Camera permission could not be checked. Please try again.',
        );
      }
    } finally {
      activeOperation.current = null;
      if (mounted.current) {
        setOperation(null);
      }
    }
  }, []);

  const requestPermission = useCallback(async () => {
    if (activeOperation.current) {
      return;
    }

    activeOperation.current = 'requesting';
    if (mounted.current) {
      setOperation('requesting');
      setErrorMessage(null);
    }

    try {
      const response = await Camera.requestCameraPermissionsAsync();
      if (mounted.current) {
        setPermission(response);
      }
    } catch {
      if (mounted.current) {
        setErrorMessage(
          'Camera permission could not be requested. Please try again.',
        );
      }
    } finally {
      activeOperation.current = null;
      if (mounted.current) {
        setOperation(null);
      }
    }
  }, []);

  const openSettings = useCallback(async () => {
    if (activeOperation.current) {
      return;
    }

    activeOperation.current = 'settings';
    if (mounted.current) {
      setOperation('settings');
      setErrorMessage(null);
    }

    try {
      await Linking.openSettings();
    } catch {
      if (mounted.current) {
        setErrorMessage(
          'Android settings could not be opened. Open Settings, Apps, this app, Permissions, then Camera.',
        );
      }
    } finally {
      activeOperation.current = null;
      if (mounted.current) {
        setOperation(null);
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    void refreshPermission();

    return () => {
      mounted.current = false;
    };
  }, [refreshPermission]);

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (nextState) => {
      const previousState = currentAppState.current;
      currentAppState.current = nextState;
      setAppState(nextState);

      if (previousState !== 'active' && nextState === 'active') {
        void refreshPermission();
      }
    });

    return () => subscription.remove();
  }, [refreshPermission]);

  return {
    appState,
    errorMessage,
    isBusy: operation !== null,
    isOpeningSettings: operation === 'settings',
    openSettings,
    permission,
    phase: getPermissionPhase(permission, operation, errorMessage),
    refreshPermission,
    requestPermission,
  };
}

function getPermissionPhase(
  permission: PermissionResponse | null,
  operation: Operation,
  errorMessage: string | null,
): CameraPermissionPhase {
  if (operation === 'requesting') {
    return 'requesting';
  }

  if (operation === 'checking') {
    return 'checking';
  }

  if (!permission && errorMessage) {
    return 'error';
  }

  if (permission?.granted) {
    return 'granted';
  }

  if (permission && !permission.canAskAgain) {
    return 'blocked';
  }

  if (permission?.status === 'denied') {
    return 'denied';
  }

  return 'requestable';
}
