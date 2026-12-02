import { createUnverifiedLiveKitRoom, type LiveKitTokenResponse } from './livekitSession';

describe('livekitSession scaffold', () => {
  const token: LiveKitTokenResponse = {
    token: 'jwt-placeholder',
    url: 'wss://example.invalid',
    room_name: 'room-1',
  };

  it('exposes room metadata without connecting', () => {
    const room = createUnverifiedLiveKitRoom(token);
    expect(room.snapshot.roomName).toBe('room-1');
    expect(room.snapshot.serverUrl).toBe('wss://example.invalid');
    expect(room.snapshot.state).toBe('idle');
  });

  it('refuses connect until native integration is verified', async () => {
    const room = createUnverifiedLiveKitRoom(token);
    await expect(room.connect()).rejects.toThrow(/scaffold only/i);
    expect(room.snapshot.state).toBe('error');
  });
});
