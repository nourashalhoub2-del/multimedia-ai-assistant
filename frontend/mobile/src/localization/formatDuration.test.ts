import { describe, expect, it } from '@jest/globals';

import { formatDuration, type DurationUnits } from './formatDuration';

const arabic: DurationUnits = {
  zero: 'ثانية', one: 'ثانية واحدة', two: 'ثانيتان', twoWithin: 'ثانيتين',
  few: 'ثوانٍ', many: 'ثانية', other: 'ثانية',
};

describe('formatDuration', () => {
  it.each([
    [0, '0 ثانية'],
    [1000, 'ثانية واحدة'],
    [2000, 'ثانيتان'],
    [5000, '5 ثوانٍ'],
    [11000, '11 ثانية'],
    [1500, '1.5 ثانية'],
  ])('formats %i milliseconds with Arabic plural rules', (milliseconds, expected) => {
    expect(formatDuration(milliseconds, 'ar', arabic)).toBe(expected);
  });

  it('uses the Arabic dual form required after within', () => {
    expect(formatDuration(2000, 'ar', arabic, 'within')).toBe('ثانيتين');
  });
});
