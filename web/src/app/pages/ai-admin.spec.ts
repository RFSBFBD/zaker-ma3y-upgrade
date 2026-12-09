import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { AiAdminPage } from './ai-admin';

const USAGE = { alerts: [{ code: 'rotate_key', provider: 'gem', age_days: 95 }], latency: [{ provider: 'gemini', calls: 3, avg_ms: 120, ok: 2 }], errors: [], recent_errors: [{ task: 'qa', provider: 'gemini', error: 'TransientProviderError', ms: 300, at: '' }],
  today: { requests: 2, tokens_in: 10, tokens_out: 5, cost_usd: 0.01, released_or_failed: 0 }, month: { requests: 4, tokens_in: 20, tokens_out: 5, cost_usd: 0.02, released_or_failed: 1 }, by_service: [{ key: 'question', requests: 2, tokens: 15, cost_usd: 0.01 }], by_model: [], by_student: [] };
const PROV = { providers: [{ id: 1, name: 'gem', kind: 'gemini', base_url: '', model: 'm1', account_id: '', enabled: true, role: 'primary', key: '••••9999' }], routes: { summary: { provider_id: null, model: '' } }, can_store_keys: true };
const OV = { settings: {}, setting_defaults: { ai_daily_requests_per_student: '0', ai_daily_tokens_per_student: '0', ai_off_qa: '1' } };
const ROUTER = { settings: { enabled: true, race_ms: 4000, retry_transient: 1, max_parallel: 4, light_chars: 2500, heavy_chars: 12000 }, lanes: [], recent: [],
  keys: [{ id: 1, name: 'gem', tier: 2, requests_today: 7, tokens_today: 900, cost_today_usd: 0.012, error_rate: 0, avg_ms: 800, status: 'ok' }],
  accounts: [{ user_id: 5, name: 'سارة', requests_today: 3, tokens_today: 400, cost_today_usd: 0.004, limit_requests: 100, blocked: false }],
  races: { started: 2, first_won: 1, second_won: 1 } };

async function mount(canStore = true) {
  const api = TestBed.inject(Api);
  const calls: [string, string, unknown][] = [];
  vi.spyOn(api, 'admin').mockImplementation(async (m: string, p: string, b?: unknown) => {
    calls.push([m, p, b]);
    if (p === '/ai/providers' && m === 'GET') return { ...PROV, can_store_keys: canStore } as any;
    if (p === '/ai/usage') return USAGE as any;
    if (p === '/overview') return OV as any;
    if (p === '/ai/router' && m === 'GET') return ROUTER as any;
    if (p === '/ai/router/settings') return { ...ROUTER.settings, ...(b as object) } as any;
    return {} as any;
  });
  const f = TestBed.createComponent(AiAdminPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 30)); f.detectChanges();
  return { f, c: f.componentInstance, el: f.nativeElement as HTMLElement, calls };
}

describe('AiAdminPage preset', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => vi.restoreAllMocks());

  it('previews the recommended split and writes it only on the second press', async () => {
    const view = { auto: true, providers: 2,
      recommended: { summary: { provider_id: 1, name: 'cf-free', tier: 1 }, qa: { provider_id: 2, name: 'gem-paid', tier: 2 } },
      current: { summary: { provider_id: 2, name: 'gem-paid', tier: 2 }, qa: { provider_id: 2, name: 'gem-paid', tier: 2 } } };
    const api = TestBed.inject(Api);
    const admin = vi.spyOn(api, 'admin').mockImplementation(async (m: string, p: string) => {
      if (p === '/ai/preset') return view as any;
      if (p === '/ai/providers' && m === 'GET') return PROV as any;
      if (p === '/ai/usage') return USAGE as any;
      if (p === '/overview') return OV as any;
      return {} as any;
    });
    const f = TestBed.createComponent(AiAdminPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 30)); f.detectChanges();
    const c = f.componentInstance;
    await c.previewPreset(); f.detectChanges();
    expect(admin).toHaveBeenCalledWith('GET', '/ai/preset');
    expect(c.preset()?.recommended['summary'].tier).toBe(1);
    expect(admin.mock.calls.some(x => x[0] === 'POST')).toBe(false);
    admin.mockImplementation(async (m: string, p: string) => {
      if (p === '/ai/preset') return view as any;
      if (p === '/ai/usage') return USAGE as any;
      if (p === '/overview') return OV as any;
      return PROV as any;
    });
    await c.applyPreset(); f.detectChanges();
    expect(admin).toHaveBeenCalledWith('POST', '/ai/preset');
    expect(c.presetMsg()).toContain('اتطبّق');
  });
});

