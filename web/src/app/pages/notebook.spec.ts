import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api, ApiError, NoteCard } from '../api';
import { Prefs, T } from '../i18n';
import { NotebookPage } from './notebook';

const NOTE: NoteCard = { id: 5, title: 't', body: 'b', lecture_id: null, updated_at: '', images: [] };

describe('NotebookPage', () => {
  let c: NotebookPage; let api: Api;
  beforeEach(() => {
    TestBed.configureTestingModule({});
    api = TestBed.inject(Api);
    c = TestBed.runInInjectionContext(() => new NotebookPage());
  });
  afterEach(() => vi.restoreAllMocks());

  it('save sends title and body and shows a confirmation', async () => {
    const s = vi.spyOn(api, 'saveNote').mockResolvedValue({ ...NOTE, body: 'new' });
    c.notes.set([NOTE]); c.cur.set(NOTE); c.title.set('t2'); c.body.set('new');
    await c.save();
    expect(s).toHaveBeenCalledWith(5, 't2', 'new', null, []); expect(c.msg()).toContain('Saved'); expect(c.err()).toBe('');
  });
  it('a new note is a draft: no record is created until the first save', async () => {
    const made = vi.spyOn(api, 'createNote').mockResolvedValue({ ...NOTE, id: 9, title: 'ع', body: 'ن' });
    const saved = vi.spyOn(api, 'saveNote').mockResolvedValue({ ...NOTE, id: 9, title: 'ع', body: 'ن' });
    vi.spyOn(api, 'notes').mockResolvedValue([NOTE]);
    c.newNote();
    expect(made).not.toHaveBeenCalled(); expect(c.cur()?.id).toBe(0);
    await c.save();
    expect(made).not.toHaveBeenCalled(); expect(c.err()).toContain('اكتب عنوان');
    c.title.set('ع'); c.body.set('ن');
    await c.save();
    expect(made).toHaveBeenCalledWith('ع', 'ن');
    expect(saved).toHaveBeenCalledWith(9, 'ع', 'ن', null, []);
  });
  it('search and tag filter go to the server, tags are saved from the comma list, and the review link carries the filter', async () => {
    const n = vi.spyOn(api, 'notes').mockResolvedValue([NOTE]); vi.spyOn(api, 'noteTags').mockResolvedValue([{ tag: 'كلى', count: 2 }]);
    c.q.set('فلتر'); await c.pickTag('كلى');
    expect(n).toHaveBeenLastCalledWith({ q: 'فلتر', tag: 'كلى' }); expect(c.tagList()).toEqual([{ tag: 'كلى', count: 2 }]);
    expect(c.reviewUrl()).toContain('q='); expect(c.reviewUrl()).toContain('tag=');
    await c.pickTag('كلى'); expect(c.tag()).toBe('');
    const s = vi.spyOn(api, 'saveNote').mockResolvedValue({ ...NOTE, tags: ['أ', 'ب'] });
    c.notes.set([NOTE]); c.cur.set(NOTE); c.title.set('t'); c.body.set('b'); c.tagText.set('أ، ب, ,'); await c.save();
    expect(s).toHaveBeenCalledWith(5, 't', 'b', null, ['أ', 'ب']);
  });
  it('a refused save shows the server message and no confirmation', async () => {
    vi.spyOn(api, 'saveNote').mockRejectedValue(new ApiError(409, 'quota_exceeded', 'مساحتك مش مكفية.'));
    c.cur.set(NOTE); await c.save();
    expect(c.err()).toContain('مساحتك'); expect(c.msg()).toBe('');
  });
  it('a pasted image goes up as kind image; non-image paste is ignored', async () => {
    const up = vi.spyOn(api, 'addNoteImage').mockResolvedValue(NOTE);
    c.cur.set(NOTE);
    const img = new File([new Uint8Array([1])], 'p.png', { type: 'image/png' });
    const prevent = vi.fn();
    await c.onPaste({ clipboardData: { files: [img] }, preventDefault: prevent } as any);
    expect(up).toHaveBeenCalledWith(5, 'image', img, 'p.png'); expect(prevent).toHaveBeenCalled();
    up.mockClear();
    await c.onPaste({ clipboardData: { files: [new File(['x'], 'a.txt', { type: 'text/plain' })] }, preventDefault: prevent } as any);
    expect(up).not.toHaveBeenCalled();
  });
});

