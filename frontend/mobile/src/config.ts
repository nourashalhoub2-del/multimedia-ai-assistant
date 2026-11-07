const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000';
const DEFAULT_REQUEST_TIMEOUT_MS = 5000;

function normalizeBaseUrl(value: string): string {
  return value.trim().replace(/\/+$/, '');
}

function parseTimeout(value: string | undefined): number {
  if (!value) {
    return DEFAULT_REQUEST_TIMEOUT_MS;
  }

  const timeout = Number(value);
  return Number.isFinite(timeout) && timeout > 0
    ? timeout
    : DEFAULT_REQUEST_TIMEOUT_MS;
}

export const appConfig = {
  apiBaseUrl: normalizeBaseUrl(
    process.env.EXPO_PUBLIC_API_BASE_URL ?? DEFAULT_API_BASE_URL,
  ),
  requestTimeoutMs: parseTimeout(process.env.EXPO_PUBLIC_API_TIMEOUT_MS),
} as const;
