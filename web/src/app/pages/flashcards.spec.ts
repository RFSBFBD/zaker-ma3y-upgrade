import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { FlashcardsPage } from './flashcards';

const C = (id: number, front: string) => ({ id, front, back: 'ans' + id, lecture_id: null, source: 'manual', reps: 0, interval_days: 0, due_at: '' });
async function mount(due = [C(1, 'سؤال 1'), C(2, 'سؤال 2')]) {
  const api = TestBed.inject(Api);
  let q = [...due];
  vi.spyOn(api, 'dueCards').mockImplementation(async () => q as any);
  vi.spyOn(api, 'cards').mockResolvedValue(due as any);
  vi.spyOn(api, 'cardStats').mockImplementation(async () => ({ total: 2, due: q.length, reviewed_today: 0 }));
  const rev = vi.spyOn(api, 'reviewCard').mockImplementation(async (id: number) => { q = q.filter(x => x.id !== id); return {} as any; });
  const add = vi.spyOn(api, 'addCard').mockResolvedValue(C(3, 'n') as any);
  const f = TestBed.createComponent(FlashcardsPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 20)); f.detectChanges();
  return { f, c: f.componentInstance, el: f.nativeElement as HTMLElement, rev, add };
}
afterEach(() => vi.restoreAllMocks());
describe('FlashcardsPage', () => {
  it('shows the question first, the answer only after Show answer, then grades and moves to the next card', async () => {
    const { f, c, el, rev } = await mount();
    expect(el.querySelector('#front')!.textContent).toContain('سؤال 1'); expect(el.querySelector('#back')).toBeNull();
    (el.querySelector('#reveal') as HTMLButtonElement).click(); f.detectChanges(); expect(el.querySelector('#back')!.textContent).toContain('ans1');
    await c.grade(2); await new Promise(r => setTimeout(r, 10)); f.detectChanges();
    expect(rev).toHaveBeenCalledWith(1, 2); expect(el.querySelector('#front')!.textContent).toContain('سؤال 2'); expect(el.querySelector('#back')).toBeNull();
    expect(el.querySelector('#due-n')!.textContent).toBe('1');
  });
  it('says so when nothing is due, and refuses an empty card without calling the API', async () => {
    const { f, c, el, add } = await mount([]);
    expect(el.querySelector('#none-due')).not.toBeNull();
    c.front = '  '; c.back = 'x'; await c.add(); f.detectChanges();
    expect(add).not.toHaveBeenCalled(); expect(el.querySelector('#err')).not.toBeNull();
    c.front = 'q'; c.back = 'a'; await c.add(); expect(add).toHaveBeenCalledWith('q', 'a');
  });
  it('generates AI cards for the chosen lecture and shows a clear message when nothing grounded comes back', async () => {
    const { f, c, el } = await mount();
    const api = TestBed.inject(Api);
    vi.spyOn(api, 'lectures').mockResolvedValue([{ id: 7, title: 'م', status: 'ready' }] as any);
    await c.ngOnInit(); f.detectChanges();
    const gen = vi.spyOn(api, 'genCards').mockResolvedValueOnce({ saved: 2 });
    c.genConcept = 'الزورب'; await c.generate(); f.detectChanges();
    expect(gen).toHaveBeenCalledWith(7, 'الزورب'); expect(el.querySelector('#genmsg')!.textContent).toContain('2');
    const { ApiError } = await import('../api');
    gen.mockRejectedValueOnce(new ApiError(422, 'no_grounded_cards', 'مقدرتش أطلع بطاقات مدعومة بنص المحاضرة للمفهوم ده.')); await c.generate(); f.detectChanges();
    expect(el.querySelector('#generr')!.textContent).toContain('مدعومة');
    // An empty concept is not an error any more: it asks for cards covering the whole lecture, so the call goes out
    // with an empty concept instead of being refused.
    c.genConcept = ' '; await c.generate(); f.detectChanges();
    expect(gen).toHaveBeenCalledTimes(3);
    expect(gen).toHaveBeenLastCalledWith(7, '');
  });
});
