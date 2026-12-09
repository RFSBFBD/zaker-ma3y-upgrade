import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { HomePage } from './home';

const ME = (state: string, wa: string, reason: string | null = null) => ({
  csrf: 'c', user: { id: 1, name: 'طالب', role: 'student', faculty_id: 'x', faculty: 'صيدلة', level: 1, stage: 'basic' },
  access: { state, days_left: state === 'trial' ? 2 : null, reason }, storage: { derived_bytes: 0, temp_bytes: 0, quota_bytes: 50 * 1048576 }, whatsapp_number: wa,
}) as any;
const card = (o: object) => ({ id: 1, title: 'محاضرة', status: 'ready', error: null, error_ar: null, bytes: 0, duration_min: 0, created_at: '', ...o });

async function mount(me: any, lectures: any[], subjects = [{ id: 1, name: 'مادة' }]) {
  const api = TestBed.inject(Api);
  api.me.set(me);
  vi.spyOn(api, 'lectures').mockResolvedValue(lectures as any);
  vi.spyOn(api, 'subjects').mockResolvedValue(subjects);
  const f = TestBed.createComponent(HomePage);
  f.detectChanges();
  await f.componentInstance.load();
  f.detectChanges();
  return { f, api, el: f.nativeElement as HTMLElement };
}

describe('HomePage', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => vi.restoreAllMocks());

  it('several photos go up together as ONE request; other files keep the single path; more than 10 is refused', async () => {
    const { f, api } = await mount(ME('active', ''), []);
    const imgs = vi.spyOn(api, 'uploadImages').mockResolvedValue(card({}) as any);
    const one = vi.spyOn(api, 'upload').mockResolvedValue(card({}) as any);
    const img = (n: string) => new File([new Uint8Array([1, 2])], n, { type: 'image/jpeg' });
    f.componentInstance.route([img('a.jpg'), img('b.jpg'), img('c.jpg')]);
    await new Promise(r => setTimeout(r, 10));
    expect(imgs).toHaveBeenCalledTimes(1);
    expect((imgs.mock.calls[0][0] as FormData).getAll('files').length).toBe(3);
    f.componentInstance.route([new File(['x'], 'n.txt', { type: 'text/plain' })]);
    await new Promise(r => setTimeout(r, 10));
    expect(one).toHaveBeenCalledTimes(1);
    f.componentInstance.route(Array.from({ length: 11 }, (_, i) => img(`${i}.jpg`)));
    expect(imgs).toHaveBeenCalledTimes(1);
    expect(f.componentInstance.err()).toContain('10');
  });

  it('camera denied shows the clear message and no camera panel', async () => {
    const { f } = await mount(ME('active', ''), []);
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn().mockRejectedValue(Object.assign(new Error('x'), { name: 'NotAllowedError' })) } });
    await f.componentInstance.startCam();
    expect(f.componentInstance.cam()).toBe(false);
    expect(f.componentInstance.err()).toContain('للكاميرا');
    vi.unstubAllGlobals();
  });

  it('locked account: banner, no upload box, old lectures still listed', async () => {
    const { el } = await mount(ME('locked', '201234567890', 'trial_ended'), [card({})]);
    expect(el.querySelector('.locked')?.textContent).toContain('التجربة خلصت');
    expect(el.querySelector('.drop')).toBeNull();
    expect(el.textContent).toContain('محاضرة');
  });

  it('locked account with a configured number links to wa.me with digits only', async () => {
    const { el } = await mount(ME('locked', '+20 123 456 7890'), []);
    const a = el.querySelector('.locked a.btn') as HTMLAnchorElement;
    expect(a.href.startsWith('https://wa.me/201234567890?text=')).toBe(true);
  });

  it('an automatic lock says why it happened, and does not blame the admin', async () => {
    const { el } = await mount(ME('locked', '201509986867', 'abuse'), []);
    const box = el.querySelector('.locked')?.textContent ?? '';
    expect(box).toContain('محاولات متكررة');
    expect(box).not.toContain('من الإدارة');
  });

  it('an admin lock still reads as the admin’s decision', async () => {
    const { el } = await mount(ME('locked', '201509986867', 'admin'), []);
    expect(el.querySelector('.locked')?.textContent).toContain('من الإدارة');
  });

  it('an admin account is not labelled "locked" in the account card', async () => {
    const { el } = await mount(ME('admin', ''), []);
    const pill = el.querySelector('aside section.card p .pill') as HTMLElement;
    expect(pill.textContent?.trim()).toBe('إدارة');
    expect(pill.className).toContain('ok');
  });

  it('locked account without a configured number shows no misleading link', async () => {
    const { el } = await mount(ME('locked', ''), []);
    expect(el.querySelector('.locked a.btn')).toBeNull();
    expect(el.querySelector('.locked')?.textContent).toContain('لسه متظبطش');
  });

  it('trial account sees the upload box', async () => {
    const { el } = await mount(ME('trial', ''), []);
    expect(el.querySelector('.drop')).not.toBeNull();
    expect(el.querySelector('.locked')).toBeNull();
  });

  it('image-only conversion failure offers the explicit accept-loss action, others offer plain retry', async () => {
    const { el } = await mount(ME('trial', ''), [
      card({ id: 1, title: 'أ', status: 'failed', error: 'image_content_not_converted', error_ar: 'فيه صور' }),
      card({ id: 2, title: 'ب', status: 'needs_ai', error: 'ai_not_connected', error_ar: 'مش متوصلة' }),
    ]);
    const rows = [...el.querySelectorAll('.lec')].map(r => r.textContent ?? '');
    expect(rows[0]).toContain('كمّل من غير الصور');
    expect(rows[0]).not.toContain('أعد المحاولة');
    expect(rows[1]).toContain('أعد المحاولة');
  });

  it('accept-loss click calls retry with accept_loss', async () => {
    const { el, api } = await mount(ME('trial', ''), [card({ status: 'failed', error: 'image_content_not_converted', error_ar: 'x' })]);
    const spy = vi.spyOn(api, 'retry').mockResolvedValue({} as any);
    const b = [...el.querySelectorAll('button')].find(x => x.textContent?.includes('من غير الصور')) as HTMLButtonElement;
    b.click();
    expect(spy).toHaveBeenCalledWith(1, true);
  });
});