describe('AiAdminPage', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => vi.restoreAllMocks());

  it('lists providers with the key masked, shows alerts, usage, latency and errors', async () => {
    const { el } = await mount();
    expect(el.textContent).toContain('••••9999'); expect(el.textContent).toContain('95'); expect(el.textContent).toContain('TransientProviderError'); expect(el.textContent).toContain('120');
    expect(el.querySelector('#nokey')).toBeNull();
  });
  it('shows requests that were refused or failed after the model call, today and this month, as not counted', async () => {
    const { el } = await mount();
    const t = el.querySelector('#released-line')?.textContent || '';
    expect(t).toContain('0');
    expect(t).toContain('1');
    expect(t).toMatch(/NOT counted|مش محسوبة/);
  });

  it('warns when the server master secret is missing', async () => {
    const { el } = await mount(false);
    expect(el.querySelector('#nokey')).not.toBeNull();
  });
  it('saving a new provider posts the typed key once and clears it from the form', async () => {
    const { c, calls } = await mount();
    c.form = { ...c.form, name: 'cf', kind: 'cloudflare', account_id: 'a1', model: 'x', api_key: 'tok-SECRET-1' };
    await c.save();
    const post = calls.find(x => x[0] === 'POST' && x[1] === '/ai/providers'); expect(post).toBeTruthy(); expect((post![2] as any).api_key).toBe('tok-SECRET-1');
    expect(c.form.api_key).toBe('');
  });
  it('editing never pre-fills the key; routes and service switch call the right endpoints', async () => {
    const { c, calls } = await mount();
    c.edit(c.provs()[0]); expect(c.form.api_key).toBe('');
    await c.setRoute('summary', '1', 'mm'); expect(calls.some(x => x[0] === 'PUT' && x[1] === '/ai/routes/summary' && (x[2] as any).provider_id === 1 && (x[2] as any).model === 'mm')).toBe(true);
    await c.setRoute('qa', '', ''); expect(calls.some(x => x[1] === '/ai/routes/qa' && (x[2] as any).provider_id === null)).toBe(true);
    await c.switchOff('quiz', true); expect(calls.some(x => x[1] === '/settings' && (x[2] as any).values.ai_off_quiz === '1')).toBe(true);
    expect(c.off('qa')).toBe(true); expect(c.off('quiz')).toBe(false);
  });
  it('limits are saved as non-negative numbers', async () => {
    const { c, calls } = await mount();
    c.limReq = 5; c.limTok = -3; await c.saveLimits();
    expect(calls.find(x => x[1] === '/settings' && (x[2] as any).values.ai_daily_requests_per_student === '5' && (x[2] as any).values.ai_daily_tokens_per_student === '0')).toBeTruthy();
  });
  it('shows per-provider usage and an early warning before a provider runs out', async () => {
    const api = TestBed.inject(Api);
    const U = { ...USAGE, alerts: [{ code: 'provider_warning', provider: 'gem', percent_used: 85 }, { code: 'no_backup_provider', provider: 'gem' }],
      providers: [{ id: 1, name: 'gem', role: 'primary', enabled: true, requests_today: 85, tokens_today: 900, daily_requests: 100, daily_tokens: 0, percent_used: 85, remaining_requests: 15, cooldown_until: null, status: 'warning' }] };
    vi.spyOn(api, 'admin').mockImplementation(async (m: string, p: string) => (p === '/ai/providers' && m === 'GET' ? { ...PROV, can_store_keys: true } : p === '/ai/usage' ? U : OV) as any);
    const f = TestBed.createComponent(AiAdminPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 30)); f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('[data-pu="gem"]')?.textContent).toContain('85');
    expect(el.querySelector('[data-pu="gem"]')?.textContent).toContain('85%');
    expect(el.querySelector('[data-alert="provider_warning"]')?.textContent).toContain('85%');
    expect(el.querySelector('[data-alert="no_backup_provider"]')).not.toBeNull();
  });
});

describe('AiAdminPage router panel', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => vi.restoreAllMocks());

  it('shows what each key and each account spent today, with the race counters', async () => {
    const { el } = await mount();
    const key = el.querySelector('[data-rkey="gem"]');
    expect(key?.textContent).toContain('900');            // tokens
    expect(key?.textContent).toContain('0.012');          // cost
    expect(el.querySelector('[data-racc="5"]')?.textContent).toContain('400');
    expect(el.querySelector('#rtraces')?.textContent).toContain('2');
  });

  it('saves a router knob through the settings endpoint', async () => {
    const { el, calls } = await mount();
    const box = el.querySelector('#rtrace') as HTMLInputElement;
    box.value = '1500';
    box.dispatchEvent(new Event('change'));
    await new Promise(r => setTimeout(r, 30));
    expect(calls.some(c => c[0] === 'PUT' && c[1] === '/ai/router/settings' && (c[2] as any).race_ms === 1500)).toBe(true);
  });
});
