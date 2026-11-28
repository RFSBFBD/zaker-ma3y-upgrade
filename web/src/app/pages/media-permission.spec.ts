import { describe, it, expect, vi, afterEach } from 'vitest';
import { mediaErrorMessage, requestMedia } from './media-permission';

const err = (name: string) => Object.assign(new Error(name), { name });
describe('media permission', () => {
  afterEach(() => vi.unstubAllGlobals());
  it('denied mic and camera give a message that says how to allow it', () => {
    for (const k of ['mic', 'camera'] as const) {
      const m = mediaErrorMessage(err('NotAllowedError'), k);
      expect(m).toContain('رفضت');
      expect(m).toContain('القفل');
      expect(m).toContain(k === 'mic' ? 'الميكروفون' : 'الكاميرا');
    }
  });
  it('other failures have their own message', () => {
    expect(mediaErrorMessage(err('NotFoundError'), 'camera')).toContain('مش لاقيين');
    expect(mediaErrorMessage(err('NotReadableError'), 'mic')).toContain('مشغول');
    expect(mediaErrorMessage(err('UnsupportedError'), 'mic')).toContain('https');
    expect(mediaErrorMessage(new Error('x'), 'mic')).toContain('حاول تاني');
  });
  it('asks for audio for the mic and the rear video for the camera', async () => {
    const g = vi.fn().mockResolvedValue({} as MediaStream);
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: g } });
    await requestMedia('mic'); await requestMedia('camera');
    expect(g).toHaveBeenNthCalledWith(1, { audio: true });
    expect(g).toHaveBeenNthCalledWith(2, { video: { facingMode: 'environment' } });
  });
  it('a browser without mediaDevices fails as unsupported', async () => {
    vi.stubGlobal('navigator', {});
    await expect(requestMedia('mic')).rejects.toMatchObject({ name: 'UnsupportedError' });
  });
});
