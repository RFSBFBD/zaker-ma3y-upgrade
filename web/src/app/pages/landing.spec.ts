import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { LandingPage } from './landing';

describe('LandingPage', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));

  it('a visitor sees what it is and both buttons, and is not sent to a form', () => {
    const api = TestBed.inject(Api);
    api.me.set(null);
    const router = TestBed.inject(Router);
    const nav = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    const f = TestBed.createComponent(LandingPage);
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('#start')?.textContent).toContain('ابدأ');
    expect(el.querySelector('#have')?.textContent).toContain('عندي حساب');
    expect(nav).not.toHaveBeenCalled();
  });

  it('a student who is already signed in goes straight to the app', () => {
    const api = TestBed.inject(Api);
    api.me.set({ csrf: 'c', user: { id: 1, name: 'طالب', role: 'student' }, access: { state: 'active' } } as any);
    const router = TestBed.inject(Router);
    const nav = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    const f = TestBed.createComponent(LandingPage);
    f.detectChanges();
    expect(nav).toHaveBeenCalledWith(['/الرئيسية']);
  });
});
