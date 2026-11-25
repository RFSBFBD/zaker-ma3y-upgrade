import { TestBed } from '@angular/core/testing';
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
    expect(s).toHaveBeenCalledWith(5, 't2', 'new', null); expect(c.msg()).toContain('Saved'); expect(c.err()).toBe('');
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
  it('theme is a manual attribute and is removable', () => {
    const p = TestBed.inject(Prefs);
    p.setTheme('rose'); expect(document.documentElement.getAttribute('data-theme')).toBe('rose');
    p.setTheme('default'); expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
  });
});
