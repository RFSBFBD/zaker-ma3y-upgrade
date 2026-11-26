import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { PhotoLabels } from './photo-labels';

describe('PhotoLabels', () => {
  const mk = (labels: any[] = []) => {
    const c = TestBed.runInInjectionContext(() => new PhotoLabels());
    (c as any).noteId = () => 7; (c as any).img = () => ({ id: 3, kind: 'image', url: 'u', labels });
    return c;
  };
  it('a drawn box needs a name before it is added, and tiny boxes are ignored', () => {
    const c = mk(); c.draft.set({ x: .1, y: .1, w: .01, h: .01, text: '' }); c.up(); expect(c.pending()).toBeNull();
    c.draft.set({ x: .1, y: .1, w: .3, h: .2, text: '' }); c.up(); expect(c.pending()).not.toBeNull();
    c.add(); expect(c.regions().length).toBe(0);
    c.name.set('  الأذين  '); c.add(); expect(c.regions()[0].text).toBe('الأذين'); expect(c.dirty()).toBe(true);
  });
  it('removes a region and saves the list to the note image', async () => {
    const c = mk([{ x: 0, y: 0, w: .2, h: .2, text: 'أ' }, { x: .5, y: .5, w: .2, h: .2, text: 'ب' }]);
    c.ngDoCheck(); expect(c.regions().length).toBe(2); c.remove(0);
    const api = TestBed.inject(Api); const put = vi.spyOn(api, 'setLabels').mockResolvedValue({ id: 7 } as any);
    const out: any[] = []; c.card.subscribe(v => out.push(v)); await c.save();
    expect(put).toHaveBeenCalledWith(7, 3, [expect.objectContaining({ text: 'ب' })]); expect(out.length).toBe(1); expect(c.dirty()).toBe(false);
  });
});
