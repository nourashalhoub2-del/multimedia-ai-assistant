import * as Speech from 'expo-speech';

import { type AppLanguage, getCopy } from '../localization/translations';

export type SpeechFailureCode =
  | 'already-speaking'
  | 'cancelled'
  | 'empty-text'
  | 'language-unavailable'
  | 'speech-error'
  | 'text-too-long'
  | 'voices-unavailable';

export class SpeechServiceError extends Error {
  constructor(
    message: string,
    readonly code: SpeechFailureCode,
  ) {
    super(message);
    this.name = 'SpeechServiceError';
  }
}

type SpeechCallbacks = {
  onDone: () => void;
  onError: (message: string) => void;
  onStart: () => void;
  onStopped: () => void;
};

type SpeakRequest = SpeechCallbacks & {
  language: string;
  text: string;
  uiLanguage?: AppLanguage;
};

export class DeviceSpeechService {
  private activeOperation = 0;
  private busy = false;
  private currentUiLanguage: AppLanguage = 'en';

  get isActive(): boolean {
    return this.busy;
  }

  async speak(request: SpeakRequest): Promise<void> {
    const text = request.text.trim();
    const language = request.language.trim();
    const uiLanguage = request.uiLanguage ?? (language.toLowerCase().startsWith('ar') ? 'ar' : 'en');
    const messages = getCopy(uiLanguage).speech;

    if (!text) {
      throw new SpeechServiceError(messages.empty, 'empty-text');
    }

    if (text.length > Speech.maxSpeechInputLength) {
      throw new SpeechServiceError(
        messages.tooLong,
        'text-too-long',
      );
    }

    if (this.busy) {
      throw new SpeechServiceError(
        messages.active,
        'already-speaking',
      );
    }

    const operation = ++this.activeOperation;
    this.busy = true;
    this.currentUiLanguage = uiLanguage;

    try {
      if (await Speech.isSpeakingAsync()) {
        throw new SpeechServiceError(
          messages.active,
          'already-speaking',
        );
      }

      this.assertCurrent(operation);
      const voices = await Speech.getAvailableVoicesAsync();
      this.assertCurrent(operation);

      if (voices.length === 0) {
        throw new SpeechServiceError(
          messages.voicesUnavailable,
          'voices-unavailable',
        );
      }

      const voice = voices.find(
        (candidate) =>
          normalizeLanguage(candidate.language) === normalizeLanguage(language),
      ) ?? voices.find(
        (candidate) => baseLanguage(candidate.language) === baseLanguage(language),
      );

      if (!voice) {
        throw new SpeechServiceError(
          messages.languageUnavailable,
          'language-unavailable',
        );
      }

      Speech.speak(text, {
        language,
        voice: voice.identifier,
        onDone: () => {
          if (this.finish(operation)) {
            request.onDone();
          }
        },
        onError: () => {
          if (this.finish(operation)) {
            request.onError(messages.outputError);
          }
        },
        onStart: () => {
          if (this.isCurrent(operation)) {
            request.onStart();
          }
        },
        onStopped: () => {
          if (this.finish(operation)) {
            request.onStopped();
          }
        },
      });
    } catch (error) {
      if (this.isCurrent(operation)) {
        this.busy = false;
      }

      if (error instanceof SpeechServiceError) {
        throw error;
      }

      throw new SpeechServiceError(
        messages.speakError,
        'speech-error',
      );
    }
  }

  async stop(): Promise<void> {
    if (!this.busy) {
      return;
    }

    this.activeOperation += 1;
    this.busy = false;

    try {
      await Speech.stop();
    } catch {
      throw new SpeechServiceError(
        getCopy(this.currentUiLanguage).speech.stopError,
        'speech-error',
      );
    }
  }

  private assertCurrent(operation: number): void {
    if (!this.isCurrent(operation)) {
      throw new SpeechServiceError(
        getCopy(this.currentUiLanguage).speech.stopped,
        'cancelled',
      );
    }
  }

  private finish(operation: number): boolean {
    if (!this.isCurrent(operation)) {
      return false;
    }

    this.busy = false;
    return true;
  }

  private isCurrent(operation: number): boolean {
    return this.activeOperation === operation;
  }
}

function normalizeLanguage(language: string): string {
  return language.replace(/_/g, '-').toLowerCase();
}

function baseLanguage(language: string): string {
  return normalizeLanguage(language).split('-')[0];
}

export const deviceSpeechService = new DeviceSpeechService();
