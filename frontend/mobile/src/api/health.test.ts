import { describe, expect, it, jest } from '@jest/globals';

import { getHealth, HealthResponse } from './health';

const validHealth: HealthResponse = {
  status: 'ok',
  service: 'multimedia-ai-assistant-api',
  version: '0.1.0',
  environment: 'development',
};

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response;
}

describe('getHealth', () => {
  it('requests the versioned health endpoint and returns its typed body', async () => {
    const fetchImplementation = jest.fn(async () => response(validHealth));

    await expect(
      getHealth({
        baseUrl: 'http://192.168.1.50:8000/',
        fetchImplementation: fetchImplementation as unknown as typeof fetch,
      }),
    ).resolves.toEqual(validHealth);

    expect(fetchImplementation).toHaveBeenCalledWith(
      'http://192.168.1.50:8000/api/v1/health',
      expect.objectContaining({
        headers: { Accept: 'application/json' },
        method: 'GET',
        signal: expect.any(AbortSignal),
      }),
    );
  });

  it('rejects a response that does not match the backend schema', async () => {
    const fetchImplementation = jest.fn(async () => response({ status: 'ok' }));

    await expect(
      getHealth({
        fetchImplementation: fetchImplementation as unknown as typeof fetch,
      }),
    ).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('reports non-successful HTTP responses', async () => {
    const fetchImplementation = jest.fn(async () => response({}, 503));

    await expect(
      getHealth({
        fetchImplementation: fetchImplementation as unknown as typeof fetch,
      }),
    ).rejects.toMatchObject({ code: 'http' });
  });

  it('aborts a request after the configured timeout', async () => {
    jest.useFakeTimers();
    const fetchImplementation = jest.fn(
      (_url: RequestInfo | URL, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () =>
          reject(new Error('aborted')),
        );
      }),
    ) as unknown as typeof fetch;

    const request = getHealth({ fetchImplementation, timeoutMs: 100 });
    const expectation = expect(request).rejects.toMatchObject({
      code: 'timeout',
      message: 'The service did not respond within 0.1 seconds.',
    });
    await jest.advanceTimersByTimeAsync(100);

    await expectation;
    jest.useRealTimers();
  });
});
