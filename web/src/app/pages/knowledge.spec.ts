import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { KnowledgeAdminPage } from './knowledge';

const DRAFT = { id: 7, title: 'CDC — About Heart Valve Disease', kind: 'reference', licence: 'public-domain', status: 'draft', chunks: 12, chars: 10303, faculties: ['human-medicine'], language: 'en', url: 'https://www.cdc.gov/x', year: 2026, publisher: 'CDC', authors: 'CDC', attribution: 'CDC — About Heart Valve Disease. Public domain.', reviewed_at: null };
const LIVE = { ...DRAFT, id: 8, title: 'PMC review', licence: 'cc-by-4.0', status: 'published' };

function setup(rows = [DRAFT, LIVE]) {
  const api = TestBed.inject(Api);
  const calls: { m: string; p: string; b?: unknown }[] = [];
  vi.spyOn(api, 'admin').mockImplementation(async (m: string, p: string, b?: unknown) => {
    calls.push({ m, p, b });
    if (m === 'GET' && p === '/knowledge/sources') return { sources: rows, licences: { 'cc-by-4.0': 'CC BY 4.0 (نسب المصنف)', 'public-domain': 'ملكية عامة', owner: 'محتوى مرخّص للمنصة' } } as any;
    if (m === 'POST' && p === '/knowledge/sources') return { id: 9, chunks: 4 } as any;
    if (m === 'POST' && p.endsWith('/publish')) return { id: 7, status: 'published', chunks: 12 } as any;
    if (m === 'GET' && p.startsWith('/knowledge/sources/7')) return { chunks: [{ n: 1, heading: 'About', page: '12', text: 'النص' }] } as any;
    return {} as any;
  });
  const f = TestBed.createComponent(KnowledgeAdminPage);
  f.detectChanges();
  return { f, api, c: f.componentInstance, el: f.nativeElement as HTMLElement, calls };
}

describe('KnowledgeAdminPage', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => vi.restoreAllMocks());

  it('lists the library, offers publish only on an unpublished source, and posts to that source', async () => {
    const { f, c, el, calls } = setup();
    await c.load(); f.detectChanges();
    expect(el.querySelectorAll('[data-src]').length).toBe(2);
    expect(el.querySelector('[data-status="7"]')!.textContent).toContain('مسودة');
    expect(el.querySelector('[data-status="8"]')!.textContent).toContain('منشور');
    expect(el.querySelector('[data-publish="7"]')).not.toBeNull();
    expect(el.querySelector('[data-publish="8"]')).toBeNull();          // already published
    el.querySelector<HTMLButtonElement>('[data-publish="7"]')!.click();
    await new Promise(r => setTimeout(r, 0)); f.detectChanges();
    expect(calls.some(x => x.m === 'POST' && x.p === '/knowledge/sources/7/publish')).toBe(true);
    expect(c.msg()).toContain('اتنشر');
  });

  it('saves a new source as a draft with its licence, credit line and faculties', async () => {
    const { f, c, calls } = setup();
    await c.load();
    c.f.title = 'كتاب تجريبي'; c.f.text = 'ن'.repeat(300); c.f.licence = 'owner';
    c.f.attribution = 'مصدر مرخّص لمحمد'; c.f.faculties = 'human-medicine, nursing'; c.f.url = 'https://example.org/book';
    await c.add(); f.detectChanges();
    const post = calls.find(x => x.m === 'POST' && x.p === '/knowledge/sources')!;
    expect(post.b).toMatchObject({ title: 'كتاب تجريبي', licence: 'owner', attribution: 'مصدر مرخّص لمحمد', faculties: ['human-medicine', 'nursing'] });
    expect(c.msg()).toContain('مسودة');
    expect(c.f.text).toBe('');                                          // the text box clears so the next source starts clean
  });

  it('shows ten sources at a time and moves between pages', async () => {
    const many = Array.from({ length: 23 }, (_, i) => ({ ...DRAFT, id: 100 + i, title: 'source ' + (i + 1) }));
    const { f, c, el } = setup(many);
    await c.load(); f.detectChanges();
    expect(el.querySelectorAll('[data-src]').length).toBe(10);
    expect(el.querySelector('[data-page-info]')!.textContent).toContain('1 / 3');
    el.querySelector<HTMLButtonElement>('[data-page-next]')!.click(); f.detectChanges();
    expect(el.querySelector('[data-page-info]')!.textContent).toContain('2 / 3');
    expect(el.querySelectorAll('[data-src]').length).toBe(10);
    c.nextPage(); f.detectChanges();
    expect(el.querySelectorAll('[data-src]').length).toBe(3);            // the last page holds the remainder
    expect(el.querySelector<HTMLButtonElement>('[data-page-next]')!.disabled).toBe(true);
    c.prevPage(); c.prevPage(); f.detectChanges();
    expect(el.querySelector('[data-page-info]')!.textContent).toContain('1 / 3');
  });

  it('previews the chunks of a source, with its heading and page', async () => {
    const { f, c, el } = setup();
    await c.load();
    await c.preview(DRAFT as any); f.detectChanges();
    const box = el.querySelector('[data-chunks="7"]')!;
    expect(box.textContent).toContain('About');
    expect(box.textContent).toContain('12');
    await c.preview(DRAFT as any); expect(c.open()).toBe(0);             // clicking again closes it
  });
});
