import { useEffect, useRef } from 'react';
import {
  AccessibilityInfo,
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { CameraPreview } from '../components/CameraPreview';
import {
  type CameraPermissionPhase,
  useCameraPermission,
} from '../hooks/useCameraPermission';
import { LocalizedText as Text } from '../localization/LocalizedText';
import { useLocalization } from '../localization/LocalizationProvider';
import type { AppCopy } from '../localization/translations';
import { COLORS } from '../theme';

export function StreamScreen() {
  const { copy, direction, isRTL } = useLocalization();
  const {
    appState,
    errorCode,
    isBusy,
    isOpeningSettings,
    openSettings,
    phase,
    refreshPermission,
    requestPermission,
  } = useCameraPermission();
  const lastAnnouncement = useRef<string | null>(null);
  const permissionCopy = copy.camera.permission[phase];
  const description = errorCode ? copy.camera.errors[errorCode] : permissionCopy.description;
  const announcement = `${permissionCopy.title}. ${description}`;

  useEffect(() => {
    if (lastAnnouncement.current === announcement) {
      return;
    }

    lastAnnouncement.current = announcement;
    AccessibilityInfo.announceForAccessibility(announcement);
  }, [announcement]);

  const action = getAction(phase, isOpeningSettings, copy.camera.actions);

  return (
    <SafeAreaView edges={['top', 'right', 'left']} style={styles.safeArea}>
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        contentInsetAdjustmentBehavior="automatic"
      >
        <View style={[styles.content, { direction }]}>
          <Text accessibilityRole="header" style={styles.brand}>
            {copy.common.appName}
          </Text>

          <View style={styles.card}>
            <Text style={[styles.eyebrow, isRTL && styles.arabicLabel]}>{copy.camera.eyebrow}</Text>
            <Text accessibilityRole="header" style={styles.screenTitle}>
              {copy.camera.title}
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
                <Text style={[styles.badge, isRTL && styles.arabicLabel]}>{permissionCopy.badge}</Text>
              </View>
              <Text style={styles.statusTitle}>{permissionCopy.title}</Text>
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

function getAction(
  phase: CameraPermissionPhase,
  isOpeningSettings: boolean,
  actions: AppCopy['camera']['actions'],
) {
  if (phase === 'requestable') {
    return {
      kind: 'request' as const,
      label: actions.allow,
      hint: actions.allowHint,
    };
  }

  if (phase === 'denied') {
    return {
      kind: 'request' as const,
      label: actions.retry,
      hint: actions.retryHint,
    };
  }

  if (phase === 'blocked') {
    return {
      kind: 'settings' as const,
      label: isOpeningSettings ? actions.opening : actions.open,
      hint: actions.openHint,
    };
  }

  if (phase === 'error') {
    return {
      kind: 'refresh' as const,
      label: actions.check,
      hint: actions.checkHint,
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
  arabicLabel: {
    letterSpacing: 0,
  },
});
