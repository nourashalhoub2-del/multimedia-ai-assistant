import type { AppLanguage } from './translations';

export type DurationUnits = {
  few: string;
  many: string;
  one: string;
  other: string;
  two: string;
  twoWithin: string;
  zero: string;
};

export function formatDuration(
  milliseconds: number,
  language: AppLanguage,
  units: DurationUnits,
  context: 'standalone' | 'within' = 'standalone',
): string {
  const seconds = milliseconds / 1000;
  const value = Number.isInteger(seconds)
    ? String(seconds)
    : seconds.toFixed(1).replace(/\.0$/, '');
  const category = new Intl.PluralRules(language === 'ar' ? 'ar' : 'en').select(seconds);

  if (language === 'ar') {
    if (category === 'one') {
      return units.one;
    }
    if (category === 'two') {
      return context === 'within' ? units.twoWithin : units.two;
    }
  }

  return `${value} ${units[category]}`;
}