describe('HomePage storage warning', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => vi.restoreAllMocks());
  const at = (used: number) => { const m = ME('trial', ''); m.storage.derived_bytes = used * 1048576; return m; };
  it('no warning under 80 percent', async () => {
    const { el } = await mount(at(39), []);
    expect(el.querySelector('#quota-warn')).toBeNull();
  });
  it('warning and request button at 80 percent; asking calls the API once and shows pending', async () => {
    const { el, api, f } = await mount(at(40), []);
    expect(el.querySelector('#quota-warn')).not.toBeNull();
    const spy = vi.spyOn(api, 'askQuota').mockResolvedValue({ status: 'pending' });
    (el.querySelector('#quota-ask') as HTMLButtonElement).click();
    await f.whenStable(); f.detectChanges();
    expect(spy).toHaveBeenCalledTimes(1);
    expect(el.querySelector('#quota-ask')).toBeNull(); expect(el.querySelector('#quota-pending')).not.toBeNull();
  });
  it('a repeat upload shows the "already uploaded" note; a near-duplicate failure offers Delete but no Retry', async () => {
    const card = { id: 5, title: 'نسخة', subject_id: 1, source: 'audio', status: 'failed', duration_min: 3, error: 'duplicate_content', error_ar: 'موجود قبل كده', bytes: 0, created_at: '2026-11-28T10:00:00Z' };
    const { f, api, el } = await mount(ME('active', ''), [card as any]) as any;
    expect(el.textContent).toContain('موجود قبل كده'); expect(el.textContent).not.toContain('أعد المحاولة'); expect(el.textContent).toContain('مسح');
    const c = f.componentInstance;
    vi.spyOn(api, 'upload').mockResolvedValue({ ...card, new: false, duplicate: true, duplicate_ar: 'اترفع قبل كده' } as any);
    await c.send(new Blob(['x']), 'a.txt'); f.detectChanges();
    expect(el.querySelector('#dup-note')?.textContent).toContain('اترفع قبل كده');
  });
  it('«حدّث الحالة» always answers: still waiting, account open, or no connection', async () => {
    const { f, api } = await mount(ME('locked', '', 'phone_unverified'), []);
    vi.spyOn(api, 'refresh').mockResolvedValue(undefined as any);
    await f.componentInstance.recheck();
    expect(f.componentInstance.vMsg()).toContain('لسه مستني');
    api.me.set(ME('trial', ''));
    await f.componentInstance.recheck();
    expect(f.componentInstance.vMsg()).toContain('الحساب مفتوح');
    vi.spyOn(api, 'refresh').mockRejectedValue(new Error('offline'));
    await f.componentInstance.recheck();
    expect(f.componentInstance.vMsg()).toContain('مفيش اتصال');
  });
});
