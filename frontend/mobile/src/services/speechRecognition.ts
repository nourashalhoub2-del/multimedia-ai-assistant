import {
  ExpoSpeechRecognitionModule,
  type ExpoSpeechRecognitionErrorCode,
} from 'expo-speech-recognition';

import { type AppLanguage, SPEECH_LOCALES } from '../localization/translations';

export type RecognitionErrorCode =
  | 'alreadyActive'
  | 'audio'
  | 'busy'
  | 'device'
  | 'language'
  | 'network'
  | 'noSpeech'
  | 'permission'
  | 'service'
  | 'unavailable';

export class SpeechRecognitionServiceError extends Error {
  constructor(readonly code: RecognitionErrorCode) {
    super(code);
    this.name = 'SpeechRecognitionServiceError';
  }
}

export type RecognitionPermission = {
  canAskAgain: boolean;
  granted: boolean;
  status: string;
};

type RemovableSubscription = { remove(): void };

export type RecognitionCallbacks = {
  onEnd: () => void;
  onError: (code: RecognitionErrorCode) => void;
  onResult: (transcript: string) => void;
  onStart: () => void;
};

export interface SpeechRecognitionClient {
  readonly isActive: boolean;
  abort(): void;
  getPermission(): Promise<RecognitionPermission>;
  requestPermission(): Promise<RecognitionPermission>;
  start(callbacks: RecognitionCallbacks, language?: AppLanguage): void;
  stop(): void;
}

export class DeviceSpeechRecognitionService
  implements SpeechRecognitionClient
{
  private active = false;
  private callbacks: RecognitionCallbacks | null = null;
  private draining = false;
  private subscriptions: RemovableSubscription[] = [];
  private operation = 0;

  get isActive(): boolean {
    return this.active;
  }

  getPermission(): Promise<RecognitionPermission> {
    return ExpoSpeechRecognitionModule.getPermissionsAsync();
  }

  requestPermission(): Promise<RecognitionPermission> {
    return ExpoSpeechRecognitionModule.requestPermissionsAsync();
  }

  start(callbacks: RecognitionCallbacks, language: AppLanguage = 'en'): void {
    if (this.active) {
      throw new SpeechRecognitionServiceError('alreadyActive');
    }

    if (!ExpoSpeechRecognitionModule.isRecognitionAvailable()) {
      throw new SpeechRecognitionServiceError('unavailable');
    }

    this.active = true;
    this.draining = false;
    this.callbacks = callbacks;
    const operation = ++this.operation;
    this.subscriptions = [
      ExpoSpeechRecognitionModule.addListener('start', () => {
        if (this.acceptsEvents(operation)) {
          this.callbacks?.onStart();
        }
      }),
      ExpoSpeechRecognitionModule.addListener('result', (event) => {
        if (!this.acceptsEvents(operation)) {
          return;
        }

        const transcript = event.results[0]?.transcript.trim();
        if (transcript) {
          this.callbacks?.onResult(transcript);
        }
      }),
      ExpoSpeechRecognitionModule.addListener('error', (event) => {
        if (!this.acceptsEvents(operation) || event.error === 'aborted') {
          return;
        }

        this.callbacks?.onError(getRecognitionErrorCode(event.error));
      }),
      ExpoSpeechRecognitionModule.addListener('end', () => {
        if (!this.isCurrent(operation)) {
          return;
        }

        const callbacksAtEnd = this.callbacks;
        this.reset();
        callbacksAtEnd?.onEnd();
      }),
    ];

    try {
      ExpoSpeechRecognitionModule.start({
        continuous: false,
        interimResults: true,
        lang: SPEECH_LOCALES[language],
        maxAlternatives: 1,
      });
    } catch (error) {
      if (this.isCurrent(operation)) {
        this.reset();
      }
      throw error;
    }
  }

  stop(): void {
    if (this.active) {
      ExpoSpeechRecognitionModule.stop();
    }
  }

  abort(): void {
    if (!this.active) {
      return;
    }

    try {
      this.draining = true;
      ExpoSpeechRecognitionModule.abort();
    } catch (error) {
      this.reset();
      throw error;
    }
  }

  private isCurrent(operation: number): boolean {
    return this.active && this.operation === operation;
  }

  private acceptsEvents(operation: number): boolean {
    return this.isCurrent(operation) && !this.draining;
  }

  private reset(): void {
    this.subscriptions.forEach((subscription) => subscription.remove());
    this.subscriptions = [];
    this.callbacks = null;
    this.active = false;
    this.draining = false;
  }
}

function getRecognitionErrorCode(
  code: ExpoSpeechRecognitionErrorCode,
): RecognitionErrorCode {
  switch (code) {
    case 'network':
      return 'network';
    case 'no-speech':
    case 'speech-timeout':
      return 'noSpeech';
    case 'not-allowed':
      return 'permission';
    case 'language-not-supported':
      return 'language';
    case 'service-not-allowed':
      return 'service';
    case 'busy':
      return 'busy';
    case 'audio-capture':
      return 'audio';
    default:
      return 'device';
  }
}

export const deviceSpeechRecognitionService =
  new DeviceSpeechRecognitionService();
