import { DefaultTheme, type Theme } from '@react-navigation/native';

export const COLORS = {
  background: '#FEF9F1',
  surface: '#08234F',
  raised: '#FFFFFF',
  border: '#D5DEE5',
  text: '#061B45',
  textMuted: '#40556F',
  accent: '#20C4A8',
  accentSoft: '#DDF8F2',
  accentText: '#087565',
} as const;

export const navigationTheme: Theme = {
  ...DefaultTheme,
  colors: {
    ...DefaultTheme.colors,
    background: COLORS.background,
    border: COLORS.border,
    card: COLORS.raised,
    primary: COLORS.accentText,
    text: COLORS.text,
  },
};
