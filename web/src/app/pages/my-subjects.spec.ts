import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { Api, ApiError } from '../api';
import { MySubjects } from './my-subjects';

async function mount(state = { chosen: ['anatomy'], available: ['anatomy', 'histology', 'pharmacology'] }) {
  const api = TestBed.inject(Api);
  vi.spyOn(api, 'mySubjects').mockResolvedValue(state);
  const f = TestBed.createComponent(MySubjects); f.detectChanges(); await f.whenStable(); f.detectChanges();
  return { api, f, c: f.componentInstance, el: f.nativeElement as HTMLElement };
}

describe('MySubjects', () => {
  it('shows the faculty subjects with the chosen ones pressed', async () => {
    const { el } = await mount();
    const b = [...el.querySelectorAll('.chips button')] as HTMLElement[];
    expect(b.map(x => x.textContent!.trim())).toEqual(['anatomy', 'histology', 'pharmacology']);
    expect(b.map(x => x.getAttribute('aria-pressed'))).toEqual(['true', 'false', 'false']);
  });
  it('toggling marks it unsaved; save sends the list and clears the unsaved state', async () => {
    const { api, c } = await mount();
    const put = vi.spyOn(api, 'setMySubjects').mockResolvedValue({ chosen: ['anatomy', 'histology'], available: [] });
    c.toggle('histology'); expect(c.dirty()).toBe(true);
    await c.save(); expect(put).toHaveBeenCalledWith(['anatomy', 'histology']); expect(c.dirty()).toBe(false);
  });
  it('never allows more than 8', async () => {
    const all = Array.from({ length: 10 }, (_, i) => 'sub' + i);
    const { c } = await mount({ chosen: [], available: all });
    all.forEach(x => c.toggle(x)); expect(c.chosen().length).toBe(8);
  });
  it('a refused save shows the server message and keeps the draft', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'setMySubjects').mockRejectedValue(new ApiError(422, 'unknown_subject', 'المادة دي مش موجودة'));
    c.toggle('histology'); await c.save(); expect(c.err()).toContain('مش موجودة'); expect(c.dirty()).toBe(true);
  });
  it('empty faculty library says so', async () => {
    const { el } = await mount({ chosen: [], available: [] });
    expect(el.textContent).toContain('مفيش مواد منشورة');
  });
});
