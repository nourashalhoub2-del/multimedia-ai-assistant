import { PlaceholderScreen } from './PlaceholderScreen';
import { useLocalization } from '../localization/LocalizationProvider';

export function HistoryScreen() {
  const { copy } = useLocalization();
  return (
    <PlaceholderScreen
      description={copy.history.description}
      title={copy.history.title}
    />
  );
}
