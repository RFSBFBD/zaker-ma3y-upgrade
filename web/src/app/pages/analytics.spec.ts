import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { AnalyticsPage } from './analytics';

const R = {
  days: 14,
  totals: { visitors: 12, sessions: 15, pageviews: 40, events: 6 },
  funnel: [
    { id: 'landing', label: 'شاف اللاندنج', visitors: 12 },
    { id: 'account', label: 'فتح صفحة الحساب', visitors: 5 },
    { id: 'signed_up', label: 'أنشأ حساب', visitors: 3 },
    { id: 'logged_in', label: 'دخل بحسابه', visitors: 2 },
    { id: 'home', label: 'وصل للرئيسية', visitors: 2 },
    { id: 'lecture', label: 'فتح محاضرة', visitors: 1 },
  ],
  top_paths: [{ key: '/', count: 20 }, { key: '/signup', count: 6 }],
  sources: [{ key: 'facebook', count: 7 }, { key: 'direct', count: 5 }],
  devices: [{ key: 'mobile', count: 11 }], languages: [{ key: 'ar', count: 12 }], modes: [{ key: 'dark', count: 9 }],
  daily: [{ day: '2026-12-07', visitors: 4 }, { day: '2026-12-08', visitors: 8 }],
  recent: [{ visitor: 'v-aaaaaaa1', first_at: '2026-12-08T10:00:00+00:00', last_at: '2026-12-08T10:04:00+00:00', events: 5, last_path: '/signup', account: 'منى', phone: '0100' },
           { visitor: 'v-bbbbbbb2', first_at: '2026-12-08T11:00:00+00:00', last_at: '2026-12-08T11:01:00+00:00', events: 1, last_path: '/', account: null, phone: null }],
};

const EMPTY = { days: 14, totals: { visitors: 0, sessions: 0, pageviews: 0, events: 0 },
  funnel: R.funnel.map(f => ({ ...f, visitors: 0 })), top_paths: [], sources: [], devices: [], languages: [], modes: [], daily: [], recent: [] };

async function mount(report: unknown, fail = false) {
  TestBed.configureTestingModule({ providers: [provideRouter([])] });
  const api = TestBed.inject(Api);
  vi.spyOn(api, 'analytics').mockImplementation(async () => { if (fail) throw new Error('x'); return report as any; });
  const f = TestBed.createComponent(AnalyticsPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 20)); f.detectChanges();
  return f.nativeElement as HTMLElement;
}

afterEach(() => vi.restoreAllMocks());

describe('AnalyticsPage', () => {
  it('shows the totals, the funnel per step, the sources and the last visitors', async () => {
    const el = await mount(R);
    expect(el.querySelector('#totals')!.textContent).toContain('12');
    expect(el.querySelector('[data-step="landing"]')!.textContent).toContain('12');
    expect(el.querySelector('[data-step="signed_up"]')!.textContent).toContain('3');
    expect(el.querySelector('#sources')!.textContent).toContain('facebook');
    expect(el.querySelector('#sources')!.textContent).toContain('mobile');
    const rows = el.querySelectorAll('#recent .vrow');
    expect(rows.length).toBe(2);
    expect(rows[0].textContent).toContain('منى');
    expect(rows[1].textContent).toContain('زائر');          // an anonymous visitor is labelled, not blank
  });

  it('asks for the period the admin picked', async () => {
    const el = await mount(R);
    const api = TestBed.inject(Api);
    (el.querySelector('#days-30') as HTMLButtonElement).click();
    await new Promise(r => setTimeout(r, 20));
    expect(api.analytics).toHaveBeenCalledWith(30);
  });

  it('says there is nothing yet instead of drawing fake bars', async () => {
    const el = await mount(EMPTY);
    expect(el.querySelector('#recent')!.textContent).toContain('مفيش زوار');
    expect(el.querySelector('[data-step="landing"]')!.textContent).toContain('0');
  });

  it('shows an error instead of stale numbers when loading fails', async () => {
    const el = await mount(null, true);
    expect(el.querySelector('#err')).not.toBeNull();
    expect(el.querySelector('#totals')).toBeNull();
  });
});
