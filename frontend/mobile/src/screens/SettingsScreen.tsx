import { useState } from 'react';
import { StatusBar } from 'expo-status-bar';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { appConfig } from '../config';
import { useHealthStatus } from '../hooks/useHealthStatus';
import { LocalizedText as Text } from '../localization/LocalizedText';
import { useLocalization } from '../localization/LocalizationProvider';
import type { AppCopy, AppLanguage } from '../localization/translations';
import { formatDuration } from '../localization/formatDuration';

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

export function SettingsScreen() {
  const { changeLanguage, copy, direction, isRTL, language } = useLocalization();
  const { status, checkConnection } = useHealthStatus(copy.settings.announcements);
  const [detailsExpanded, setDetailsExpanded] = useState(false);
  const [languageError, setLanguageError] = useState<string | null>(null);
  const statusCopy = copy.settings.status[status.kind];
  const isLoading = status.kind === 'loading';
  const statusDescription =
    status.kind === 'unavailable'
      ? getUnavailableMessage(status.code, status.message, copy.settings, appConfig.requestTimeoutMs, language)
      : statusCopy.description;
  const statusAccessibilityLabel = `${statusCopy.title}. ${statusDescription}`;

  const selectLanguage = async (nextLanguage: AppLanguage) => {
    setLanguageError(null);
    try {
      await changeLanguage(nextLanguage);
    } catch {
      setLanguageError(copy.settings.changeError);
    }
  };

  return (
    <SafeAreaView edges={['top', 'right', 'left']} style={styles.safeArea}>
      <StatusBar style="dark" />
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        contentInsetAdjustmentBehavior="automatic"
        showsVerticalScrollIndicator={false}
      >
        <View style={[styles.content, { direction }]}>
          <Text accessibilityRole="header" style={styles.heading}>
            {copy.settings.title}
          </Text>
          <Text style={styles.subtitle}>{copy.settings.description}</Text>

          <View accessibilityRole="radiogroup" style={styles.languagePanel}>
            <Text accessibilityRole="header" style={styles.languageTitle}>
              {copy.settings.languageTitle}
            </Text>
            <Text style={styles.languageDescription}>{copy.settings.languageDescription}</Text>
            <View style={styles.languageOptions}>
              {(['en', 'ar'] as const).map((option) => {
                const selected = language === option;
                const label = option === 'en' ? copy.settings.english : copy.settings.arabic;
                const accessibilityLabel = option === 'en' ? copy.settings.englishLabel : copy.settings.arabicLabel;
                return (
                  <Pressable
                    accessibilityLabel={accessibilityLabel}
                    accessibilityRole="radio"
                    accessibilityState={{ checked: selected }}
                    key={option}
                    onPress={() => void selectLanguage(option)}
                    style={({ pressed }) => [
                      styles.languageOption,
                      selected && styles.languageOptionSelected,
                      pressed && styles.disclosureButtonPressed,
                    ]}
                    testID={`language-${option}`}
                  >
                    <Text style={[styles.languageOptionText, selected && styles.languageOptionTextSelected]}>
                      {label}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
            <Text style={styles.languageNote}>{copy.settings.sessionOnly}</Text>
            {languageError ? <Text accessibilityRole="alert" style={styles.languageError}>{languageError}</Text> : null}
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
                <Text style={[styles.cardEyebrow, isRTL && styles.arabicLabel]}>{copy.settings.connectionStatus}</Text>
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
                      isRTL && styles.arabicLabel,
                      status.kind === 'connected'
                        ? styles.statusBadgeTextConnected
                        : styles.statusBadgeTextNeutral,
                    ]}
                  >
                    {statusCopy.badge}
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
                      {status.kind === 'connected' ? '✓' : status.kind === 'unavailable' ? '!' : null}
                    </Text>
                  )}
                </View>

                <View style={styles.statusText}>
                  <Text style={styles.statusTitle}>{statusCopy.title}</Text>
                  <Text style={styles.statusDescription}>{statusDescription}</Text>
                </View>
              </View>
            </View>
          </View>

          <Pressable
            accessibilityHint={copy.settings.checkHint}
            accessibilityLabel={isLoading ? statusCopy.title : copy.settings.checkAgain}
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
              {isLoading ? copy.settings.checking : copy.settings.checkAgain}
            </Text>
            {!isLoading ? (
              <Text
                accessibilityElementsHidden
                importantForAccessibility="no-hide-descendants"
                style={styles.buttonArrow}
              >
                {isRTL ? '←' : '→'}
              </Text>
            ) : null}
          </Pressable>

          <Pressable
            accessibilityHint={
              detailsExpanded
                ? copy.settings.hideHint
                : copy.settings.showHint
            }
            accessibilityLabel={copy.settings.details}
            accessibilityRole="button"
            accessibilityState={{ expanded: detailsExpanded }}
            onPress={() => setDetailsExpanded((current) => !current)}
            style={({ pressed }) => [
              styles.disclosureButton,
              pressed && styles.disclosureButtonPressed,
            ]}
          >
            <View style={styles.disclosureCopy}>
              <Text style={styles.disclosureLabel}>{copy.settings.details}</Text>
              <Text style={styles.disclosureDescription}>
                {copy.settings.detailsDescription}
              </Text>
            </View>
            <Text
              accessibilityElementsHidden
              importantForAccessibility="no-hide-descendants"
              style={styles.disclosureAction}
            >
              {detailsExpanded ? copy.settings.hide : copy.settings.show}
            </Text>
          </Pressable>

          {detailsExpanded ? (
            <View style={styles.detailsPanel}>
              {status.kind === 'connected' ? (
                <>
                  <Detail isRTL={isRTL} label={copy.settings.service} value={status.health.service} />
                  <Detail isRTL={isRTL} label={copy.settings.version} value={status.health.version} />
                  <Detail isRTL={isRTL} label={copy.settings.environment} value={status.health.environment} />
                </>
              ) : null}
              <Detail
                isRTL={isRTL}
                label={copy.settings.endpoint}
                value={`${appConfig.apiBaseUrl}/api/v1/health`}
              />
              <Detail
                isRTL={isRTL}
                label={copy.settings.timeout}
                value={formatDuration(appConfig.requestTimeoutMs, language, copy.settings.durationUnits)}
              />
            </View>
          ) : null}

        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

function getUnavailableMessage(
  code: 'http' | 'invalid_response' | 'network' | 'timeout' | 'unknown',
  message: string,
  copy: AppCopy['settings'],
  timeoutMs: number,
  language: AppLanguage,
): string {
  if (code === 'timeout') {
    return `${copy.timeoutMessage} ${formatDuration(timeoutMs, language, copy.durationUnits, 'within')}. ${copy.statusSuffix}`;
  }
  if (code === 'http') {
    const identifier = message.match(/HTTP\s+\d+/)?.[0];
    return `${copy.httpMessage}${identifier ? ` (${identifier})` : ''} ${copy.statusSuffix}`;
  }
  if (code === 'invalid_response') {
    return `${copy.invalidResponse} ${copy.statusSuffix}`;
  }
  return copy.unreachable;
}

function Detail({ isRTL, label, value }: { isRTL: boolean; label: string; value: string }) {
  return (
    <View
      accessibilityLabel={`${label}: ${value}`}
      accessible
      style={styles.detailRow}
    >
      <Text style={[styles.detailLabel, isRTL && styles.arabicLabel]}>{label}</Text>
      <Text style={[styles.detailValue, { textAlign: isRTL ? 'right' : 'left', writingDirection: 'ltr' }]}>{value}</Text>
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
  languagePanel: {
    backgroundColor: COLORS.raised,
    borderColor: COLORS.lightBorder,
    borderRadius: RADII.md,
    borderWidth: 1,
    marginTop: SPACING.xl,
    padding: SPACING.md,
  },
  languageTitle: {
    color: COLORS.text,
    fontSize: 20,
    fontWeight: '800',
    lineHeight: 28,
  },
  languageDescription: {
    color: COLORS.textMuted,
    fontSize: 15,
    lineHeight: 22,
    marginTop: SPACING.xs,
  },
  languageOptions: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: SPACING.sm,
    marginTop: SPACING.md,
  },
  languageOption: {
    alignItems: 'center',
    borderColor: COLORS.accentText,
    borderRadius: RADII.sm,
    borderWidth: 2,
    flexGrow: 1,
    justifyContent: 'center',
    minHeight: 52,
    minWidth: 120,
    paddingHorizontal: SPACING.md,
    paddingVertical: 10,
  },
  languageOptionSelected: {
    backgroundColor: COLORS.accentSoft,
    borderWidth: 3,
  },
  languageOptionText: {
    color: COLORS.text,
    fontSize: 17,
    fontWeight: '700',
    lineHeight: 24,
    textAlign: 'center',
  },
  languageOptionTextSelected: {
    color: COLORS.accentText,
    fontWeight: '900',
  },
  languageNote: {
    color: COLORS.textMuted,
    fontSize: 13,
    lineHeight: 20,
    marginTop: SPACING.sm,
  },
  languageError: {
    color: '#8A2D0B',
    fontSize: 14,
    fontWeight: '700',
    lineHeight: 21,
    marginTop: SPACING.sm,
  },
  arabicLabel: {
    letterSpacing: 0,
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
    marginStart: SPACING.md,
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
