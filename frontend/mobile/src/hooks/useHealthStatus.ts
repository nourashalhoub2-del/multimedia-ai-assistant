import { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

import { getHealth, HealthRequestError, HealthResponse } from '../api/health';

export type ConnectionStatus =
  | { kind: 'loading' }
  | { kind: 'connected'; health: HealthResponse }
  | { code: HealthRequestError['code'] | 'unknown'; kind: 'unavailable'; message: string };

type HealthAnnouncements = {
  connected: string;
  loading: string;
  unavailable: string;
};

export function useHealthStatus(announcements: HealthAnnouncements) {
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
          code: error instanceof HealthRequestError ? error.code : 'unknown',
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
        ? announcements.loading
        : status.kind === 'connected'
          ? announcements.connected
          : announcements.unavailable;

    AccessibilityInfo.announceForAccessibility(announcement);
  }, [announcements, status.kind]);

  return { status, checkConnection };
}
