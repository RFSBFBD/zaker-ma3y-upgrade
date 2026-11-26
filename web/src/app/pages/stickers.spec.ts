import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { Stickers } from './stickers';

describe('Stickers', () => {
  const mk = (imgs: any[] = []) => {
    const api = TestBed.inject(Api);
    const c = TestBed.runInInjectionContext(() => new Stickers());
    (c as any).noteId = () => 7; (c as any).images = () => imgs;
    return { api, c };
  };
  it('adding a library item posts it to the note and selects the new sticker', async () => {
    const { api, c } = mk();
    const card = { id: 7, title: '', body: '', lecture_id: null, updated_at: '', images: [{ id: 3, kind: 'sticker', bytes: 1, url: 'u', layout: { x: .5, y: .5, scale: 1, rot: 0 } }] } as any;
    const post = vi.spyOn(api, 'addSticker').mockResolvedValue(card);
    const out: any[] = []; c.card.subscribe(v => out.push(v));
    await c.add({ id: 9 } as any);
    expect(post).toHaveBeenCalledWith(7, 9); expect(out[0]).toBe(card); expect(c.sel()).toBe(3);
  });
  it('shows one credit line per distinct source and only stickers', () => {
    const { c } = mk([{ id: 1, kind: 'sticker', attribution: 'A' }, { id: 2, kind: 'sticker', attribution: 'A' }, { id: 3, kind: 'image' }, { id: 4, kind: 'sticker', attribution: 'B' }]);
    expect(c.credits()).toEqual(['A', 'B']); expect(c.stickers().length).toBe(3);
  });
  it('a refused add shows the server message', async () => {
    const { api, c } = mk(); const { ApiError } = await import('../api');
    vi.spyOn(api, 'addSticker').mockRejectedValue(new ApiError(409, 'quota_exceeded', 'مساحتك مش مكفية'));
    await c.add({ id: 9 } as any); expect(c.err()).toContain('مش مكفية');
  });
});

describe('Stickers and my subjects', () => {
  it('opens on the followed subjects and the All chip shows everything', async () => {
    const api = TestBed.inject(Api);
    vi.spyOn(api, 'mySubjects').mockResolvedValue({ chosen: ['anatomy'], available: ['anatomy', 'histology'] });
    const lib = vi.spyOn(api, 'library').mockResolvedValue([]);
    const c = TestBed.runInInjectionContext(() => new Stickers());
    await c.ngOnInit();
    expect(lib).toHaveBeenLastCalledWith('', true); expect(c.showMine()).toBe(true); expect(c.subjects()).toEqual(['anatomy', 'histology']);
    await c.filter(''); expect(lib).toHaveBeenLastCalledWith('', false); expect(c.showMine()).toBe(false);
  });
  it('nothing followed: plain library as before', async () => {
    const api = TestBed.inject(Api);
    vi.spyOn(api, 'mySubjects').mockResolvedValue({ chosen: [], available: ['x1'] });
    const lib = vi.spyOn(api, 'library').mockResolvedValue([]);
    const c = TestBed.runInInjectionContext(() => new Stickers());
    await c.ngOnInit(); expect(lib).toHaveBeenLastCalledWith('', false);
  });
});