describe('NotebookPage sticker bar', () => {
  const ST = { id: 8, kind: 'sticker', bytes: 1, url: 'u', layout: { x: .5, y: .5, scale: 1, rot: 0 }, attribution: 'BodyParts3D credit' } as any;
  const PH = { id: 9, kind: 'image', bytes: 1, url: 'u2' } as any;
  let api: Api;
  beforeEach(() => { TestBed.configureTestingModule({ providers: [provideRouter([])] }); api = TestBed.inject(Api); });
  afterEach(() => vi.restoreAllMocks());
  async function mount(note: NoteCard) {
    vi.spyOn(api, 'notes').mockResolvedValue([note]);
    vi.spyOn(api, 'mySubjects').mockResolvedValue({ chosen: [], available: [] });
    vi.spyOn(api, 'library').mockResolvedValue([]);
    const f = TestBed.createComponent(NotebookPage); f.detectChanges(); await f.whenStable(); f.detectChanges();
    f.componentInstance.cur.set(note); f.detectChanges(); await f.whenStable(); f.detectChanges();
    return { f, c: f.componentInstance, el: f.nativeElement as HTMLElement };
  }
  it('stickers are kept out of the photo list; photos stay', () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    const n = { ...NOTE, images: [ST, PH] };
    expect(c.pics(n).map(i => i.id)).toEqual([9]); expect(c.hasPics(n)).toBe(true);
    expect(c.hasPics({ ...NOTE, images: [ST] })).toBe(false);
  });
  it('the sticker bar is rendered inside an open note, printed with the note (controls and library dock are no-print), with the credit line of its stickers', async () => {
    const { el } = await mount({ ...NOTE, images: [ST] });
    const bar = el.querySelector('nb-stickers'); expect(bar).not.toBeNull();
    expect(bar!.classList.contains('no-print')).toBe(false);
    expect(bar!.querySelector('.board')).not.toBeNull();
    expect(bar!.querySelector('.dock')).toBeNull();   // the library dock now lives only in the note canvas
    expect(el.querySelector('nb-canvas .dock')!.classList.contains('no-print')).toBe(true);
    expect(bar!.textContent).toContain('BodyParts3D credit');
  });
  it('a card coming back from the bar replaces the open note', async () => {
    const { c } = await mount({ ...NOTE, images: [] });
    c.merge({ ...NOTE, images: [ST] });
    expect(c.cur()!.images.length).toBe(1); expect(c.notes()[0].images[0].id).toBe(8);
  });
});

describe('Prefs and the t pipe', () => {
  beforeEach(() => { localStorage.clear(); TestBed.configureTestingModule({}); });
  it('switches language and direction, persists, and falls back to Arabic when English is missing', () => {
    const p = TestBed.inject(Prefs); const t = TestBed.runInInjectionContext(() => new T());
    expect(t.transform('عربي', 'English')).toBe('عربي');
    p.setLang('en');
    expect(document.documentElement.dir).toBe('ltr'); expect(localStorage.getItem('nb.lang')).toBe('en');
    expect(t.transform('عربي', 'English')).toBe('English'); expect(t.transform('عربي')).toBe('عربي');
    p.setLang('ar'); expect(document.documentElement.dir).toBe('rtl');
  });
  it('palette is one of the two brand modes, manual, and saved in this browser', () => {
    const p = TestBed.inject(Prefs);
    expect(document.documentElement.getAttribute('data-palette')).toBe('rose');
    p.setPalette('night');
    expect(p.palette()).toBe('night'); expect(document.documentElement.getAttribute('data-palette')).toBe('night');
    expect(localStorage.getItem('nb.palette')).toBe('night');
    p.togglePalette();
    expect(document.documentElement.getAttribute('data-palette')).toBe('rose');
    expect(localStorage.getItem('nb.palette')).toBe('rose');
  });
  it('day and night is a removable attribute, is saved, and moves the browser bar colour with the palette', () => {
    const p = TestBed.inject(Prefs);
    const meta = document.createElement('meta'); meta.setAttribute('name', 'theme-color'); document.head.appendChild(meta);
    try {
      p.setMode('light');
      expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
      expect(localStorage.getItem('nb.mode')).toBe('light');
      expect(meta.getAttribute('content')).toBe('#FBF3EC');
      p.setMode('dark');
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
      expect(meta.getAttribute('content')).toBe('#1E1017');
      p.setPalette('night');
      expect(meta.getAttribute('content')).toBe('#0D1220');
      p.toggleMode();
      expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
      expect(meta.getAttribute('content')).toBe('#F4F5F7');
    } finally { meta.remove(); }
  });
  it('comes back with the saved palette and mode, and upgrades the old single theme key', () => {
    localStorage.setItem('nb.palette', 'night'); localStorage.setItem('nb.mode', 'dark');
    TestBed.resetTestingModule(); TestBed.configureTestingModule({});
    const p = TestBed.inject(Prefs);
    expect(p.palette()).toBe('night'); expect(p.mode()).toBe('dark');
    expect(document.documentElement.getAttribute('data-palette')).toBe('night');
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    localStorage.clear(); localStorage.setItem('nb.theme', 'ocean');
    TestBed.resetTestingModule(); TestBed.configureTestingModule({});
    expect(TestBed.inject(Prefs).palette()).toBe('night');
  });
});


