import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Api, ApiError } from '../api';
import { PlanPage } from './plan';

const L = (tasks: any[], overdue = 0) => ({ today: '2026-11-26', tasks, overdue, done: 0, total: tasks.length });
const T1 = { id: 1, subject_id: 1, lecture_id: null, title: 'ذاكر: أ', due_date: '2026-11-26', priority: 3, minutes: 40, kind: 'auto', done: false, overdue: false, today: true };
const T2 = { ...T1, id: 2, title: 'قديمة', due_date: '2026-11-20', overdue: true, today: false, kind: 'manual' };
async function mount() {
  const api = TestBed.inject(Api);
  vi.spyOn(api, 'subjects').mockResolvedValue([{ id: 1, name: 'تشريح' }]);
  vi.spyOn(api, 'planExams').mockResolvedValue([{ subject_id: 1, exam_date: '2026-12-10' }]);
  const list = vi.spyOn(api, 'planTasks').mockResolvedValue(L([T1, T2], 1) as any);
  const f = TestBed.createComponent(PlanPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 20)); f.detectChanges();
  return { f, api, c: f.componentInstance, el: f.nativeElement as HTMLElement, list };
}
afterEach(() => vi.restoreAllMocks());
describe('PlanPage', () => {
  it('shows tasks with overdue and today markers and the saved exam date', async () => {
    const { el, c } = await mount();
    expect(el.querySelectorAll('#tasks .task').length).toBe(2); expect(el.querySelector('#tasks .addrow')).not.toBeNull();
    expect(el.querySelector('#overdue')!.textContent).toContain('1'); expect(el.querySelector('#tasks')!.textContent).toContain('النهارده');
    expect(c.examOf(1)).toBe('2026-12-10');
  });
  it('rejects a past exam date with a clear message, generates the plan, toggles and validates new tasks', async () => {
    const { f, api, c, el } = await mount();
    vi.spyOn(api, 'setExam').mockRejectedValueOnce(new ApiError(422, 'exam_in_past', 'x')); await c.setExam(1, '2020-01-01'); f.detectChanges();
    expect(el.querySelector('#err')!.textContent).toContain('عدّى');
    const gen = vi.spyOn(api, 'planGenerate').mockResolvedValue({ created: 3 }); await c.generate(); f.detectChanges();
    expect(gen).toHaveBeenCalled(); expect(el.querySelector('#msg')!.textContent).toContain('3');
    const mk = vi.spyOn(api, 'markTask').mockResolvedValue({} as any); await c.toggle(1, true); expect(mk).toHaveBeenCalledWith(1, true);
    const add = vi.spyOn(api, 'addTask').mockResolvedValue({} as any);
    c.title = ' '; await c.add(); expect(add).not.toHaveBeenCalled();
    c.title = 'مهمة'; c.due = '2026-11-27'; await c.add(); expect(add).toHaveBeenCalledWith('مهمة', '2026-11-27');
  });
});
