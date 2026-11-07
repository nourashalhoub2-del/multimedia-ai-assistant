import { appConfig } from '../config';

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
}

export class HealthRequestError extends Error {
  constructor(
    message: string,
    public readonly code: 'http' | 'invalid_response' | 'network' | 'timeout',
  ) {
    super(message);
    this.name = 'HealthRequestError';
  }
}

interface HealthClientOptions {
  baseUrl?: string;
  timeoutMs?: number;
  fetchImplementation?: typeof fetch;
}

function formatTimeoutDuration(timeoutMs: number): string {
  const seconds = timeoutMs / 1000;
  const value = Number.isInteger(seconds)
    ? String(seconds)
    : seconds.toFixed(1).replace(/\.0$/, '');

  return `${value} ${seconds === 1 ? 'second' : 'seconds'}`;
}

function isHealthResponse(value: unknown): value is HealthResponse {
  if (typeof value !== 'object' || value === null) {
    return false;
  }

  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.status === 'string' &&
    typeof candidate.service === 'string' &&
    typeof candidate.version === 'string' &&
    typeof candidate.environment === 'string'
  );
}

export async function getHealth(
  options: HealthClientOptions = {},
): Promise<HealthResponse> {
  const baseUrl = (options.baseUrl ?? appConfig.apiBaseUrl).replace(/\/+$/, '');
  const timeoutMs = options.timeoutMs ?? appConfig.requestTimeoutMs;
  const fetchImplementation = options.fetchImplementation ?? fetch;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetchImplementation(`${baseUrl}/api/v1/health`, {
      headers: { Accept: 'application/json' },
      method: 'GET',
      signal: controller.signal,
    });

    if (!response.ok) {
      throw new HealthRequestError(
        `Backend returned HTTP ${response.status}.`,
        'http',
      );
    }

    const body: unknown = await response.json();
    if (!isHealthResponse(body)) {
      throw new HealthRequestError(
        'Backend returned an unexpected health response.',
        'invalid_response',
      );
    }

    return body;
  } catch (error) {
    if (error instanceof HealthRequestError) {
      throw error;
    }

    if (controller.signal.aborted) {
      throw new HealthRequestError(
        `The service did not respond within ${formatTimeoutDuration(timeoutMs)}.`,
        'timeout',
      );
    }

    throw new HealthRequestError(
      error instanceof Error ? error.message : 'Unable to reach the backend.',
      'network',
    );
  } finally {
    clearTimeout(timeout);
  }
}
