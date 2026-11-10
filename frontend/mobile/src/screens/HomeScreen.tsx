import { StatusBar } from 'expo-status-bar';
import {
  Image,
  ScrollView,
  StyleSheet,
  useWindowDimensions,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { QuestionComposer } from '../components/QuestionComposer';
import { LocalizedText as Text } from '../localization/LocalizedText';
import { useLocalization } from '../localization/LocalizationProvider';
import { COLORS } from '../theme';

export function HomeScreen() {
  const { copy, direction } = useLocalization();
  const { fontScale, width } = useWindowDimensions();
  const stackHeader = fontScale >= 1.3 || width < 360;

  return (
    <SafeAreaView edges={['top', 'right', 'left']} style={styles.safeArea}>
      <StatusBar style="dark" />
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        contentInsetAdjustmentBehavior="automatic"
        keyboardShouldPersistTaps="handled"
      >
        <View style={[styles.content, { direction }]}>
          <View style={[styles.header, stackHeader && styles.headerStacked]}>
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
            <View style={styles.brandCopy}>
              <Text
                accessibilityLabel={`${copy.common.appName}. ${copy.common.subtitle}.`}
                accessibilityRole="header"
                style={styles.appName}
              >
                {copy.common.appName}
              </Text>
              <Text
                accessible={false}
                importantForAccessibility="no"
                style={styles.subtitle}
              >
                {copy.common.subtitle}
              </Text>
            </View>
          </View>

          <QuestionComposer />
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
    paddingHorizontal: 20,
    paddingVertical: 32,
  },
  content: {
    alignSelf: 'center',
    maxWidth: 520,
    width: '100%',
  },
  header: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: 16,
  },
  headerStacked: {
    alignItems: 'flex-start',
    flexDirection: 'column',
    gap: 8,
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
    flexShrink: 1,
  },
  appName: {
    color: COLORS.text,
    fontSize: 30,
    fontWeight: '800',
    letterSpacing: -0.6,
    lineHeight: 36,
  },
  subtitle: {
    color: COLORS.textMuted,
    fontSize: 16,
    lineHeight: 23,
    marginTop: 2,
  },
});
