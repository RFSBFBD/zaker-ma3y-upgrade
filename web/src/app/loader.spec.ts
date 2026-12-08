import { TestBed } from '@angular/core/testing';
import { NavigationCancel, NavigationEnd, NavigationStart, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Loader } from './loader';

const events = new Subject<unknown>();

function mount() {
  TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events } }] });
  const f = TestBed.createComponent(Loader);
  f.detectChanges();
  return f;
}

describe('Loader', () => {
  beforeEach(() => { vi.useFakeTimers(); TestBed.resetTestingModule(); });
  afterEach(() => { vi.useRealTimers(); });

  it('stays out of the way when the page arrives quickly', () => {
    const f = mount();
    events.next(new NavigationStart(1, '/الرئيسية'));
    vi.advanceTimersByTime(100);
    events.next(new NavigationEnd(1, '/الرئيسية', '/الرئيسية'));
    vi.advanceTimersByTime(600);
    expect(f.componentInstance.on()).toBe(false);
  });

  it('shows after 150ms, and stays up for at least 240ms after it appears', () => {
    const f = mount();
    events.next(new NavigationStart(1, '/محاضرة/15'));
    vi.advanceTimersByTime(149);
    expect(f.componentInstance.on()).toBe(false);
    vi.advanceTimersByTime(2);
    expect(f.componentInstance.on()).toBe(true);
    events.next(new NavigationEnd(1, '/محاضرة/15', '/محاضرة/15'));
    vi.advanceTimersByTime(200);
    expect(f.componentInstance.on()).toBe(true);
    vi.advanceTimersByTime(60);
    expect(f.componentInstance.on()).toBe(false);
  });

  it('also closes when a navigation is cancelled or fails', () => {
    const f = mount();
    events.next(new NavigationStart(1, '/الخطة'));
    vi.advanceTimersByTime(200);
    expect(f.componentInstance.on()).toBe(true);
    events.next(new NavigationCancel(1, '/الخطة', 'guard'));
    vi.advanceTimersByTime(300);
    expect(f.componentInstance.on()).toBe(false);
  });

  it('marks itself hidden for screen readers while it is down', () => {
    const f = mount();
    const veil = (f.nativeElement as HTMLElement).querySelector('.veil')!;
    expect(veil.getAttribute('aria-hidden')).toBe('true');
    events.next(new NavigationStart(1, '/الخطة'));
    vi.advanceTimersByTime(200);
    f.detectChanges();
    expect(veil.getAttribute('aria-hidden')).toBe('false');
  });
});
