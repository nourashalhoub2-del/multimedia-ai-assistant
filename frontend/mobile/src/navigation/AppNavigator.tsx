import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { HistoryScreen } from '../screens/HistoryScreen';
import { HomeScreen } from '../screens/HomeScreen';
import { SettingsScreen } from '../screens/SettingsScreen';
import { StreamScreen } from '../screens/StreamScreen';
import { LocalizedText as Text } from '../localization/LocalizedText';
import { useLocalization } from '../localization/LocalizationProvider';
import { COLORS } from '../theme';

export type RootTabParamList = {
  Home: undefined;
  Stream: undefined;
  History: undefined;
  Settings: undefined;
};

const Tab = createBottomTabNavigator<RootTabParamList>();

type TabName = keyof RootTabParamList;

function TabLabel({
  children,
  color,
  focused,
}: {
  children: string;
  color: string;
  focused: boolean;
}) {
  return (
    <Text
      style={[
        styles.tabLabel,
        { color },
        focused && styles.tabLabelSelected,
      ]}
    >
      {children}
    </Text>
  );
}

function TabIcon({
  color,
  focused,
  name,
}: {
  color: string;
  focused: boolean;
  name: TabName;
}) {
  return (
    <View
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={styles.iconFrame}
      testID={`tab-icon-${name.toLowerCase()}`}
    >
      {name === 'Home' ? (
        <>
          <View
            style={[
              styles.homeRoof,
              {
                borderColor: color,
                borderWidth: focused ? 3 : 2,
              },
            ]}
          />
          <View
            style={[
              styles.homeBody,
              {
                backgroundColor: focused ? color : 'transparent',
                borderColor: color,
                borderWidth: focused ? 3 : 2,
              },
            ]}
          />
        </>
      ) : null}

      {name === 'Stream' ? (
        <View
          style={[
            styles.streamRing,
            { borderColor: color, borderWidth: focused ? 3 : 2 },
          ]}
        >
          <View
            style={[
              styles.streamCenter,
              {
                backgroundColor: color,
                height: focused ? 10 : 6,
                width: focused ? 10 : 6,
              },
            ]}
          />
        </View>
      ) : null}

      {name === 'History' ? (
        <View
          style={[
            styles.historyClock,
            { borderColor: color, borderWidth: focused ? 3 : 2 },
          ]}
        >
          <View style={[styles.historyHourHand, { backgroundColor: color }]} />
          <View style={[styles.historyMinuteHand, { backgroundColor: color }]} />
        </View>
      ) : null}

      {name === 'Settings' ? (
        <View
          style={[
            styles.settingsRing,
            { borderColor: color, borderWidth: focused ? 3 : 2 },
          ]}
        >
          <View
            style={[
              styles.settingsCenter,
              { backgroundColor: focused ? color : 'transparent' },
            ]}
          />
        </View>
      ) : null}
    </View>
  );
}

export function AppNavigator() {
  const { copy, direction } = useLocalization();
  const { fontScale } = useWindowDimensions();
  const { bottom: bottomInset } = useSafeAreaInsets();
  const tabBarHeight = Math.ceil(
    Math.max(68, 56 + 22 * fontScale) + bottomInset,
  );

  return (
    <Tab.Navigator
      backBehavior="history"
      initialRouteName="Home"
      screenOptions={({ route }) => ({
        headerShown: false,
        lazy: true,
        sceneStyle: styles.scene,
        tabBarActiveBackgroundColor: COLORS.accentSoft,
        tabBarActiveTintColor: COLORS.accentText,
        tabBarAllowFontScaling: true,
        tabBarInactiveTintColor: COLORS.textMuted,
        tabBarIcon: ({ color, focused }) => (
          <TabIcon color={color} focused={focused} name={route.name} />
        ),
        tabBarItemStyle: styles.tabItem,
        tabBarLabel: TabLabel,
        tabBarStyle: [styles.tabBar, { direction, height: tabBarHeight }],
      })}
    >
      <Tab.Screen
        component={HomeScreen}
        name="Home"
        options={{
          tabBarAccessibilityLabel: copy.navigation.homeLabel,
          tabBarButtonTestID: 'home-tab',
          title: copy.navigation.home,
        }}
      />
      <Tab.Screen
        component={StreamScreen}
        name="Stream"
        options={{
          tabBarAccessibilityLabel: copy.navigation.cameraLabel,
          tabBarButtonTestID: 'camera-tab',
          title: copy.navigation.camera,
        }}
      />
      <Tab.Screen
        component={HistoryScreen}
        name="History"
        options={{
          tabBarAccessibilityLabel: copy.navigation.historyLabel,
          tabBarButtonTestID: 'history-tab',
          title: copy.navigation.history,
        }}
      />
      <Tab.Screen
        component={SettingsScreen}
        name="Settings"
        options={{
          tabBarAccessibilityLabel: copy.navigation.settingsLabel,
          tabBarButtonTestID: 'settings-tab',
          title: copy.navigation.settings,
        }}
      />
    </Tab.Navigator>
  );
}

const styles = StyleSheet.create({
  scene: {
    backgroundColor: COLORS.background,
  },
  tabBar: {
    backgroundColor: COLORS.raised,
    borderTopColor: COLORS.border,
    borderTopWidth: 1,
    paddingHorizontal: 6,
    paddingTop: 6,
  },
  tabItem: {
    borderRadius: 12,
    minHeight: 56,
    minWidth: 48,
  },
  tabLabel: {
    fontSize: 12,
    fontWeight: '600',
    lineHeight: 17,
    textAlign: 'center',
  },
  tabLabelSelected: {
    fontWeight: '900',
  },
  iconFrame: {
    alignItems: 'center',
    height: 26,
    justifyContent: 'center',
    width: 28,
  },
  homeRoof: {
    borderBottomWidth: 0,
    borderRightWidth: 0,
    height: 14,
    position: 'absolute',
    top: 1,
    transform: [{ rotate: '45deg' }],
    width: 14,
  },
  homeBody: {
    borderTopWidth: 0,
    bottom: 1,
    height: 12,
    position: 'absolute',
    width: 17,
  },
  streamRing: {
    alignItems: 'center',
    borderRadius: 12,
    height: 24,
    justifyContent: 'center',
    width: 24,
  },
  streamCenter: {
    borderRadius: 5,
  },
  historyClock: {
    borderRadius: 12,
    height: 24,
    position: 'relative',
    width: 24,
  },
  historyHourHand: {
    borderRadius: 1,
    height: 7,
    left: 9,
    position: 'absolute',
    top: 4,
    width: 2,
  },
  historyMinuteHand: {
    borderRadius: 1,
    height: 2,
    left: 9,
    position: 'absolute',
    top: 9,
    width: 7,
  },
  settingsRing: {
    alignItems: 'center',
    borderRadius: 12,
    height: 24,
    justifyContent: 'center',
    width: 24,
  },
  settingsCenter: {
    borderColor: COLORS.textMuted,
    borderRadius: 4,
    borderWidth: 1,
    height: 8,
    width: 8,
  },
});
