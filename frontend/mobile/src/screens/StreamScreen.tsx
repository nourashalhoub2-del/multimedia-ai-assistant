import { useEffect, useRef } from 'react';
import {
  AccessibilityInfo,
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { CameraPreview } from '../components/CameraPreview';
import {
  type CameraPermissionPhase,
  useCameraPermission,
} from '../hooks/useCameraPermission';
import { COLORS } from '../theme';

const COPY: Record<
  CameraPermissionPhase,
  { badge: string; description: string; title: string }
> = {
  checking: {
    badge: 'CHECKING',
    title: 'Checking camera access',
    description: 'Reading the current camera permission status.',
  },
  requesting: {
    badge: 'REQUESTING',
    title: 'Requesting camera access',
    description: 'Waiting for your response to the Android permission prompt.',
  },
  requestable: {
    badge: 'OPTIONAL',
    title: 'Camera access is optional',
    description:
      'Camera access will support a future live scene feature. No preview or streaming is implemented yet.',
  },
  denied: {
    badge: 'NOT ALLOWED',
    title: 'Camera access denied',
    description:
      'ViewSense will not ask again unless you choose to retry. No camera preview or streaming is active.',
  },
  blocked: {
    badge: 'SETTINGS NEEDED',
    title: 'Camera access is blocked',
    description:
      'Open Android settings, choose Permissions, then allow Camera. Return to ViewSense afterward.',
  },
  granted: {
    badge: 'ALLOWED',
    title: 'Camera permission granted',
    description:
      'Camera access is ready. Start the local preview only when you choose.',
  },
  error: {
    badge: 'UNAVAILABLE',
    title: 'Camera permission unavailable',
    description: 'Camera permission could not be checked. Please try again.',
  },
};

export function StreamScreen() {
  const {
    appState,
    errorMessage,
    isBusy,
    isOpeningSettings,
    openSettings,
    phase,
    refreshPermission,
    requestPermission,
  } = useCameraPermission();
  const lastAnnouncement = useRef<string | null>(null);
  const copy = COPY[phase];
  const description = errorMessage ?? copy.description;
  const announcement = `${copy.title}. ${description}`;

  useEffect(() => {
    if (lastAnnouncement.current === announcement) {
      return;
    }

    lastAnnouncement.current = announcement;
    AccessibilityInfo.announceForAccessibility(announcement);
  }, [announcement]);

  const action = getAction(phase, isOpeningSettings);

  return (
    <SafeAreaView edges={['top', 'right', 'left']} style={styles.safeArea}>
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        contentInsetAdjustmentBehavior="automatic"
      >
        <View style={styles.content}>
          <Text accessibilityRole="header" style={styles.brand}>
            ViewSense
          </Text>

          <View style={styles.card}>
            <Text style={styles.eyebrow}>STREAM FOUNDATION</Text>
            <Text accessibilityRole="header" style={styles.screenTitle}>
              Camera permission
            </Text>

            <View
              accessibilityLabel={announcement}
              accessibilityRole="summary"
              accessible
              style={styles.statusPanel}
              testID="camera-permission-status"
            >
              <View style={styles.statusHeader}>
                <View style={styles.statusMarker}>
                  {phase === 'checking' || phase === 'requesting' ? (
                    <ActivityIndicator color={COLORS.accentText} size="small" />
                  ) : (
                    <View style={styles.statusMarkerCenter} />
                  )}
                </View>
                <Text style={styles.badge}>{copy.badge}</Text>
              </View>
              <Text style={styles.statusTitle}>{copy.title}</Text>
              <Text style={styles.description}>{description}</Text>
            </View>

            {phase === 'granted' ? (
              <CameraPreview
                appState={appState}
                permissionGranted={phase === 'granted'}
              />
            ) : null}

            {action ? (
              <Pressable
                accessibilityHint={action.hint}
                accessibilityLabel={action.label}
                accessibilityRole="button"
                accessibilityState={{ busy: isBusy, disabled: isBusy }}
                disabled={isBusy}
                onPress={() => {
                  if (action.kind === 'request') {
                    void requestPermission();
                  } else if (action.kind === 'settings') {
                    void openSettings();
                  } else {
                    void refreshPermission();
                  }
                }}
                style={({ pressed }) => [
                  styles.button,
                  isBusy && styles.buttonDisabled,
                  pressed && !isBusy && styles.buttonPressed,
                ]}
              >
                {isBusy ? (
                  <ActivityIndicator color={COLORS.text} size="small" />
                ) : null}
                <Text style={styles.buttonText}>{action.label}</Text>
              </Pressable>
            ) : null}
          </View>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

function getAction(phase: CameraPermissionPhase, isOpeningSettings: boolean) {
  if (phase === 'requestable') {
    return {
      kind: 'request' as const,
      label: 'Allow camera access',
      hint: 'Opens the Android camera permission prompt',
    };
  }

  if (phase === 'denied') {
    return {
      kind: 'request' as const,
      label: 'Try camera permission again',
      hint: 'Requests camera permission again only when activated',
    };
  }

  if (phase === 'blocked') {
    return {
      kind: 'settings' as const,
      label: isOpeningSettings ? 'Opening settings' : 'Open settings',
      hint: 'Opens this app permission page in Android settings',
    };
  }

  if (phase === 'error') {
    return {
      kind: 'refresh' as const,
      label: 'Check permission again',
      hint: 'Checks the current camera permission without requesting it',
    };
  }

  return null;
}

const styles = StyleSheet.create({
  safeArea: {
    backgroundColor: COLORS.background,
    flex: 1,
  },
  scrollContent: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingHorizontal: 20,
    paddingVertical: 32,
  },
  content: {
    alignSelf: 'center',
    maxWidth: 520,
    width: '100%',
  },
  brand: {
    color: COLORS.text,
    fontSize: 20,
    fontWeight: '800',
    lineHeight: 28,
    marginBottom: 16,
  },
  card: {
    backgroundColor: COLORS.raised,
    borderColor: COLORS.border,
    borderRadius: 24,
    borderTopColor: COLORS.accent,
    borderTopWidth: 5,
    borderWidth: 1,
    padding: 24,
  },
  eyebrow: {
    color: COLORS.accentText,
    fontSize: 12,
    fontWeight: '800',
    letterSpacing: 1.2,
    lineHeight: 18,
  },
  screenTitle: {
    color: COLORS.text,
    fontSize: 28,
    fontWeight: '800',
    lineHeight: 36,
    marginTop: 6,
  },
  statusPanel: {
    backgroundColor: COLORS.accentSoft,
    borderRadius: 18,
    marginTop: 20,
    padding: 20,
  },
  statusHeader: {
    alignItems: 'center',
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 10,
  },
  statusMarker: {
    alignItems: 'center',
    borderColor: COLORS.accentText,
    borderRadius: 16,
    borderWidth: 2,
    height: 32,
    justifyContent: 'center',
    width: 32,
  },
  statusMarkerCenter: {
    backgroundColor: COLORS.accentText,
    borderRadius: 5,
    height: 10,
    width: 10,
  },
  badge: {
    color: COLORS.accentText,
    fontSize: 12,
    fontWeight: '900',
    letterSpacing: 0.9,
    lineHeight: 18,
  },
  statusTitle: {
    color: COLORS.text,
    fontSize: 22,
    fontWeight: '800',
    lineHeight: 29,
    marginTop: 14,
  },
  description: {
    color: COLORS.textMuted,
    fontSize: 17,
    lineHeight: 26,
    marginTop: 8,
  },
  button: {
    alignItems: 'center',
    backgroundColor: COLORS.accent,
    borderRadius: 18,
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
    marginTop: 20,
    minHeight: 56,
    paddingHorizontal: 20,
    paddingVertical: 14,
  },
  buttonDisabled: {
    opacity: 0.65,
  },
  buttonPressed: {
    backgroundColor: '#16AA91',
  },
  buttonText: {
    color: COLORS.text,
    fontSize: 17,
    fontWeight: '800',
    lineHeight: 24,
    textAlign: 'center',
  },
});
