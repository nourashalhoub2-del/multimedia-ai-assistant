import { useIsFocused } from '@react-navigation/native';
import { CameraView, type CameraType } from 'expo-camera';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AccessibilityInfo,
  type AppStateStatus,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { COLORS } from '../theme';

type PreviewState = 'idle' | 'starting' | 'active' | 'error';

type CameraPreviewProps = {
  appState: AppStateStatus;
  permissionGranted: boolean;
};

export function CameraPreview({
  appState,
  permissionGranted,
}: CameraPreviewProps) {
  const isFocused = useIsFocused();
  const [facing, setFacing] = useState<CameraType>('back');
  const [previewRequested, setPreviewRequested] = useState(false);
  const [previewState, setPreviewState] = useState<PreviewState>('idle');
  const [cameraReady, setCameraReady] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const lastAnnouncement = useRef<string | null>(null);
  const shouldMountCamera =
    permissionGranted &&
    isFocused &&
    appState === 'active' &&
    previewRequested;

  const announce = useCallback((message: string) => {
    if (lastAnnouncement.current === message) {
      return;
    }

    lastAnnouncement.current = message;
    AccessibilityInfo.announceForAccessibility(message);
  }, []);

  const resetPreview = useCallback(() => {
    setPreviewRequested(false);
    setPreviewState('idle');
    setCameraReady(false);
    setErrorMessage(null);
    setFacing('back');
  }, []);

  useEffect(() => {
    if (!permissionGranted || !isFocused || appState !== 'active') {
      resetPreview();
    }
  }, [appState, isFocused, permissionGranted, resetPreview]);

  const startPreview = () => {
    setFacing('back');
    setCameraReady(false);
    setErrorMessage(null);
    setPreviewState('starting');
    setPreviewRequested(true);
    announce('Starting rear camera preview.');
  };

  const stopPreview = () => {
    resetPreview();
    announce('Camera preview stopped.');
  };

  const switchCamera = () => {
    if (!cameraReady) {
      return;
    }

    setFacing((current) => (current === 'back' ? 'front' : 'back'));
    announce(
      facing === 'back'
        ? 'Switching to front camera.'
        : 'Switching to rear camera.',
    );
  };

  const handleCameraReady = () => {
    setCameraReady(true);
    setPreviewState('active');
    announce(
      `${facing === 'back' ? 'Rear' : 'Front'} camera preview active. Preview only. Video is not being streamed or saved.`,
    );
  };

  const handleMountError = () => {
    setPreviewRequested(false);
    setCameraReady(false);
    setPreviewState('error');
    setErrorMessage(
      'The selected camera could not start. It may be unavailable or unsupported on this device.',
    );
    announce('Camera preview could not start.');
  };

  return (
    <View style={styles.container}>
      <Text style={styles.disclaimer}>
        Preview only. Video is not being streamed or saved.
      </Text>

      {shouldMountCamera ? (
        <>
          <Text accessibilityLiveRegion="polite" style={styles.previewStatus}>
            {previewState === 'starting'
              ? 'Starting camera preview…'
              : `${facing === 'back' ? 'Rear' : 'Front'} camera preview active`}
          </Text>
          <View
            accessibilityLabel={`${facing === 'back' ? 'Rear' : 'Front'} camera preview. Preview only.`}
            accessible
            style={styles.previewFrame}
          >
            <CameraView
              facing={facing}
              onCameraReady={handleCameraReady}
              onMountError={handleMountError}
              style={styles.camera}
              testID="camera-preview"
            />
          </View>
          <View style={styles.controls}>
            <PreviewButton
              hint="Stops and unmounts the local camera preview"
              label="Stop preview"
              onPress={stopPreview}
            />
            <PreviewButton
              disabled={!cameraReady}
              hint={
                cameraReady
                  ? `Switches to the ${facing === 'back' ? 'front' : 'rear'} camera`
                  : 'Available after the camera preview is ready'
              }
              label="Switch camera"
              onPress={switchCamera}
              secondary
            />
          </View>
        </>
      ) : (
        <>
          {previewState === 'error' && errorMessage ? (
            <View
              accessibilityLabel={`Camera preview error. ${errorMessage}`}
              accessibilityRole="alert"
              accessible
              style={styles.errorPanel}
            >
              <Text style={styles.errorTitle}>Camera preview unavailable</Text>
              <Text style={styles.errorText}>{errorMessage}</Text>
            </View>
          ) : null}
          <PreviewButton
            hint="Starts a local rear-camera preview without recording or streaming"
            label={previewState === 'error' ? 'Try preview again' : 'Start preview'}
            onPress={startPreview}
          />
        </>
      )}
    </View>
  );
}

function PreviewButton({
  disabled = false,
  hint,
  label,
  onPress,
  secondary = false,
}: {
  disabled?: boolean;
  hint: string;
  label: string;
  onPress: () => void;
  secondary?: boolean;
}) {
  return (
    <Pressable
      accessibilityHint={hint}
      accessibilityLabel={label}
      accessibilityRole="button"
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        secondary && styles.buttonSecondary,
        disabled && styles.buttonDisabled,
        pressed && !disabled && styles.buttonPressed,
      ]}
    >
      <Text
        style={[
          styles.buttonText,
          secondary && styles.buttonTextSecondary,
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  container: {
    marginTop: 20,
  },
  disclaimer: {
    color: COLORS.text,
    fontSize: 16,
    fontWeight: '700',
    lineHeight: 24,
  },
  previewStatus: {
    color: COLORS.textMuted,
    fontSize: 15,
    lineHeight: 22,
    marginTop: 14,
  },
  previewFrame: {
    aspectRatio: 3 / 4,
    backgroundColor: COLORS.surface,
    borderColor: COLORS.border,
    borderRadius: 18,
    borderWidth: 1,
    marginTop: 8,
    overflow: 'hidden',
    width: '100%',
  },
  camera: {
    flex: 1,
  },
  controls: {
    gap: 10,
    marginTop: 14,
  },
  button: {
    alignItems: 'center',
    backgroundColor: COLORS.accent,
    borderColor: COLORS.accentText,
    borderRadius: 16,
    borderWidth: 1,
    justifyContent: 'center',
    marginTop: 14,
    minHeight: 52,
    paddingHorizontal: 18,
    paddingVertical: 12,
  },
  buttonSecondary: {
    backgroundColor: COLORS.raised,
  },
  buttonDisabled: {
    opacity: 0.5,
  },
  buttonPressed: {
    backgroundColor: COLORS.accentSoft,
  },
  buttonText: {
    color: COLORS.text,
    fontSize: 17,
    fontWeight: '800',
    lineHeight: 24,
    textAlign: 'center',
  },
  buttonTextSecondary: {
    color: COLORS.accentText,
  },
  errorPanel: {
    backgroundColor: '#FFF2E8',
    borderColor: '#A84012',
    borderRadius: 16,
    borderWidth: 1,
    marginTop: 14,
    padding: 16,
  },
  errorTitle: {
    color: '#7A2E0B',
    fontSize: 17,
    fontWeight: '800',
    lineHeight: 24,
  },
  errorText: {
    color: '#5D321F',
    fontSize: 15,
    lineHeight: 22,
    marginTop: 4,
  },
});
