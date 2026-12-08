import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api, ApiError } from '../api';
import { AccountPage } from './account';

const ME: any = { csrf: 'c', user: { id: 1, name: 'ا', role: 'student', faculty_id: 'pharmacy', faculty: 'صيدلة', level: 2, stage: 'basic' }, access: { state: 'trial', days_left: 2, reason: null }, storage: {}, whatsapp_number: '' };

describe('AccountPage', () => {
  let c: AccountPage; let api: Api;
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    api = TestBed.inject(Api); api.me.set(ME);
    vi.spyOn(api, 'meta').mockResolvedValue({ faculties: [{ id: 'pharmacy', name: 'صيدلة', free_text: false }], stages: [{ id: 'basic', name: 'أساسية' }], levels: [1, 2] });
    c = TestBed.runInInjectionContext(() => new AccountPage());
  });
  afterEach(() => vi.restoreAllMocks());

  it('shows the server error when the current password is wrong and keeps the fields', async () => {
    vi.spyOn(api, 'changePassword').mockRejectedValue(new ApiError(403, 'current_password_wrong', 'كلمة السر الحالية غلط.'));
    c.cur = 'x'; c.nw = 'y';
    await c.changePw();
    expect(c.wErr()).toContain('غلط'); expect(c.wOk()).toBe('');
  });
  it('clears both password fields after a successful change', async () => {
    vi.spyOn(api, 'changePassword').mockResolvedValue(undefined as any);
    c.cur = 'a'; c.nw = 'b'; await c.changePw();
    expect(c.cur + c.nw).toBe(''); expect(c.wOk()).not.toBe('');
  });
  it('deleting sends password and phrase, then leaves the app', async () => {
    const del = vi.spyOn(api, 'deleteAccount').mockResolvedValue(undefined);
    const nav = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    c.delPw = 'pw'; c.delConfirm = 'احذف حسابي'; await c.del();
    expect(del).toHaveBeenCalledWith('pw', 'احذف حسابي'); expect(nav).toHaveBeenCalledWith(['/login']);
  });
  it('a refused deletion stays on the page with the error', async () => {
    vi.spyOn(api, 'deleteAccount').mockRejectedValue(new ApiError(422, 'confirm_phrase', 'اكتب «احذف حسابي» بالظبط للتأكيد.'));
    const nav = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    await c.del();
    expect(c.dErr()).toContain('احذف حسابي'); expect(nav).not.toHaveBeenCalled(); expect(c.busy()).toBe(false);
  });
  it('profile save for a non-free-text faculty sends faculty_other null', async () => {
    const up = vi.spyOn(api, 'updateProfile').mockResolvedValue(undefined);
    await c.ngOnInit(); await c.saveProfile();
    expect((up.mock.calls[0][0] as any).faculty_other).toBeNull(); expect(c.pOk()).not.toBe('');
  });
  it('push: unsupported browsers get an honest message; enabling subscribes and sends the subscription to the server', async () => {
    await c.pushInit();
    if (!('serviceWorker' in navigator)) expect(c.push()).toBe('unsupported');
    const sub = { endpoint: 'https://fcm.googleapis.com/x', keys: { p256dh: 'B'.repeat(20), auth: 'a'.repeat(8) } };
    vi.stubGlobal('Notification', { permission: 'default', requestPermission: async () => 'granted' });
    const reg = { pushManager: { subscribe: vi.fn().mockResolvedValue({ toJSON: () => sub }) } };
    Object.defineProperty(navigator, 'serviceWorker', { configurable: true, value: { register: async () => reg, ready: Promise.resolve(reg), getRegistration: async () => undefined } });
    vi.spyOn(api, 'pushKey').mockResolvedValue({ public_key: 'BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U' });
    const send = vi.spyOn(api, 'pushSubscribe').mockResolvedValue({} as any);
    await c.pushOn();
    expect(reg.pushManager.subscribe).toHaveBeenCalled(); expect(send).toHaveBeenCalledWith(sub); expect(c.push()).toBe('on');
    vi.unstubAllGlobals();
  });
});
