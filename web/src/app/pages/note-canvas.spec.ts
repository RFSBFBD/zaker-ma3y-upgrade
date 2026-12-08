import { TestBed } from '@angular/core/testing';
import { ComponentRef } from '@angular/core';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api, ApiError, LibItem, NoteCard } from '../api';
import { NoteCanvas } from './note-canvas';
import { MARKERS, MARKER_WIDTHS, PAPER, PENS } from '../ds-tokens';

const NOTE: NoteCard = { id: 5, title: 't', body: 'b', lecture_id: null, updated_at: '', images: [], scene: [] };
const M = (id: number): LibItem => ({ id, title: 'm' + id, title_en: '', kind: 'model3d', subjects: [], topic: '', preview_url: '/p', model_url: '/m', model_bytes: 1, attribution: 'cr' + id, license_name: 'CC0' });
const STK: LibItem = { ...M(99), kind: 'image', model_url: null };

describe('NoteCanvas', () => {
  let c: NoteCanvas; let api: Api;
  beforeEach(() => {
    TestBed.configureTestingModule({}); api = TestBed.inject(Api);
    vi.spyOn(api, 'library').mockResolvedValue([M(1), M(2), M(3), M(4), M(5), M(6), M(7), STK]);
    const f = TestBed.createComponent(NoteCanvas); (f.componentRef as ComponentRef<NoteCanvas>).setInput('card', { ...NOTE });
    c = f.componentInstance;
  });
  afterEach(() => vi.restoreAllMocks());

  it('a dock model becomes an above-layer 3D object inside the board and is saved', async () => {
    const s = vi.spyOn(api, 'saveScene').mockResolvedValue({ id: 5, scene: [] }); await c.ngOnInit();
    await c.drop(M(1), .5, .5);
    const o = c.objs()[0]; expect(o).toMatchObject({ type: 'model3d', item_id: 1, z: 'above' }); expect(o.x + o.w).toBeLessThanOrEqual(1); expect(o.y + o.h).toBeLessThanOrEqual(1);
    await c.save(); expect(s).toHaveBeenCalledWith(5, c.objs()); expect(c.credits()).toEqual(['cr1']);
  });
  it('at most 6 models per note and at most 3 live WebGL views', async () => {
    await c.ngOnInit(); for (let i = 1; i <= 7; i++) await c.drop(M(i), .5, .5);
    expect(c.objs().length).toBe(6); expect(c.err()).toContain('٦'); expect(c.liveIds().length).toBe(3);
  });
  it('a sticker is added to the note (counts toward quota) then placed on the canvas; a quota error is shown', async () => {
    await c.ngOnInit();
    vi.spyOn(api, 'addSticker').mockResolvedValue({ ...NOTE, images: [{ id: 77, kind: 'sticker', bytes: 1, url: '/u' }] });
    await c.drop(STK, .3, .3); expect(c.objs()[0]).toMatchObject({ type: 'image', image_id: 77 });
    vi.spyOn(api, 'addSticker').mockRejectedValue(new ApiError(413, 'quota_exceeded', 'المساحة خلصت')); await c.drop(STK, .3, .3);
    expect(c.objs().length).toBe(1); expect(c.err()).not.toBe('');
  });
  it('a 3D model can be put below or above the drawing and the choice is kept', async () => {
    await c.ngOnInit(); await c.drop(M(1), .5, .5); const id = c.objs()[0].id; c.sel.set(id);
    c.toggleZ(); expect(c.objs()[0].z).toBe('below'); c.toggleZ(); expect(c.objs()[0].z).toBe('above');
  });
  it('subject chips filter the dock by kind and subject', async () => {
    vi.spyOn(api, 'library').mockResolvedValue([{ ...M(1), subjects: ['anatomy'] }, { ...M(2), subjects: ['histology', 'anatomy'] }, { ...STK, subjects: ['histology'] }]);
    await c.ngOnInit(); expect(c.subjects()).toEqual(['anatomy', 'histology']); c.subject.set('histology');
    expect(c.dockItems().map(i => i.id)).toEqual([2]); c.dockKind.set('image'); c.subject.set(''); expect(c.dockItems().map(i => i.id)).toEqual([99]);
  });
  it('undo restores and delete removes the selected object', async () => {
    await c.ngOnInit(); await c.drop(M(1), .5, .5); const id = c.objs()[0].id; c.sel.set(id); c.del(); expect(c.objs().length).toBe(0); c.undo(); expect(c.objs().length).toBe(1);
  });
  it('objects whose sticker image was deleted are dropped on load', async () => {
    const f = TestBed.createComponent(NoteCanvas); (f.componentRef as ComponentRef<NoteCanvas>).setInput('card', { ...NOTE, scene: [{ id: 'a', type: 'image', image_id: 1, x: 0, y: 0, w: .2, h: .2, color: '#000000' }, { id: 'b', type: 'rect', x: 0, y: 0, w: .2, h: .2, color: '#000000' }] });
    await f.componentInstance.ngOnInit(); expect(f.componentInstance.objs().map(o => o.id)).toEqual(['b']);
  });

  // ---- marker / highlighter / eraser / student stickers (colours and sizes come from the design tokens)
  function board() {
    const f = TestBed.createComponent(NoteCanvas); (f.componentRef as ComponentRef<NoteCanvas>).setInput('card', { ...NOTE });
    const c = f.componentInstance;
    (c as any).board = { nativeElement: { getBoundingClientRect: () => ({ left: 0, top: 0, width: 400, height: 300 }), addEventListener() { /* noop */ }, removeEventListener() { /* noop */ } } };
    return c;
  }
  const ev = (x: number, y: number) => ({ clientX: x, clientY: y, target: { tagName: 'svg' }, currentTarget: { setPointerCapture() { /* noop */ } } }) as any;
  function stroke(c: NoteCanvas, tool: any) {
    c.setTool(tool); c.boardDown(ev(20, 20)); c.boardMove(ev(120, 120)); c.boardUp(ev(120, 120));
    return c.objs()[0];
  }

  it('the marker draws a wide stroke with the picked marker colour and thickness from the token scale', () => {
    const c = board();
    c.pickColor('red'); c.pickWidth(2);           // MARKER_WIDTHS[2] = 8
    const o = stroke(c, 'marker');
    expect(o).toMatchObject({ type: 'marker', color: MARKERS.find(m => m.id === 'red')!.hex, width: MARKER_WIDTHS[2], alpha: 1 });
  });
  it('the pen uses the pen palette and the pen widths, not the marker ones', () => {
    const c = board();
    c.setTool('pen'); c.pickColor('violet'); c.pickWidth(3);
    const o = stroke(c, 'pen');
    expect(o).toMatchObject({ type: 'stroke', color: PENS.find(p => p.id === 'violet')!.hex, width: 5, alpha: 1 });
  });
  it('the highlighter is see-through and takes its own fixed alpha', () => {
    const c = board();
    c.setTool('highlighter'); c.pickColor('pink');
    const o = stroke(c, 'highlighter');
    expect(o.type).toBe('marker'); expect(o.alpha).toBeCloseTo(0.34); expect(o.color).toBe('#F7A6C4');
  });
  it('the eraser paints the paper colour, so it never leaves a white hole on the sheet', () => {
    const c = board();
    const o = stroke(c, 'eraser');
    expect(o).toMatchObject({ type: 'marker', color: PAPER.base, alpha: 1 });
  });
  it('no colour is typed in the component: every palette entry comes from the tokens', () => {
    const c = board();
    c.setTool('marker'); expect(c.palette().length).toBe(12);
    c.setTool('pen'); expect(c.palette().length).toBe(6);
    c.setTool('highlighter'); expect(c.palette().length).toBe(3);
    c.setTool('select'); expect(c.palette().length).toBe(0);
  });
  it('the student\'s own stickers are listed and one is copied into the note then placed on the board', async () => {
    const f = TestBed.createComponent(NoteCanvas); (f.componentRef as ComponentRef<NoteCanvas>).setInput('card', { ...NOTE });
    const c = f.componentInstance;
    vi.spyOn(api, 'myStickers').mockResolvedValue([{ id: 31, note_id: 2, bytes: 5, url: '/api/notes/2/images/31' }]);
    vi.spyOn(api, 'reuseSticker').mockResolvedValue({ ...NOTE, images: [{ id: 44, kind: 'sticker', bytes: 5, url: '/u' }] });
    await c.ngOnInit();
    expect(c.mine().map(s => s.id)).toEqual([31]);
    await c.useMine(c.mine()[0]);
    expect(api.reuseSticker).toHaveBeenCalledWith(5, 31);
    expect(c.objs()[0]).toMatchObject({ type: 'image', image_id: 44 });
  });
  it('a picture uploaded from the dock becomes a sticker of the note', async () => {
    const f = TestBed.createComponent(NoteCanvas); (f.componentRef as ComponentRef<NoteCanvas>).setInput('card', { ...NOTE });
    const c = f.componentInstance;
    const up = vi.spyOn(api, 'addNoteImage').mockResolvedValue({ ...NOTE, images: [{ id: 51, kind: 'sticker', bytes: 9, url: '/u' }] });
    vi.spyOn(api, 'myStickers').mockResolvedValue([]);
    await c.ngOnInit();
    const file = new File([new Uint8Array([1])], 's.png', { type: 'image/png' });
    await c.newSticker({ target: { files: [file], value: 's.png' } } as any);
    expect(up).toHaveBeenCalledWith(5, 'sticker', file, 's.png');
    expect(c.objs()[0]).toMatchObject({ type: 'image', image_id: 51 });
  });
});
