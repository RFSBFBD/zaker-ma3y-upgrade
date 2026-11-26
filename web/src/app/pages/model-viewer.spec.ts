import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { ModelViewer } from './model-viewer';

describe('ModelViewer', () => {
  const mk = () => {
    const c = TestBed.runInInjectionContext(() => new ModelViewer());
    (c as any).item = () => ({ id: 9, model_url: '/m' }); (c as any).noteId = () => 7;
    return c;
  };
  it('without a canvas it stays loading and does nothing', async () => {
    const c = mk(); await c.ngAfterViewInit(); expect(c.state()).toBe('loading');
  });
  it('snap does nothing before a model is ready', async () => {
    const c = mk(); const api = TestBed.inject(Api); const p = vi.spyOn(api, 'addSnapshot');
    await c.snap(); expect(p).not.toHaveBeenCalled();
  });
  it('snap posts the picture, emits the card and closes', async () => {
    const c = mk(); const api = TestBed.inject(Api); const card = { id: 7 } as any;
    vi.spyOn(api, 'addSnapshot').mockResolvedValue(card);
    (c as any).shot = async () => new Blob(['x'], { type: 'image/png' });
    const out: any[] = []; let closed = 0; c.card.subscribe(v => out.push(v)); c.close.subscribe(() => closed++);
    await c.snap(); expect(out[0]).toBe(card); expect(closed).toBe(1);
  });
});
