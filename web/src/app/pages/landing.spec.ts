import { ComponentFixture } from '@angular/core/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { LandingPage } from './landing';

function mount(): { el: HTMLElement; f: ComponentFixture<LandingPage> } {
  const f = TestBed.createComponent(LandingPage);
  f.detectChanges();
  return { el: f.nativeElement as HTMLElement, f };
}

describe('LandingPage', () => {
  beforeEach(() => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
  });

  it('a visitor sees what it is, both hero buttons and the trial line, and is not sent to a form', () => {
    const api = TestBed.inject(Api);
    api.me.set(null);
    const nav = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const { el } = mount();
    expect(el.querySelector('#start')?.textContent).toContain('ابدأ');
    expect(el.querySelector('#have')?.textContent).toContain('عندي حساب');
    expect(el.textContent).toContain('٣ أيام مجانًا');
    expect(el.textContent).toContain('شوف إزاي بتشتغل');
    expect(nav).not.toHaveBeenCalled();
  });

  it('a student who is already signed in goes straight to the app', () => {
    const api = TestBed.inject(Api);
    api.me.set({ csrf: 'c', user: { id: 1, name: 'طالب', role: 'student' }, access: { state: 'active' } } as any);
    const nav = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    mount();
    expect(nav).toHaveBeenCalledWith(['/الرئيسية']);
  });

  it('has every section, and shows no screenshot of the product', () => {
    TestBed.inject(Api).me.set(null);
    const { el } = mount();
    expect(el.querySelector('#how')).toBeTruthy();
    expect(el.querySelector('#what')).toBeTruthy();
    expect(el.querySelector('#faq')).toBeTruthy();
    expect(el.querySelectorAll('.step').length).toBe(3);
    expect(el.querySelectorAll('.fcard').length).toBe(6);
    expect(el.querySelector('.band')).toBeTruthy();
    expect(el.querySelector('.cta-card')).toBeTruthy();
    expect(el.querySelector('footer')).toBeTruthy();
    // Nothing on this page is a picture of the app: the hero card is drawn from divs and inline SVG.
    expect(el.querySelectorAll('img').length).toBe(0);
    expect(el.querySelector('.mock')).toBeTruthy();
  });

  it('opens and closes a question for real', () => {
    TestBed.inject(Api).me.set(null);
    const { el, f } = mount();
    const items = el.querySelectorAll('.faq-i');
    const second = items[1] as HTMLElement;
    const btn = second.querySelector('.faq-q') as HTMLButtonElement;
    expect(btn.getAttribute('aria-expanded')).toBe('false');
    btn.click(); f.detectChanges();
    expect(btn.getAttribute('aria-expanded')).toBe('true');
    expect(second.classList.contains('open')).toBe(true);
    // the first one is open by default and closes when another opens
    expect((items[0] as HTMLElement).classList.contains('open')).toBe(false);
    btn.click(); f.detectChanges();
    expect(btn.getAttribute('aria-expanded')).toBe('false');
  });

  it('changes the note when another faculty chip is picked', () => {
    TestBed.inject(Api).me.set(null);
    const { el, f } = mount();
    const before = (el.querySelector('.chip-note') as HTMLElement).textContent;
    const chips = el.querySelectorAll('.chips .chip');
    expect(chips.length).toBeGreaterThan(4);
    (chips[2] as HTMLButtonElement).click(); f.detectChanges();
    const after = (el.querySelector('.chip-note') as HTMLElement).textContent;
    expect(after).not.toBe(before);
    expect(after).toContain('الصيدلة');
  });

  it('opens on the dark mode like the reference, and the header switches it for real', () => {
    localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
    TestBed.inject(Api).me.set(null);
    const { el, f } = mount();
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    const mode = el.querySelector('#land-mode') as HTMLButtonElement;
    expect(mode).toBeTruthy();
    mode.click(); f.detectChanges();
    expect(document.documentElement.getAttribute('data-theme')).toBeNull();
    expect(localStorage.getItem('nb.mode')).toBe('light');
    mode.click(); f.detectChanges();
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
  });

  it('keeps a visitor who already chose a mode, and has a language button next to the mode button', () => {
    localStorage.clear();
    localStorage.setItem('nb.mode', 'light');
    document.documentElement.removeAttribute('data-theme');
    TestBed.inject(Api).me.set(null);
    const { el } = mount();
    expect(document.documentElement.getAttribute('data-theme')).toBeNull();
    expect(el.querySelector('#land-lang')).toBeTruthy();
    localStorage.clear();
  });

  it('the support number comes from the admin setting, so changing it needs no rebuild', async () => {
    const api = TestBed.inject(Api);
    api.me.set(null);
    vi.spyOn(api, 'contact').mockResolvedValue('201509986867');
    const { el, f } = mount();
    await f.whenStable();
    f.detectChanges();
    const links = [...el.querySelectorAll('a')].filter(a => (a.getAttribute('href') ?? '').includes('wa.me')) as HTMLAnchorElement[];
    expect(links.length).toBeGreaterThan(0);
    expect(links.every(a => a.getAttribute('href') === 'https://wa.me/201509986867')).toBe(true);
  });
});
