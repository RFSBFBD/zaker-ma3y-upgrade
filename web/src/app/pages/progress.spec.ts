import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Api } from '../api';
import { ProgressPage } from './progress';

const O = { streak: { current: 3, longest: 5, active_today: false, active_days: 8 }, due_cards: 2,
  subjects: [{ subject_id: 1, name: 'تشريح', lectures: 1, concepts: 4, seen: 2, coverage: 50, readiness: 45, band: 'medium', weak: [{ lecture_id: 9, concept: 'الشريان', seen: false }], strong: [{ lecture_id: 9, concept: 'القلب' }] },
             { subject_id: 2, name: 'فارما', lectures: 0, concepts: 0, seen: 0, coverage: 0, readiness: 0, band: 'no_data', weak: [], strong: [] }] };
async function mount(fail = false) {
  TestBed.configureTestingModule({ providers: [provideRouter([])] });
  const api = TestBed.inject(Api);
  vi.spyOn(api, 'progressOverview').mockImplementation(async () => { if (fail) throw new Error('x'); return O as any; });
  vi.spyOn(api, 'progressHistory').mockResolvedValue([{ date: '2026-11-26', answered: 4, correct: 3, cards: 1 }, { date: '2026-11-25', answered: 0, correct: 0, cards: 0 }]);
  const f = TestBed.createComponent(ProgressPage); f.detectChanges(); await f.whenStable(); await new Promise(r => setTimeout(r, 20)); f.detectChanges();
  return f.nativeElement as HTMLElement;
}
afterEach(() => vi.restoreAllMocks());
describe('ProgressPage', () => {
  it('shows streak, readiness with its honest note, weak and strong concepts, and an empty subject message', async () => {
    const el = await mount();
    expect(el.querySelector('#streak-n')!.textContent).toBe('3');
    expect(el.querySelector('#streak')!.textContent).toContain('لسه ما ذاكرتش');
    const s = el.querySelectorAll('.subj');
    expect(s[0].querySelector('.ready')!.textContent).toContain('45%'); expect(s[0].textContent).toContain('مش توقع للدرجة');
    expect(s[0].querySelector('.weak')!.textContent).toContain('الشريان'); expect(s[0].querySelector('.strong')!.textContent).toContain('القلب');
    expect(s[1].textContent).toContain('مفيش محاضرات'); expect(s[1].querySelector('.ready')).toBeNull();
    expect(el.querySelectorAll('#hist tbody tr').length).toBe(1);
  });
  it('shows an error instead of fake numbers when loading fails', async () => {
    const el = await mount(true);
    expect(el.querySelector('#err')).not.toBeNull(); expect(el.querySelector('#streak')).toBeNull();
  });
});
