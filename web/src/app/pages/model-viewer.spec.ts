import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { ModelViewer, canvasSize, disposeTree, MIN_CANVAS_EDGE } from './model-viewer';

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
  it('snap after the sheet closed does nothing', async () => {
    const c = mk(); const api = TestBed.inject(Api); const p = vi.spyOn(api, 'addSnapshot');
    (c as any).shot = async () => new Blob(['x'], { type: 'image/png' });
    c.ngOnDestroy();
    await c.snap(); expect(p).not.toHaveBeenCalled();
  });
  it('reset and fit are safe before a model is loaded', () => {
    const c = mk();
    expect(() => { c.resetView(); c.fitView(); }).not.toThrow();
  });
  it('destroying twice does not throw and keeps the viewer dead', async () => {
    const c = mk();
    const stop = vi.fn(); (c as any).stop = stop;
    c.ngOnDestroy(); c.ngOnDestroy();
    expect(stop).toHaveBeenCalledTimes(1);   // released once, not twice
    await c.ngAfterViewInit();               // a late init must not revive it
    expect(c.state()).toBe('loading');
  });
});

describe('disposeTree', () => {
  const fake = () => ({ dispose: vi.fn() });
  it('frees geometry, every texture slot, and the material', () => {
    const map = { ...fake(), isTexture: true }; const normalMap = { ...fake(), isTexture: true };
    const material = { ...fake(), map, normalMap, color: { r: 1 } };
    const mesh = { geometry: fake(), material };
    const root = { traverse: (fn: (o: any) => void) => fn(mesh) };
    disposeTree(root);
    expect(mesh.geometry.dispose).toHaveBeenCalledTimes(1);
    expect(map.dispose).toHaveBeenCalledTimes(1);
    expect(normalMap.dispose).toHaveBeenCalledTimes(1);
    expect(material.dispose).toHaveBeenCalledTimes(1);
  });
  it('disposes a shared material once even when several meshes use it', () => {
    const material = { ...fake() };
    const a = { geometry: fake(), material }; const b = { geometry: fake(), material };
    const root = { traverse: (fn: (o: any) => void) => { fn(a); fn(b); } };
    disposeTree(root);
    expect(material.dispose).toHaveBeenCalledTimes(1);
    expect(a.geometry.dispose).toHaveBeenCalledTimes(1);
    expect(b.geometry.dispose).toHaveBeenCalledTimes(1);
  });
  it('tolerates a model that is not loaded yet', () => {
    expect(() => disposeTree(null)).not.toThrow();
    expect(() => disposeTree({})).not.toThrow();
  });
});

describe('canvasSize', () => {
  it('never returns a zero box, so the camera aspect cannot divide by zero', () => {
    expect(canvasSize(0, 0)).toEqual({ w: MIN_CANVAS_EDGE, h: MIN_CANVAS_EDGE });
    expect(canvasSize(undefined, undefined)).toEqual({ w: MIN_CANVAS_EDGE, h: MIN_CANVAS_EDGE });
  });
  it('follows the real box when the sheet has one', () => {
    expect(canvasSize(390, 390)).toEqual({ w: 390, h: 390 });
    expect(canvasSize(360.4, 240.6)).toEqual({ w: 360, h: 241 });
  });
});
