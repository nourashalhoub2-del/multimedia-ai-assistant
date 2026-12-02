import { Text, type TextProps } from 'react-native';

import { useLocalization } from './LocalizationProvider';

export function LocalizedText({ style, ...props }: TextProps) {
  const { isRTL } = useLocalization();

  return (
    <Text
      {...props}
      style={[
        { textAlign: isRTL ? 'right' : 'left', writingDirection: isRTL ? 'rtl' : 'ltr' },
        style,
      ]}
    />
  );
}
