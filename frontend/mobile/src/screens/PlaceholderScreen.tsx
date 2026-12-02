import { ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { LocalizedText as Text } from '../localization/LocalizedText';
import { useLocalization } from '../localization/LocalizationProvider';
import { COLORS } from '../theme';

type PlaceholderScreenProps = {
  description: string;
  title: string;
};

export function PlaceholderScreen({
  description,
  title,
}: PlaceholderScreenProps) {
  const { copy, direction } = useLocalization();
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
            <Text accessibilityRole="header" style={styles.title}>
              {title}
            </Text>
            <Text style={styles.description}>{description}</Text>
          </View>
        </View>
      </ScrollView>
    </SafeAreaView>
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
  title: {
    color: COLORS.text,
    fontSize: 28,
    fontWeight: '800',
    lineHeight: 36,
  },
  description: {
    color: COLORS.textMuted,
    fontSize: 17,
    lineHeight: 26,
    marginTop: 12,
  },
});
