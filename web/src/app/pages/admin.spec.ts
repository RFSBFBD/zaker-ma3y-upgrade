import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { AdminPage } from './admin';

describe('Admin run status', () => {
  const a = () => TestBed.runInInjectionContext(() => new AdminPage());
  it('never shows awaiting approval together with an approved run', () => {
    expect(a().runStatus({ status: 'awaiting_approval', approved: true })).toBe('موافق عليه، مستني الـworker');
    expect(a().runStatus({ status: 'awaiting_approval', approved: false })).toBe('مستني موافقة');
  });
  it('translates final statuses', () => {
    expect(a().runStatus({ status: 'done' })).toBe('خلص');
    expect(a().runStatus({ status: 'failed' })).toBe('فشل');
  });
});

describe('Admin actions', () => {
  const mk = async () => {
    const { Api, ApiError } = await import('../api');
    const { vi } = await import('vitest');
    const api = TestBed.inject(Api);
    const page = TestBed.runInInjectionContext(() => new AdminPage());
    return { api, page, ApiError, vi };
  };
  it('kill switch off is saved as ai_enabled=0', async () => {
    const { api, page, vi } = await mk();
    const call = vi.spyOn(api, 'admin').mockResolvedValue({} as any);
    page.vals = { ai_enabled: '1', trial_days: '3' }; page.aiOn = false;
    await page.save();
    expect((call.mock.calls[0][2] as any).values.ai_enabled).toBe('0');
    expect(page.msg()).toBe('اتحفظ');
  });
  it('a refused save shows the error and no success note', async () => {
    const { api, page, vi, ApiError } = await mk();
    vi.spyOn(api, 'admin').mockRejectedValue(new ApiError(422, 'x', 'قيمة غلط'));
    page.vals = {}; await page.save();
    expect(page.err()).toBe('قيمة غلط'); expect(page.msg()).toBe('');
  });
  it('approving a run that is not awaiting shows the error', async () => {
    const { api, page, vi, ApiError } = await mk();
    vi.spyOn(api, 'admin').mockRejectedValue(new ApiError(409, 'not_awaiting_approval', 'التشغيل ده مش مستني موافقة.'));
    await page.approve(3);
    expect(page.err()).toContain('مستني');
  });
});

describe('Admin English', () => {
  it('shows English labels and statuses when the interface is English, Arabic otherwise', async () => {
    const { Prefs } = await import('../i18n');
    const prefs = TestBed.inject(Prefs);
    const page = TestBed.runInInjectionContext(() => new AdminPage());
    prefs.setLang('en');
    expect(page.runStatus({ status: 'done' })).toBe('Done');
    expect(page.runStatus({ status: 'awaiting_approval', approved: true })).toBe('Approved, waiting for the worker');
    expect(page.label('trial_days')).toBe('Trial days');
    expect(page.label('unknown_key')).toBe('unknown_key');
    prefs.setLang('ar');
    expect(page.runStatus({ status: 'done' })).toBe('خلص');
    expect(page.label('trial_days')).toBe('أيام التجربة');
  });
});

describe('Admin library', () => {
  it('sends the chosen faculties, "*" for all, and shows the server error', async () => {
    const { Api, ApiError } = await import('../api');
    const { vi } = await import('vitest');
    const api = TestBed.inject(Api);
    const page = TestBed.runInInjectionContext(() => new AdminPage());
    const post = vi.spyOn(api, 'adminForm').mockResolvedValue({} as any);
    vi.spyOn(api, 'admin').mockResolvedValue([] as any); vi.spyOn(api, 'meta').mockResolvedValue({ faculties: [], stages: [], levels: [] } as any);
    page.lib = { title: 'كلية', all: false, facs: { pharmacy: true, dentistry: true, nursing: false }, subjects: 'anatomy', author: 'A', source_url: 'https://x.org', license: 'CC0-1.0', attribution: '' };
    await page.addItem();
    const f = post.mock.calls[0][1] as FormData;
    expect(f.get('faculties')).toBe('pharmacy,dentistry'); expect(f.get('license')).toBe('CC0-1.0');
    page.lib.all = true; await page.addItem();
    expect((post.mock.calls[1][1] as FormData).get('faculties')).toBe('*');
    post.mockRejectedValueOnce(new ApiError(422, 'license_not_allowed', 'الترخيص ده مش مسموح'));
    await page.addItem();
    expect(page.err()).toContain('مش مسموح');
  });
});

describe('Admin journey counts', () => {
  it('shows counts only, never a name, phone or email', async () => {
    const { Api } = await import('../api');
    const { vi } = await import('vitest');
    const api = TestBed.inject(Api);
    vi.spyOn(api, 'admin').mockImplementation((async (_m: string, path: string) =>
      path === '/analytics' ? { steps: [{ step: 'signup', reached: 3, stopped_here: 1 }], per_day: [{ day: '2026-12-07', step: 'signup', count: 3 }], since: '2026-11-08', days: 30 } : []) as any);
    const page = TestBed.runInInjectionContext(() => new AdminPage());
    await page.loadAn();
    expect(page.an().steps[0].reached).toBe(3);
    expect(page.labelOf('lock_screen')).toEqual(['شاشة القفل', 'Lock screen']);
    expect(JSON.stringify(page.an())).not.toMatch(/@|\d{11}/);
  });
});
