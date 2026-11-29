import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { SuggestionsPage } from './suggestions';

describe('SuggestionsPage', () => {
  afterEach(() => vi.restoreAllMocks());
  it('shows suggestions and only acts when the admin presses the button', async () => {
    const api = TestBed.inject(Api);
    const calls: [string, string, unknown][] = [];
    vi.spyOn(api, 'admin').mockImplementation(async (m: string, p: string, b?: unknown) => {
      calls.push([m, p, b]);
      return (p === '/suggestions' ? [{ code: 'provider_failing', level: 'warn', text: 'المزود a فشل', action: { type: 'demote_provider', provider_id: 3, label: 'نزّل الأولوية' } }, { code: 'cache_savings', level: 'info', text: 'وفّرنا', action: null }] : {}) as any;
    });
    const f = TestBed.createComponent(SuggestionsPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 20)); f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelectorAll('[data-sg]').length).toBe(2);
    expect(calls.filter(c => c[0] === 'POST').length).toBe(0);                       // nothing changed by itself
    (el.querySelector('.apply') as HTMLButtonElement).click(); await new Promise(r => setTimeout(r, 20));
    expect(calls.find(c => c[0] === 'POST')?.[2]).toEqual({ action: 'demote_provider', provider_id: 3 });
  });
});
