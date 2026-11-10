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
export type CameraPermissionError = 'check' | 'request' | 'settings';

export function useCameraPermission() {
  const initialAppState =
    typeof AppState.currentState === 'string'
      ? AppState.currentState
      : 'active';
  const [permission, setPermission] = useState<PermissionResponse | null>(null);
  const [operation, setOperation] = useState<Operation>('checking');
  const [errorCode, setErrorCode] = useState<CameraPermissionError | null>(null);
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
      setErrorCode(null);
    }

    try {
      const response = await Camera.getCameraPermissionsAsync();
      if (mounted.current) {
        setPermission(response);
      }
    } catch {
      if (mounted.current) {
        setPermission(null);
        setErrorCode('check');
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
      setErrorCode(null);
    }

    try {
      const response = await Camera.requestCameraPermissionsAsync();
      if (mounted.current) {
        setPermission(response);
      }
    } catch {
      if (mounted.current) {
        setErrorCode('request');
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
      setErrorCode(null);
    }

    try {
      await Linking.openSettings();
    } catch {
      if (mounted.current) {
        setErrorCode('settings');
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
    errorCode,
    isBusy: operation !== null,
    isOpeningSettings: operation === 'settings',
    openSettings,
    permission,
    phase: getPermissionPhase(permission, operation, errorCode),
    refreshPermission,
    requestPermission,
  };
}

function getPermissionPhase(
  permission: PermissionResponse | null,
  operation: Operation,
  errorCode: CameraPermissionError | null,
): CameraPermissionPhase {
  if (operation === 'requesting') {
    return 'requesting';
  }

  if (operation === 'checking') {
    return 'checking';
  }

  if (!permission && errorCode) {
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
