import { NavigationContainer } from '@react-navigation/native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { AppNavigator } from './src/navigation/AppNavigator';
import { LocalizationProvider, useLocalization } from './src/localization/LocalizationProvider';
import { navigationTheme } from './src/theme';

export default function App() {
  return (
    <SafeAreaProvider>
      <LocalizationProvider>
        <LocalizedNavigation />
      </LocalizationProvider>
    </SafeAreaProvider>
  );
}

function LocalizedNavigation() {
  const { direction } = useLocalization();

  return (
    <NavigationContainer direction={direction} theme={navigationTheme}>
      <AppNavigator />
    </NavigationContainer>
  );
}
