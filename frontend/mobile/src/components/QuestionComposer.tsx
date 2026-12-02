import { useIsFocused } from '@react-navigation/native';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AppState,
  Linking,
  Pressable,
  StyleSheet,
  TextInput,
  View,
} from 'react-native';

import {
  deviceSpeechRecognitionService,
  type RecognitionPermission,
  type RecognitionErrorCode,
  SpeechRecognitionServiceError,
  type SpeechRecognitionClient,
} from '../services/speechRecognition';
import { deviceSpeechService, type DeviceSpeechService } from '../services/speech';
import { LocalizedText as Text } from '../localization/LocalizedText';
import { useLocalization } from '../localization/LocalizationProvider';
import { COLORS } from '../theme';

type PermissionState = 'blocked' | 'checking' | 'error' | 'granted' | 'requestable';
type ListeningState = 'error' | 'idle' | 'listening' | 'requesting' | 'starting' | 'stopping';
type StatusKey = keyof ReturnType<typeof useLocalization>['copy']['assistant']['status'];

export function QuestionComposer({
  onActivityChange,
  outputSpeechActive = false,
  outputService = deviceSpeechService,
  service = deviceSpeechRecognitionService,
}: {
  onActivityChange?: (active: boolean) => void;
  outputSpeechActive?: boolean;
  outputService?: DeviceSpeechService;
  service?: SpeechRecognitionClient;
}) {
  const { copy, direction, isRTL, language } = useLocalization();
  const isFocused = useIsFocused();
  const mounted = useRef(true);
  const appState = useRef(AppState.currentState);
  const attempt = useRef(0);
  const cancelled = useRef(false);
  const focused = useRef(isFocused);
  const outputActive = useRef(outputSpeechActive);
  const pendingError = useRef<RecognitionErrorCode | null>(null);
  const phaseRef = useRef<ListeningState>('idle');
  focused.current = isFocused;
  outputActive.current = outputSpeechActive;
  const [permission, setPermission] = useState<PermissionState>('checking');
  const [phase, setPhase] = useState<ListeningState>('idle');
  const [messageKey, setMessageKey] = useState<StatusKey>('checkingPermission');
  const [errorCode, setErrorCode] = useState<RecognitionErrorCode | null>(null);
  const [transcript, setTranscript] = useState('');
  const active =
    phase === 'listening' ||
    phase === 'requesting' ||
    phase === 'starting' ||
    phase === 'stopping';
  const displayMessage = outputSpeechActive
    ? copy.assistant.status.ttsActive
    : errorCode ? copy.assistant.errors[errorCode] : copy.assistant.status[messageKey];

  const updateMessage = useCallback((key: StatusKey) => {
    setMessageKey(key);
    setErrorCode(null);
  }, []);

  const updatePhase = useCallback((nextPhase: ListeningState) => {
    phaseRef.current = nextPhase;
    if (mounted.current) {
      setPhase(nextPhase);
    }
  }, []);

  useEffect(() => {
    onActivityChange?.(active);
  }, [active, onActivityChange]);

  const applyPermission = useCallback((result: RecognitionPermission) => {
    if (!mounted.current) {
      return;
    }

    if (result.granted) {
      setPermission('granted');
      updateMessage('ready');
    } else if (result.canAskAgain) {
      setPermission('requestable');
      updateMessage('permissionNeeded');
    } else {
      setPermission('blocked');
      updateMessage('permissionBlocked');
    }
  }, [updateMessage]);

  const refreshPermission = useCallback(async () => {
    if (
      !mounted.current ||
      phaseRef.current === 'requesting' ||
      phaseRef.current === 'starting' ||
      phaseRef.current === 'listening' ||
      phaseRef.current === 'stopping'
    ) {
      return;
    }

    setPermission('checking');
    updateMessage('checkingPermission');
    try {
      applyPermission(await service.getPermission());
    } catch {
      if (mounted.current) {
        setPermission('error');
        updateMessage('permissionError');
      }
    }
  }, [applyPermission, service, updateMessage]);

  const cancelForLifecycle = useCallback(() => {
    attempt.current += 1;
    const hadPendingOrActiveWork =
      phaseRef.current === 'requesting' ||
      phaseRef.current === 'starting' ||
      phaseRef.current === 'listening' ||
      phaseRef.current === 'stopping' ||
      service.isActive;

    if (!hadPendingOrActiveWork) {
      return;
    }

    cancelled.current = true;
    pendingError.current = null;
    if (service.isActive) {
      updatePhase('stopping');
      updateMessage('stopping');
      service.abort();
    } else {
      updatePhase('idle');
      updateMessage('stopped');
    }
  }, [service, updateMessage, updatePhase]);

  useEffect(() => {
    mounted.current = true;
    void refreshPermission();

    const subscription = AppState.addEventListener('change', (state) => {
      appState.current = state;
      if (state === 'active') {
        void refreshPermission();
      } else {
        cancelForLifecycle();
      }
    });

    return () => {
      attempt.current += 1;
      mounted.current = false;
      subscription.remove();
      if (service.isActive) {
        service.abort();
      }
      onActivityChange?.(false);
    };
  }, [cancelForLifecycle, onActivityChange, refreshPermission, service]);

  useEffect(() => {
    if (!isFocused) {
      cancelForLifecycle();
    }
  }, [cancelForLifecycle, isFocused]);

  useEffect(() => {
    if (outputSpeechActive) {
      cancelForLifecycle();
    }
  }, [cancelForLifecycle, outputSpeechActive]);

  const canContinueAttempt = useCallback(
    (currentAttempt: number) =>
      mounted.current &&
      attempt.current === currentAttempt &&
      focused.current &&
      appState.current === 'active' &&
      !outputActive.current &&
      !outputService.isActive,
    [outputService],
  );

  const resetAttemptBlockedBySpeech = useCallback(
    (currentAttempt: number) => {
      if (
        mounted.current &&
        attempt.current === currentAttempt &&
        focused.current &&
        appState.current === 'active' &&
        (outputActive.current || outputService.isActive)
      ) {
        updatePhase('idle');
        updateMessage('ttsActive');
      }
    },
    [outputService, updateMessage, updatePhase],
  );

  const startListening = async () => {
    if (
      active ||
      outputSpeechActive ||
      outputService.isActive ||
      !isFocused
    ) {
      return;
    }

    const currentAttempt = ++attempt.current;
    cancelled.current = false;
    pendingError.current = null;
    updatePhase('requesting');
    updateMessage('checkingAccess');

    try {
      let currentPermission = await service.getPermission();
      if (!canContinueAttempt(currentAttempt)) {
        resetAttemptBlockedBySpeech(currentAttempt);
        return;
      }
      if (!currentPermission.granted) {
        if (!currentPermission.canAskAgain) {
          applyPermission(currentPermission);
          updatePhase('idle');
          return;
        }
        currentPermission = await service.requestPermission();
        if (!canContinueAttempt(currentAttempt)) {
          resetAttemptBlockedBySpeech(currentAttempt);
          return;
        }
      }

      if (!currentPermission.granted) {
        applyPermission(currentPermission);
        updatePhase('idle');
        return;
      }

      applyPermission(currentPermission);
      updatePhase('starting');
      updateMessage('starting');
      service.start({
        onEnd: () => {
          if (mounted.current) {
            const recognitionError = pendingError.current;
            pendingError.current = null;
            if (cancelled.current) {
              cancelled.current = false;
              updatePhase('idle');
              updateMessage('stopped');
            } else if (recognitionError) {
              updatePhase('error');
              setErrorCode(recognitionError);
            } else {
              updatePhase('idle');
              updateMessage('finished');
            }
          }
        },
        onError: (recognitionError) => {
          if (mounted.current) {
            pendingError.current = recognitionError;
            updatePhase('stopping');
            setErrorCode(recognitionError);
          }
        },
        onResult: setTranscript,
        onStart: () => {
          if (mounted.current) {
            updatePhase('listening');
            updateMessage('listening');
          }
        },
      }, language);
    } catch (error) {
      if (canContinueAttempt(currentAttempt)) {
        updatePhase('error');
        setErrorCode(
          error instanceof SpeechRecognitionServiceError
            ? error.code
            : 'device',
        );
      } else {
        resetAttemptBlockedBySpeech(currentAttempt);
      }
    }
  };

  const stopListening = () => {
    if (!service.isActive) {
      return;
    }
    updatePhase('stopping');
    updateMessage('stopping');
    service.stop();
  };

  const startDisabled =
    active ||
    outputSpeechActive ||
    outputService.isActive ||
    permission === 'checking' ||
    permission === 'error' ||
    permission === 'blocked' ||
    !isFocused;
  const stopDisabled = phase !== 'starting' && phase !== 'listening';

  return (
    <View style={[styles.section, { direction }]} testID="question-composer">
      <Text accessibilityRole="header" style={styles.title}>
        {copy.assistant.title}
      </Text>
      <Text style={styles.description}>
        {copy.assistant.description}
      </Text>
      <Text style={styles.language}>{copy.assistant.language}</Text>

      <TextInput
        accessibilityHint={copy.assistant.questionHint}
        accessibilityLabel={copy.assistant.questionLabel}
        editable={!active}
        multiline
        onChangeText={setTranscript}
        placeholder={copy.assistant.questionPlaceholder}
        placeholderTextColor={COLORS.textMuted}
        style={[styles.input, { textAlign: isRTL ? 'right' : 'left', writingDirection: isRTL ? 'rtl' : 'ltr' }]}
        value={transcript}
      />

      <View style={styles.actions}>
        <Pressable
          accessibilityHint={copy.assistant.accessibility.startHint}
          accessibilityLabel={copy.assistant.startListening}
          accessibilityRole="button"
          accessibilityState={{ busy: phase === 'requesting' || phase === 'starting', disabled: startDisabled }}
          disabled={startDisabled}
          onPress={() => void startListening()}
          style={({ pressed }) => [
            styles.primaryButton,
            startDisabled && styles.buttonDisabled,
            pressed && !startDisabled && styles.buttonPressed,
          ]}
        >
          <Text style={styles.primaryButtonText}>
            {phase === 'requesting' || phase === 'starting'
              ? copy.assistant.starting
              : copy.assistant.startListening}
          </Text>
        </Pressable>

        <Pressable
          accessibilityHint={copy.assistant.accessibility.stopHint}
          accessibilityLabel={copy.assistant.stopListening}
          accessibilityRole="button"
          accessibilityState={{ busy: phase === 'stopping', disabled: stopDisabled }}
          disabled={stopDisabled}
          onPress={stopListening}
          style={({ pressed }) => [
            styles.secondaryButton,
            stopDisabled && styles.buttonDisabled,
            pressed && !stopDisabled && styles.secondaryButtonPressed,
          ]}
        >
          <Text style={styles.secondaryButtonText}>
            {phase === 'stopping'
              ? copy.assistant.stopping
              : copy.assistant.stopListening}
          </Text>
        </Pressable>
      </View>

      {permission === 'blocked' ? (
        <Pressable
          accessibilityHint={copy.assistant.accessibility.settingsHint}
          accessibilityLabel={copy.assistant.accessibility.settingsLabel}
          accessibilityRole="button"
          onPress={() => void Linking.openSettings()}
          style={({ pressed }) => [
            styles.settingsButton,
            pressed && styles.secondaryButtonPressed,
          ]}
        >
          <Text style={styles.secondaryButtonText}>{copy.assistant.openSettings}</Text>
        </Pressable>
      ) : null}

      {permission === 'error' ? (
        <Pressable
          accessibilityHint={copy.assistant.accessibility.permissionHint}
          accessibilityLabel={copy.assistant.accessibility.permissionLabel}
          accessibilityRole="button"
          onPress={() => void refreshPermission()}
          style={({ pressed }) => [
            styles.settingsButton,
            pressed && styles.secondaryButtonPressed,
          ]}
        >
          <Text style={styles.secondaryButtonText}>{copy.assistant.checkPermission}</Text>
        </Pressable>
      ) : null}

      <Text accessibilityLabel={`${copy.assistant.statusLabel}: ${displayMessage}`} style={styles.status}>
        {displayMessage}
      </Text>
      <Text style={styles.unavailable}>{copy.assistant.unavailable}</Text>
      <Text style={styles.note}>
        {copy.assistant.privacyNote}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  section: {
    backgroundColor: COLORS.raised,
    borderColor: COLORS.border,
    borderRadius: 18,
    borderWidth: 1,
    marginTop: 20,
    padding: 20,
  },
  title: { color: COLORS.text, fontSize: 22, fontWeight: '800', lineHeight: 29 },
  description: { color: COLORS.textMuted, fontSize: 16, lineHeight: 24, marginTop: 6 },
  language: { color: COLORS.accentText, fontSize: 14, fontWeight: '700', lineHeight: 20, marginTop: 10 },
  input: {
    backgroundColor: COLORS.background,
    borderColor: COLORS.border,
    borderRadius: 12,
    borderWidth: 1,
    color: COLORS.text,
    fontSize: 17,
    lineHeight: 25,
    marginTop: 14,
    minHeight: 96,
    paddingHorizontal: 14,
    paddingVertical: 12,
    textAlignVertical: 'top',
  },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginTop: 14 },
  primaryButton: {
    alignItems: 'center', backgroundColor: COLORS.accent, borderRadius: 12,
    flexGrow: 1, justifyContent: 'center', minHeight: 52, minWidth: 150,
    paddingHorizontal: 18, paddingVertical: 12,
  },
  secondaryButton: {
    alignItems: 'center', backgroundColor: COLORS.raised, borderColor: COLORS.accentText,
    borderRadius: 12, borderWidth: 2, flexGrow: 1, justifyContent: 'center',
    minHeight: 52, minWidth: 150, paddingHorizontal: 18, paddingVertical: 10,
  },
  settingsButton: {
    alignItems: 'center', borderColor: COLORS.accentText, borderRadius: 12,
    borderWidth: 2, justifyContent: 'center', marginTop: 10, minHeight: 52,
    paddingHorizontal: 18, paddingVertical: 10,
  },
  buttonDisabled: { opacity: 0.5 },
  buttonPressed: { backgroundColor: '#16AA91' },
  secondaryButtonPressed: { backgroundColor: COLORS.accentSoft },
  primaryButtonText: { color: COLORS.text, fontSize: 17, fontWeight: '800', lineHeight: 24 },
  secondaryButtonText: { color: COLORS.accentText, fontSize: 17, fontWeight: '800', lineHeight: 24 },
  status: { color: COLORS.text, fontSize: 15, fontWeight: '700', lineHeight: 22, marginTop: 14 },
  unavailable: {
    color: COLORS.text,
    fontSize: 16,
    fontWeight: '800',
    lineHeight: 24,
    marginTop: 14,
  },
  note: { color: COLORS.textMuted, fontSize: 14, lineHeight: 21, marginTop: 6 },
});