describe('NotebookPage AI review, stickers and the workspace', () => {
  let api: Api;
  const note: NoteCard = { ...NOTE, id: 5, body: 'القلب 4 حجرات' };
  beforeEach(() => { TestBed.configureTestingModule({ providers: [provideRouter([])] }); api = TestBed.inject(Api); });
  afterEach(() => vi.restoreAllMocks());

  it('the review reads the saved note and shows what came back', async () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    const r = { summary: 'كويس', strengths: ['منظم'], gaps: ['الصمامات'], corrections: [{ text: '3 حجرات', issue: 'عدد', fix: '4 حجرات' }],
                questions: ['إيه وظيفة الأذين؟'], flagged: [], chunks: 1, truncated: false };
    const spy = vi.spyOn(api, 'reviewNote').mockResolvedValue(r);
    c.cur.set(note); c.body.set(note.body);
    await c.review();
    expect(spy).toHaveBeenCalledWith(5); expect(c.rv()).toEqual(r); expect(c.rvErr()).toBe(''); expect(c.rvBusy()).toBe(false);
  });
  it('a note that was never saved is not sent for review', async () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    const spy = vi.spyOn(api, 'reviewNote');
    c.cur.set({ ...note, id: 0 }); c.body.set('x');
    await c.review();
    expect(spy).not.toHaveBeenCalled(); expect(c.rvErr()).toContain('احفظ');
  });
  it('an empty note is not sent either', async () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    const spy = vi.spyOn(api, 'reviewNote');
    c.cur.set({ ...note, body: '' }); c.body.set('');
    await c.review();
    expect(spy).not.toHaveBeenCalled(); expect(c.rvErr()).toContain('فاضية');
  });
  it('an AI that is not connected gives a calm line, and the busy flag always clears', async () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    vi.spyOn(api, 'reviewNote').mockRejectedValue(new ApiError(409, 'ai_not_connected', 'x'));
    c.cur.set(note); c.body.set(note.body);
    await c.review();
    expect(c.rvErr()).toContain('مش متوصل'); expect(c.rvBusy()).toBe(false);
  });
  it('one of the student pictures becomes a sticker they can reuse', async () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    const spy = vi.spyOn(api, 'setImageKind').mockResolvedValue({ ...note, images: [{ id: 9, kind: 'sticker', bytes: 1, url: 'u' }] });
    c.cur.set(note);
    await c.makeSticker({ id: 9, kind: 'image', bytes: 1, url: 'u' });
    expect(spy).toHaveBeenCalledWith(5, 9, 'sticker'); expect(c.msg()).toContain('استيكر');
  });
  it('the drawing is saved as a sticker when the student asks for that', async () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    const up = vi.spyOn(api, 'addNoteImage').mockResolvedValue(note);
    c.cur.set(note);
    (c as any).cv = { nativeElement: { width: 640, height: 320, toBlob: (cb: (b: Blob) => void) => cb(new Blob([new Uint8Array([1])], { type: 'image/png' })),
      getContext: () => ({ fillRect() { /* noop */ }, beginPath() { /* noop */ }, moveTo() { /* noop */ }, lineTo() { /* noop */ }, stroke() { /* noop */ }, fillStyle: '', strokeStyle: '', lineWidth: 0, lineCap: '' }) } };
    await c.attachDrawing('sticker');
    expect(up).toHaveBeenCalledWith(5, 'sticker', expect.any(Blob), 'sticker.png');
  });
  it('the workspace opens and closes', () => {
    const c = TestBed.runInInjectionContext(() => new NotebookPage());
    expect(c.ws()).toBe(false); c.ws.set(true); expect(c.ws()).toBe(true);
  });
});
