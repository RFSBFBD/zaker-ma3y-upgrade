import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api, ApiError } from './api';

function reply(status: number, body: unknown) {
  return vi.fn().mockResolvedValue({ status, ok: status < 400, json: async () => body });
}

describe('Api', () => {
  let api: Api;
  beforeEach(() => { api = TestBed.inject(Api); });
  afterEach(() => vi.unstubAllGlobals());

  it('maps a backend error code to an Arabic message', async () => {
    vi.stubGlobal('fetch', reply(403, { detail: 'bad_origin' }));
    const e = await api.lectures().catch((x: any) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e.status).toBe(403);
    expect(e.code).toBe('bad_origin');
    expect(/[\u0600-\u06FF]/.test(e.message)).toBe(true);
  });

  it('uses the server Arabic message when the detail is an object', async () => {
    vi.stubGlobal('fetch', reply(403, { detail: { code: 'locked', message: 'الحساب مقفول.' } }));
    const e: any = await api.lectures().catch((x: any) => x);
    expect(e.code).toBe('locked');
    expect(e.message).toBe('الحساب مقفول.');
  });

  it('shows the Arabic quota message, never the raw code', async () => {
    vi.stubGlobal('fetch', reply(422, { detail: 'mb' }));
    const e: any = await api.admin('POST', '/users/1/quota', { mb: 999999 }).catch((x: any) => x);
    expect(e.message).not.toBe('mb');
    expect(e.message).toContain('5000');
  });

  it('falls back to a generic Arabic message for unknown codes', async () => {
    vi.stubGlobal('fetch', reply(500, {}));
    const e = await api.lectures().catch((x: any) => x);
    expect(e.code).toBe('error');
    expect(/[\u0600-\u06FF]/.test(e.message)).toBe(true);
  });

  it('sends the CSRF token on writes only', async () => {
    api.me.set({ csrf: 'tok123' } as any);
    const f = reply(200, {});
    vi.stubGlobal('fetch', f);
    await api.lectures();
    await api.addSubject('x');
    expect(f.mock.calls[0][1].headers['x-csrf-token']).toBeUndefined();
    expect(f.mock.calls[1][1].headers['x-csrf-token']).toBe('tok123');
  });

  it('treats 204 as success with no body', async () => {
    vi.stubGlobal('fetch', reply(204, null));
    await expect(api.remove(1)).resolves.toBeUndefined();
  });

  it('boot clears the session on 401 and marks the app ready', async () => {
    api.me.set({ csrf: 'x' } as any);
    vi.stubGlobal('fetch', reply(401, { detail: 'unauthorized' }));
    await api.boot();
    expect(api.me()).toBeNull();
    expect(api.ready()).toBe(true);
  });
});
