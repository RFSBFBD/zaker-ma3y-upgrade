import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api, ApiError, RETRY_DELAYS_MS } from './api';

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

  describe('upload retry', () => {
    let calls: FakeX[];
    class FakeX {
      static plan: { status: number; body: string }[] = [];
      upload: any = {}; status = 0; responseText = ''; onload: any; onerror: any; ontimeout: any; onabort: any;
      open() { calls.push(this); }
      setRequestHeader() {}
      send() {
        const p = FakeX.plan.shift()!;
        setTimeout(() => {
          this.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 });
          if (p.status === 0) this.onerror(); else { this.status = p.status; this.responseText = p.body; this.onload(); }
        }, 0);
      }
    }
    beforeEach(() => { calls = []; RETRY_DELAYS_MS.v = [1, 1, 1]; vi.stubGlobal('XMLHttpRequest', FakeX); vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ status: 200, ok: true, json: async () => ({}) })); });

    it('retries a network drop by itself and then succeeds, reporting progress', async () => {
      FakeX.plan = [{ status: 0, body: '' }, { status: 200, body: '{"id":7}' }];
      const seen: number[] = [];
      const r: any = await api.upload(new FormData(), p => seen.push(p));
      expect(r.id).toBe(7); expect(calls.length).toBe(2); expect(seen).toContain(50);
    });

    it('does not retry a clear refusal', async () => {
      FakeX.plan = [{ status: 422, body: '{"detail":{"code":"bad_file","message":"الملف مش مدعوم."}}' }];
      const e: any = await api.upload(new FormData()).catch((x: any) => x);
      expect(calls.length).toBe(1); expect(e.message).toBe('الملف مش مدعوم.');
    });

    it('after 4 failed tries reports to the admin and shows a calm message', async () => {
      FakeX.plan = [0, 0, 0, 0].map(() => ({ status: 503, body: '{}' }));
      const e: any = await api.upload(new FormData()).catch((x: any) => x);
      expect(calls.length).toBe(4); expect(e.code).toBe('upload_failed');
      expect(e.message).not.toMatch(/503|error/i);
      const urls = (fetch as any).mock.calls.map((c: any[]) => c[0]);
      expect(urls).toContain('/api/client-errors');
    });
  });
});

describe('a raw server detail never reaches the student', () => {
  it('shows the Arabic line for an unknown 500 body and keeps the raw text in the console', async () => {
    const { Api, SERVER_DOWN } = await import('./api');
    const api = TestBed.inject(Api);
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    vi.stubGlobal('fetch', reply(500, { detail: 'boom' }));
    const err = await api.lectures().catch((e: any) => e) as { message: string };
    expect(err.message).toBe(SERVER_DOWN);
    expect(err.message).not.toContain('boom');
    expect(warn).toHaveBeenCalled();
    warn.mockRestore();
  });

  it('names the field when FastAPI answers a bad payload with an array', async () => {
    const { Api, FRIENDLY } = await import('./api');
    const api = TestBed.inject(Api);
    vi.stubGlobal('fetch', reply(422, { detail: [{ loc: ['body', 'phone'], msg: 'field required', type: 'missing' }] }));
    const err = await api.lectures().catch((e: any) => e) as { message: string };
    expect(err.message).toContain('رقم الموبايل');
    expect(err.message).not.toBe(FRIENDLY);
  });

  it('still shows the Arabic message the server sends for a known code', async () => {
    const { Api } = await import('./api');
    const api = TestBed.inject(Api);
    vi.stubGlobal('fetch', reply(409, { detail: { code: 'not_awaiting_approval', message: 'التشغيل ده مش مستني موافقة.' } }));
    const err = await api.lecture(1).catch((e: any) => e) as { message: string };
    expect(err.message).toBe('التشغيل ده مش مستني موافقة.');
  });
});
