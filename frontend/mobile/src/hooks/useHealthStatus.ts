import { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

import { getHealth, HealthResponse } from '../api/health';

export type ConnectionStatus =
  | { kind: 'loading' }
  | { kind: 'connected'; health: HealthResponse }
  | { kind: 'unavailable'; message: string };

export function useHealthStatus() {
  const [status, setStatus] = useState<ConnectionStatus>({ kind: 'loading' });
  const requestNumber = useRef(0);
  const lastAnnouncedStatus = useRef<ConnectionStatus['kind'] | null>(null);

  const checkConnection = useCallback(async () => {
    const currentRequest = ++requestNumber.current;
    setStatus({ kind: 'loading' });

    try {
      const health = await getHealth();
      if (currentRequest === requestNumber.current) {
        setStatus({ kind: 'connected', health });
      }
    } catch (error) {
      if (currentRequest === requestNumber.current) {
        setStatus({
          kind: 'unavailable',
          message:
            error instanceof Error
              ? error.message
              : 'Unable to reach the backend.',
        });
      }
    }
  }, []);

  useEffect(() => {
    void checkConnection();
    return () => {
      requestNumber.current += 1;
    };
  }, [checkConnection]);

  useEffect(() => {
    if (lastAnnouncedStatus.current === status.kind) {
      return;
    }

    lastAnnouncedStatus.current = status.kind;
    const announcement =
      status.kind === 'loading'
        ? 'Checking backend connection.'
        : status.kind === 'connected'
          ? 'Backend connected.'
          : 'Backend unavailable. You can retry the connection.';

    AccessibilityInfo.announceForAccessibility(announcement);
  }, [status.kind]);

  return { status, checkConnection };
}
