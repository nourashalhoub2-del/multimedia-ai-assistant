import { useState } from 'react';
import { StatusBar } from 'expo-status-bar';
import {
  ActivityIndicator,
  Image,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { appConfig } from '../config';
import { useHealthStatus } from '../hooks/useHealthStatus';

const COLORS = {
  background: '#FEF9F1',
  surface: '#08234F',
  surfaceBorder: '#27466F',
  raised: '#FFFFFF',
  lightBorder: '#D5DEE5',
  text: '#061B45',
  textMuted: '#40556F',
  textOnDark: '#F7FAFC',
  textMutedOnDark: '#C9D5E5',
  textSubtleOnDark: '#AFC0D5',
  accent: '#20C4A8',
  accentSoft: '#DDF8F2',
  accentText: '#087565',
  accentPressed: '#16AA91',
  buttonText: '#061B45',
  disabled: '#425B78',
  disabledText: '#E4EBF2',
} as const;

const SPACING = {
  xs: 4,
  sm: 8,
  md: 16,
  lg: 20,
  xl: 24,
  xxl: 32,
} as const;

const RADII = {
  sm: 12,
  md: 18,
  lg: 24,
  round: 999,
} as const;

const STATUS_COPY = {
  loading: {
    badge: 'CHECKING',
    symbol: null,
    title: 'Checking connection',
    description: 'Contacting the assistant service.',
  },
  connected: {
    badge: 'ONLINE',
    symbol: '✓',
    title: 'Backend connected',
    description: 'Your phone can reach the assistant service.',
  },
  unavailable: {
    badge: 'OFFLINE',
    symbol: '!',
    title: 'Backend unavailable',
    description: 'The assistant service could not be reached.',
  },
} as const;

export function HomeScreen() {
  const { status, checkConnection } = useHealthStatus();
  const [detailsExpanded, setDetailsExpanded] = useState(false);
  const { fontScale, width } = useWindowDimensions();
  const shouldStackHeader = fontScale >= 1.3 || width < 360;
  const copy = STATUS_COPY[status.kind];
  const isLoading = status.kind === 'loading';
  const statusDescription =
    status.kind === 'unavailable'
      ? getUnavailableMessage(status.message)
      : copy.description;
  const statusAccessibilityLabel = `${copy.title}. ${statusDescription}`;

  return (
    <SafeAreaView edges={['top', 'right', 'left']} style={styles.safeArea}>
      <StatusBar style="dark" />
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        contentInsetAdjustmentBehavior="automatic"
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.content}>
          <View
            style={[
              styles.brandRow,
              shouldStackHeader && styles.brandRowStacked,
            ]}
          >
            <View
              accessibilityElementsHidden
              importantForAccessibility="no-hide-descendants"
              style={styles.logoViewport}
            >
              <Image
                accessible={false}
                resizeMode="contain"
                source={require('../../assets/viewsense-logo.png')}
                style={styles.logoImage}
              />
            </View>

            <View
              style={[
                styles.brandCopy,
                shouldStackHeader && styles.brandCopyStacked,
              ]}
            >
              <Text
                accessibilityLabel="ViewSense. Visual voice assistant."
                accessibilityRole="header"
                style={styles.heading}
              >
                ViewSense
              </Text>
              <Text
                accessible={false}
                importantForAccessibility="no"
                style={styles.subtitle}
              >
                Visual voice assistant
              </Text>
            </View>
          </View>

          <View style={styles.statusCardShell}>
            <View
              accessibilityLabel={statusAccessibilityLabel}
              accessibilityRole="summary"
              accessible
              style={[
                styles.statusCard,
                status.kind === 'connected' && styles.statusCardConnected,
              ]}
              testID="connection-status"
            >
              <View
                accessibilityElementsHidden
                importantForAccessibility="no-hide-descendants"
                style={styles.signalRings}
              >
                <View style={styles.signalRingLarge} />
                <View style={styles.signalRingSmall} />
              </View>

              <View style={styles.cardHeader}>
                <Text style={styles.cardEyebrow}>CONNECTION STATUS</Text>
                <View
                  style={[
                    styles.statusBadge,
                    status.kind === 'connected'
                      ? styles.statusBadgeConnected
                      : styles.statusBadgeNeutral,
                  ]}
                >
                  <Text
                    style={[
                      styles.statusBadgeText,
                      status.kind === 'connected'
                        ? styles.statusBadgeTextConnected
                        : styles.statusBadgeTextNeutral,
                    ]}
                  >
                    {copy.badge}
                  </Text>
                </View>
              </View>

              <View style={styles.statusMain}>
                <View
                  accessibilityElementsHidden
                  importantForAccessibility="no-hide-descendants"
                  style={[
                    styles.statusIcon,
                    status.kind === 'connected'
                      ? styles.statusIconConnected
                      : styles.statusIconNeutral,
                  ]}
                >
                  {isLoading ? (
                    <ActivityIndicator color={COLORS.accent} size="small" />
                  ) : (
                    <Text
                      style={[
                        styles.statusSymbol,
                        status.kind === 'connected' && styles.statusSymbolConnected,
                      ]}
                    >
                      {copy.symbol}
                    </Text>
                  )}
                </View>

                <View style={styles.statusText}>
                  <Text style={styles.statusTitle}>{copy.title}</Text>
                  <Text style={styles.statusDescription}>{statusDescription}</Text>
                </View>
              </View>
            </View>
          </View>

          <Pressable
            accessibilityHint="Checks whether the backend service is responding"
            accessibilityLabel={isLoading ? 'Checking connection' : 'Check again'}
            accessibilityRole="button"
            accessibilityState={{ busy: isLoading, disabled: isLoading }}
            disabled={isLoading}
            onPress={() => void checkConnection()}
            style={({ pressed }) => [
              styles.retryButton,
              isLoading && styles.retryButtonDisabled,
              pressed && !isLoading && styles.retryButtonPressed,
            ]}
          >
            {isLoading ? (
              <ActivityIndicator
                accessibilityElementsHidden
                color={COLORS.disabledText}
                importantForAccessibility="no-hide-descendants"
                size="small"
              />
            ) : null}
            <Text
              style={[
                styles.retryButtonText,
                isLoading && styles.retryButtonTextDisabled,
              ]}
            >
              {isLoading ? 'Checking…' : 'Check again'}
            </Text>
            {!isLoading ? (
              <Text
                accessibilityElementsHidden
                importantForAccessibility="no-hide-descendants"
                style={styles.buttonArrow}
              >
                →
              </Text>
            ) : null}
          </Pressable>

          <Pressable
            accessibilityHint={
              detailsExpanded
                ? 'Hides service and backend information'
                : 'Shows service and backend information'
            }
            accessibilityLabel="Connection details"
            accessibilityRole="button"
            accessibilityState={{ expanded: detailsExpanded }}
            onPress={() => setDetailsExpanded((current) => !current)}
            style={({ pressed }) => [
              styles.disclosureButton,
              pressed && styles.disclosureButtonPressed,
            ]}
          >
            <View style={styles.disclosureCopy}>
              <Text style={styles.disclosureLabel}>Connection details</Text>
              <Text style={styles.disclosureDescription}>
                Service and network information
              </Text>
            </View>
            <Text
              accessibilityElementsHidden
              importantForAccessibility="no-hide-descendants"
              style={styles.disclosureAction}
            >
              {detailsExpanded ? 'Hide' : 'Show'}
            </Text>
          </Pressable>

          {detailsExpanded ? (
            <View style={styles.detailsPanel}>
              {status.kind === 'connected' ? (
                <>
                  <Detail label="Service" value={status.health.service} />
                  <Detail label="Version" value={status.health.version} />
                  <Detail label="Environment" value={status.health.environment} />
                </>
              ) : null}
              <Detail
                label="Endpoint"
                value={`${appConfig.apiBaseUrl}/api/v1/health`}
              />
              <Detail
                label="Request timeout"
                value={formatDuration(appConfig.requestTimeoutMs)}
              />
            </View>
          ) : null}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

function getUnavailableMessage(message: string): string {
  if (message === 'Network request failed') {
    return 'The assistant service could not be reached. Check your connection and try again.';
  }

  return `${message} Check your connection and try again.`;
}

function formatDuration(milliseconds: number): string {
  const seconds = milliseconds / 1000;
  const value = Number.isInteger(seconds)
    ? String(seconds)
    : seconds.toFixed(1).replace(/\.0$/, '');

  return `${value} ${seconds === 1 ? 'second' : 'seconds'}`;
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <View
      accessibilityLabel={`${label}: ${value}`}
      accessible
      style={styles.detailRow}
    >
      <Text style={styles.detailLabel}>{label}</Text>
      <Text style={styles.detailValue}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    backgroundColor: COLORS.background,
    flex: 1,
  },
  scrollContent: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingHorizontal: SPACING.lg,
    paddingVertical: SPACING.xxl,
  },
  content: {
    alignSelf: 'center',
    maxWidth: 520,
    width: '100%',
  },
  brandRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: SPACING.md,
  },
  brandRowStacked: {
    alignItems: 'flex-start',
    flexDirection: 'column',
    gap: SPACING.sm,
  },
  logoViewport: {
    backgroundColor: COLORS.background,
    height: 60,
    overflow: 'hidden',
    width: 80,
  },
  logoImage: {
    height: 136,
    left: -28,
    position: 'absolute',
    top: -19,
    width: 136,
  },
  brandCopy: {
    flex: 1,
  },
  brandCopyStacked: {
    flex: 0,
    width: '100%',
  },
  heading: {
    color: COLORS.text,
    fontSize: 30,
    fontWeight: '800',
    letterSpacing: -0.6,
    lineHeight: 35,
  },
  subtitle: {
    color: COLORS.textMuted,
    fontSize: 15,
    lineHeight: 21,
    marginTop: 1,
  },
  statusCardShell: {
    borderRadius: RADII.lg,
    elevation: 8,
    marginTop: SPACING.xl,
    shadowColor: COLORS.text,
    shadowOffset: { height: 8, width: 0 },
    shadowOpacity: 0.16,
    shadowRadius: 16,
  },
  statusCard: {
    backgroundColor: COLORS.surface,
    borderColor: COLORS.surfaceBorder,
    borderRadius: RADII.lg,
    borderWidth: 1,
    overflow: 'hidden',
    padding: SPACING.lg,
  },
  statusCardConnected: {
    borderColor: COLORS.accent,
  },
  signalRings: {
    height: 180,
    opacity: 0.16,
    position: 'absolute',
    right: -68,
    top: -72,
    width: 180,
  },
  signalRingLarge: {
    borderColor: COLORS.accent,
    borderRadius: RADII.round,
    borderWidth: 1,
    height: 180,
    position: 'absolute',
    width: 180,
  },
  signalRingSmall: {
    borderColor: COLORS.accent,
    borderRadius: RADII.round,
    borderWidth: 2,
    height: 92,
    left: 44,
    position: 'absolute',
    top: 44,
    width: 92,
  },
  cardHeader: {
    alignItems: 'center',
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: SPACING.sm,
    justifyContent: 'space-between',
  },
  cardEyebrow: {
    color: COLORS.textSubtleOnDark,
    fontSize: 12,
    fontWeight: '800',
    letterSpacing: 1.4,
    lineHeight: 18,
  },
  statusBadge: {
    borderRadius: RADII.round,
    minHeight: 28,
    paddingHorizontal: 12,
    paddingVertical: 5,
  },
  statusBadgeConnected: {
    backgroundColor: COLORS.accent,
  },
  statusBadgeNeutral: {
    backgroundColor: COLORS.surfaceBorder,
  },
  statusBadgeText: {
    fontSize: 11,
    fontWeight: '900',
    letterSpacing: 1,
    lineHeight: 16,
  },
  statusBadgeTextConnected: {
    color: COLORS.buttonText,
  },
  statusBadgeTextNeutral: {
    color: COLORS.textOnDark,
  },
  statusMain: {
    alignItems: 'flex-start',
    flexDirection: 'row',
    gap: SPACING.md,
    marginTop: SPACING.xl,
  },
  statusIcon: {
    alignItems: 'center',
    borderRadius: RADII.round,
    flexShrink: 0,
    height: 44,
    justifyContent: 'center',
    width: 44,
  },
  statusIconConnected: {
    backgroundColor: COLORS.accent,
  },
  statusIconNeutral: {
    borderColor: COLORS.textMutedOnDark,
    borderWidth: 2,
  },
  statusSymbol: {
    color: COLORS.textOnDark,
    fontSize: 24,
    fontWeight: '900',
    lineHeight: 28,
  },
  statusSymbolConnected: {
    color: COLORS.buttonText,
  },
  statusText: {
    flex: 1,
  },
  statusTitle: {
    color: COLORS.textOnDark,
    fontSize: 22,
    fontWeight: '800',
    lineHeight: 28,
  },
  statusDescription: {
    color: COLORS.textMutedOnDark,
    fontSize: 16,
    lineHeight: 24,
    marginTop: SPACING.xs,
  },
  retryButton: {
    alignItems: 'center',
    backgroundColor: COLORS.accent,
    borderRadius: RADII.md,
    elevation: 3,
    flexDirection: 'row',
    gap: SPACING.sm,
    justifyContent: 'center',
    marginTop: SPACING.lg,
    minHeight: 58,
    paddingHorizontal: SPACING.lg,
    paddingVertical: SPACING.md,
    shadowColor: COLORS.accentText,
    shadowOffset: { height: 4, width: 0 },
    shadowOpacity: 0.18,
    shadowRadius: 8,
  },
  retryButtonDisabled: {
    backgroundColor: COLORS.disabled,
    elevation: 0,
    shadowOpacity: 0,
  },
  retryButtonPressed: {
    backgroundColor: COLORS.accentPressed,
    elevation: 1,
  },
  retryButtonText: {
    color: COLORS.buttonText,
    fontSize: 18,
    fontWeight: '800',
    lineHeight: 24,
  },
  retryButtonTextDisabled: {
    color: COLORS.disabledText,
  },
  buttonArrow: {
    color: COLORS.buttonText,
    fontSize: 22,
    fontWeight: '700',
    lineHeight: 24,
  },
  disclosureButton: {
    alignItems: 'center',
    backgroundColor: COLORS.raised,
    borderColor: COLORS.lightBorder,
    borderRadius: RADII.md,
    borderWidth: 1,
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginTop: SPACING.sm,
    minHeight: 64,
    paddingHorizontal: SPACING.md,
    paddingVertical: 10,
  },
  disclosureButtonPressed: {
    backgroundColor: COLORS.accentSoft,
  },
  disclosureCopy: {
    flex: 1,
  },
  disclosureLabel: {
    color: COLORS.text,
    fontSize: 16,
    fontWeight: '700',
    lineHeight: 22,
  },
  disclosureDescription: {
    color: COLORS.textMuted,
    fontSize: 13,
    lineHeight: 19,
    marginTop: 2,
  },
  disclosureAction: {
    color: COLORS.accentText,
    fontSize: 15,
    fontWeight: '800',
    lineHeight: 22,
    marginLeft: SPACING.md,
  },
  detailsPanel: {
    backgroundColor: COLORS.surface,
    borderRadius: RADII.md,
    gap: SPACING.md,
    marginTop: SPACING.sm,
    padding: SPACING.md,
  },
  detailRow: {
    gap: SPACING.xs,
  },
  detailLabel: {
    color: COLORS.textSubtleOnDark,
    fontSize: 12,
    fontWeight: '800',
    letterSpacing: 0.9,
    lineHeight: 18,
    textTransform: 'uppercase',
  },
  detailValue: {
    color: COLORS.textOnDark,
    fontSize: 15,
    lineHeight: 22,
  },
});
