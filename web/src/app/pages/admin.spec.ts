import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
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

describe('Admin lock button follows the account state', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));

  const u = (id: number, access: string, extra: object = {}) => ({
    id, name: 'طالب ' + id, phone: '0100000000' + id, access, derived_bytes: 0, quota_bytes: 1048576,
    phone_pending: false, deleted_at: null, purge_at: null, same_network_signups: 0, ai_limits: null,
    reset_active_until: null, verify_active_until: null, ...extra,
  });

  async function mount(users: any[]) {
    const { Api } = await import('../api');
    const { vi } = await import('vitest');
    const api = TestBed.inject(Api);
    vi.spyOn(api, 'admin').mockImplementation(async (_m: string, path: string) => {
      if (path === '/overview') {
        return { setting_defaults: {}, settings: {}, ai: { connected: true, model: 'm', privacy_note: null },
                 spent_today_usd: 0, users: users.length } as any;
      }
      if (path === '/users') return users as any;
      return [] as any;
    });
    vi.spyOn(api, 'meta').mockResolvedValue({ faculties: [] } as any);
    const f = TestBed.createComponent(AdminPage);
    f.detectChanges();
    await f.componentInstance.load();
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }

  it('a locked account offers «فتح» and no «قفل»', async () => {
    const el = await mount([u(1, 'locked')]);
    const unlock = el.querySelector('[data-unlock="1"]') as HTMLElement;
    expect(unlock).toBeTruthy();
    expect(unlock.textContent).toContain('فتح');
    expect(el.querySelector('[data-lock="1"]')).toBeNull();
  });

  it('an active account still offers «قفل»', async () => {
    const el = await mount([u(2, 'active')]);
    const lock = el.querySelector('[data-lock="2"]') as HTMLElement;
    expect(lock).toBeTruthy();
    expect(lock.textContent).toContain('قفل');
    expect(el.querySelector('[data-unlock="2"]')).toBeNull();
  });

  it('a new signup waiting for its number is not unlocked by this button', async () => {
    const el = await mount([u(3, 'locked', { phone_pending: true })]);
    expect(el.querySelector('[data-unlock="3"]')).toBeNull();
  });
});
