import { createContext, type ReactNode, useCallback, useContext, useMemo, useState } from 'react';

import { deviceSpeechService } from '../services/speech';
import { deviceSpeechRecognitionService } from '../services/speechRecognition';
import { type AppCopy, type AppLanguage, getCopy, SPEECH_LOCALES } from './translations';

type LocalizationValue = {
  changeLanguage(language: AppLanguage): Promise<void>;
  copy: AppCopy;
  direction: 'ltr' | 'rtl';
  isRTL: boolean;
  language: AppLanguage;
  speechLocale: string;
};

const defaultValue: LocalizationValue = {
  changeLanguage: async () => undefined,
  copy: getCopy('en'),
  direction: 'ltr',
  isRTL: false,
  language: 'en',
  speechLocale: SPEECH_LOCALES.en,
};

const LocalizationContext = createContext<LocalizationValue>(defaultValue);

export function LocalizationProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<AppLanguage>('en');

  const changeLanguage = useCallback(async (nextLanguage: AppLanguage) => {
    if (nextLanguage === language) {
      return;
    }

    if (deviceSpeechRecognitionService.isActive) {
      deviceSpeechRecognitionService.abort();
    }
    await deviceSpeechService.stop();
    setLanguage(nextLanguage);
  }, [language]);

  const value = useMemo<LocalizationValue>(() => ({
    changeLanguage,
    copy: getCopy(language),
    direction: language === 'ar' ? 'rtl' : 'ltr',
    isRTL: language === 'ar',
    language,
    speechLocale: SPEECH_LOCALES[language],
  }), [changeLanguage, language]);

  return (
    <LocalizationContext.Provider value={value}>
      {children}
    </LocalizationContext.Provider>
  );
}

export function useLocalization(): LocalizationValue {
  return useContext(LocalizationContext);
}
