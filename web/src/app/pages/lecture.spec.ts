import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Api, ApiError } from '../api';
import { LecturePage } from './lecture';

const DETAIL = { id: 5, title: 'م', status: 'ready', error: null, error_ar: null, bytes: 0, duration_min: 0, created_at: '', pack: { summary: [], explanation: [], map: { root: 'r', nodes: [] }, brainstorm: [] }, transcript: 'أ\n\nب', chat: [] };
const PROG = { total: 1, mastered: 0, items: [{ concept: 'ج', box: 1, seen: false, due: true, right: 0, wrong: 0 }] };

async function mount() {
  const api = TestBed.inject(Api);
  vi.spyOn(api, 'lecture').mockResolvedValue(DETAIL as any);
  vi.spyOn(api, 'progress').mockResolvedValue(PROG as any);
  vi.spyOn(api, 'next').mockResolvedValue({ next: null });
  const f = TestBed.createComponent(LecturePage);
  f.componentRef.setInput('id', '5');
  f.detectChanges();
  await f.componentInstance.load();
  f.detectChanges();
  return { f, api, c: f.componentInstance, el: f.nativeElement as HTMLElement };
}

describe('LecturePage quiz and ask states', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => { vi.restoreAllMocks(); });

  it('no-key quiz shows the server Arabic error and no question', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'quiz').mockRejectedValue(new ApiError(503, 'ai_not_connected', 'خدمة الذكاء الاصطناعي لسه مش متوصلة.'));
    await c.startQuiz('ج');
    expect(c.quizErr()).toContain('مش متوصلة');
    expect(c.quiz()).toBeNull();
    expect(c.quizBusy()).toBe(false);
  });

  it('asking for 3 questions queues the extra ones and next moves on; count is sent', async () => {
    const { api, c } = await mount(); const Q = (id: number) => ({ id, concept: 'ج', question: 'q' + id, options: ['a', 'b', 'c', 'd'] });
    const sp = vi.spyOn(api, 'quiz').mockResolvedValue({ items: [Q(1), Q(2), Q(3)], requested: 3 }); c.qcount = 3;
    await c.startQuiz('ج'); expect(sp).toHaveBeenCalledWith(expect.anything(), 'ج', expect.objectContaining({ count: 3 }));
    expect(c.quiz()?.id).toBe(1); expect(c.queue().length).toBe(2); c.nextQ(); expect(c.quiz()?.id).toBe(2); expect(c.queue().length).toBe(1);
    sp.mockResolvedValue(Q(9)); c.qcount = 1; await c.startQuiz('ج'); expect(c.quiz()?.id).toBe(9); expect(c.queue().length).toBe(0);
  });

  it('a kill-switch refusal is shown, not swallowed', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'quiz').mockRejectedValue(new ApiError(503, 'ai_disabled', 'خدمة الذكاء الاصطناعي متوقفة حاليًا من الإدارة.'));
    await c.startQuiz('ج');
    expect(c.quizErr()).toContain('متوقفة');
  });

  it('an empty concept never sends a request, and says so where the button is', async () => {
    const { api, c } = await mount();
    const sp = vi.spyOn(api, 'quiz');
    await c.startQuiz('   ');
    expect(sp).not.toHaveBeenCalled();
    expect(c.quizErr()).toContain('اكتب المفهوم');
    expect(c.quizBusy()).toBe(false);
  });

  it('a request that runs out of time frees the button, shows the reason and keeps the concept for a retry', async () => {
    const { f, api, c } = await mount();
    const sp = vi.spyOn(api, 'quiz').mockRejectedValueOnce(new ApiError(0, 'timeout', 'الطلب خد وقت أطول من المتوقع. جرّب تاني.'));
    await c.startQuiz('ج'); f.detectChanges();
    expect(c.quizBusy()).toBe(false);
    expect(c.quizErr()).toContain('وقت أطول');
    expect(c.lastC()).toBe('ج');
    sp.mockResolvedValue({ id: 11, concept: 'ج', question: 'س؟', options: ['1', '2'] });
    await c.startQuiz(c.lastC()); f.detectChanges();
    expect(c.quiz()?.id).toBe(11); expect(c.quizErr()).toBe('');
  });

  it('a follow-up button finds its question even when the answer is not right after it, and says so when it cannot', async () => {
    const { api, c } = await mount();
    const M = (id: number, role: string, content: string) => ({ id, role, content, cites: [], abstained: false });
    c.msgs.set([M(1, 'assistant', 'أهلاً'), M(2, 'user', 'إيه أهمية الدوبامين؟'), M(3, 'assistant', 'الدوبامين ناقل عصبي.')]);
    const ask = vi.spyOn(api, 'ask').mockResolvedValue({ id: 4, role: 'assistant', content: 'تفاصيل', cites: [], abstained: false } as any);
    await c.moreFromWeb(2);
    expect(ask).toHaveBeenCalledWith(expect.anything(), 'إيه أهمية الدوبامين؟', expect.anything(), 'web');
    expect(c.asking()).toBe(false);
    c.msgs.set([M(1, 'assistant', 'أهلاً')]);
    ask.mockClear();
    await c.moreFromWeb(0);
    expect(ask).not.toHaveBeenCalled();
    expect(c.err()).toContain('مش لاقي السؤال');
  });

  it('choosing an answer stores the graded result and refreshes progress', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'quiz').mockResolvedValue({ id: 9, concept: 'ج', question: 'س؟', options: ['1', '2'] });
    const ans = vi.spyOn(api, 'answerQuiz').mockResolvedValue({ correct: false, answer_idx: 1, explanation: 'ش', cites: [1] });
    await c.startQuiz('ج');
    await c.choose(0);
    expect(ans).toHaveBeenCalledWith(9, 0);
    expect(c.result()?.correct).toBe(false);
    expect(c.result()?.answer_idx).toBe(1);
  });

  it('starting a new quiz clears the previous result and error', async () => {
    const { api, c } = await mount();
    c.result.set({ correct: true, answer_idx: 0, explanation: '', cites: [] });
    c.quizErr.set('قديم');
    vi.spyOn(api, 'quiz').mockResolvedValue({ id: 10, concept: 'ج', question: 'س؟', options: ['1', '2'] });
    await c.startQuiz('ج');
    expect(c.result()).toBeNull();
    expect(c.quizErr()).toBe('');
  });

  it('ask error is surfaced and the busy flag is released', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'ask').mockRejectedValue(new ApiError(503, 'ai_not_connected', 'خدمة الذكاء الاصطناعي لسه مش متوصلة.'));
    c.q = 'سؤال';
    await c.ask();
    expect(c.err()).toContain('مش متوصلة');
    expect(c.asking()).toBe(false);
  });

  it('quiz_me intent switches to the progress tab and starts a quiz on the routed concept', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'ask').mockResolvedValue({ id: 0, role: 'assistant', content: 'تمام', cites: [], abstained: false, intent: 'quiz_me', action: 'quiz', concept: 'ج' } as any);
    const quiz = vi.spyOn(api, 'quiz').mockResolvedValue({ id: 3, concept: 'ج', question: 'س؟', options: ['1', '2'] });
    c.q = 'اختبرني'; await c.ask();
    expect(c.tab()).toBe('prog'); expect(quiz).toHaveBeenCalledWith(5, 'ج', { qtype: 'mcq', difficulty: null, count: 1 }); expect(c.asking()).toBe(false);
  });

  it('shows why the next concept was chosen', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'next').mockResolvedValue({ next: { concept: 'ج', reason: 'missed_recently', level: 'foundation', box: 0 } });
    await c.refreshNext();
    expect(c.nextHint()?.concept).toBe('ج'); expect(c.reasonText('missed_recently')).toContain('غلطت'); expect(c.levelText('challenge')).toBe('تحدي');
  });
});

describe('LecturePage illustrations', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  it('shows an honest unavailable note on the map tab and does not claim generation', async () => {
    const { c, api, f, el } = await mount();
    api.me.set({ capabilities: { ai: true, illustrations: false } } as any);
    c.tab.set('map'); f.detectChanges();
    expect(c.illustrationsOn()).toBe(false);
    expect(el.textContent).toContain('مش متاحة دلوقتي');
  });

  it('unclear: shows the answer in the ask tab, offers a check question for the concept, and a refusal shows no check', async () => {
    const { api, c } = await mount();
    vi.spyOn(api, 'clarify').mockResolvedValue({ id: 9, role: 'assistant', content: 'ببساطة', cites: [1], abstained: false, concept: 'ج' } as any);
    await c.unclear(0);
    expect(c.tab()).toBe('ask'); expect(c.msgs().at(-1)?.content).toBe('ببساطة'); expect(c.checkConcept()).toBe('ج');
    const quiz = vi.spyOn(api, 'quiz').mockResolvedValue({ id: 1, concept: 'ج', question: 'س', options: ['1', '2', '3', '4'] } as any);
    await c.checkNow('ج');
    expect(quiz).toHaveBeenCalledWith(5, 'ج', { qtype: 'mcq', difficulty: null, count: 1 }); expect(c.tab()).toBe('prog'); expect(c.checkConcept()).toBeNull();
    vi.spyOn(api, 'clarify').mockRejectedValue(new ApiError(422, 'ai_not_connected', 'مش متوصلة'));
    await c.unclear(0);
    expect(c.err()).toContain('مش متوصلة'); expect(c.checkConcept()).toBeNull();
  });

  it('explanation language: choice is stored, sent with explain/clarify/ask, and an error is shown', async () => {
    const { api, c } = await mount();
    c.setXlang('egy'); expect(localStorage.getItem('nb.xlang')).toBe('egy');
    const ex = vi.spyOn(api, 'explain').mockResolvedValue({ id: 0, content: 'شرح', cites: [1], abstained: false, cached: false, lang: 'egy' } as any);
    expect(await c.explainIn(0)).toBe(true);
    expect(ex).toHaveBeenCalledWith(5, 0, 'egy'); expect(c.gen(0)?.text).toBe('شرح'); expect(c.gen(1)).toBeNull();
    const cl = vi.spyOn(api, 'clarify').mockResolvedValue({ id: 4, role: 'assistant', content: 'x', cites: [1], abstained: true, concept: null } as any);
    await c.unclear(0); expect(cl).toHaveBeenCalledWith(5, 0, 'egy');
    vi.spyOn(api, 'explain').mockRejectedValue(new ApiError(422, 'ai_not_connected', 'مش متوصلة'));
    expect(await c.explainIn(0)).toBe(false); expect(c.err()).toContain('مش متوصلة');
    c.setXlang('');
  });

  it('past exams: add clears the form and reloads; a refusal keeps the text and shows the message', async () => {
    const { api, c } = await mount();
    const add = vi.spyOn(api, 'addExam').mockResolvedValue({ id: 1, subject_id: 1, title: 't', lecturer: '', chars: 30, questions: 2 });
    vi.spyOn(api, 'emphasis').mockResolvedValue({ exams: 1, total_questions: 2, small_sample: true, concepts: [], no_match: [] });
    vi.spyOn(api, 'exams').mockResolvedValue([]); vi.spyOn(api, 'refresh').mockResolvedValue(undefined as any);
    c.exTitle = 'امتحان'; c.exBody = 'سؤال طويل كفاية للاختبار';
    await c.addExam();
    expect(add).toHaveBeenCalled(); expect(c.exBody).toBe(''); expect(c.emp()?.small_sample).toBe(true);
    add.mockRejectedValue(new ApiError(409, 'quota_exceeded', 'مساحتك مش مكفية.'));
    c.exTitle = 'ب'; c.exBody = 'نص'; await c.addExam();
    expect(c.exErr()).toContain('مساحتك'); expect(c.exBody).toBe('نص');
  });

  it('AI summary sends the chosen mode and depth, shows cites, and shows an abstain message', async () => {
    const { f, api, c, el } = await mount();
    const sm = vi.spyOn(api, 'summary').mockResolvedValueOnce({ content: 'نقطة 1', cites: [2], abstained: false, mode: 'exam', depth: 'advanced' });
    c.sumMode = 'exam'; c.sumDepth = 'advanced'; await c.makeSummary(); f.detectChanges();
    expect(sm).toHaveBeenCalledWith(5, 'exam', 'advanced', ''); expect(el.querySelector('#sumout')!.textContent).toContain('نقطة 1');
    sm.mockResolvedValueOnce({ content: '', cites: [], abstained: true, mode: 'exam', depth: 'advanced' }); await c.makeSummary(); f.detectChanges();
    expect(el.querySelector('#sumout')!.textContent).toContain('مقدرتش');
    sm.mockRejectedValueOnce(new ApiError(503, 'ai_not_connected', 'مش متوصلة')); await c.makeSummary(); f.detectChanges();
    expect(c.sumErr()).toContain('مش متوصلة'); expect(c.sumOut()).toBeNull();
  });
  it('quiz uses the chosen type and difficulty (auto difficulty sends none)', async () => {
    const { api, c } = await mount();
    const q = vi.spyOn(api, 'quiz').mockResolvedValue({ id: 1, concept: 'ج', question: 'س؟', options: ['صح', 'غلط'] });
    c.qtype = 'tf'; c.qdiff = 'challenge'; await c.startQuiz('ج');
    expect(q).toHaveBeenCalledWith(5, 'ج', { qtype: 'tf', difficulty: 'challenge', count: 1 });
    c.qdiff = ''; await c.startQuiz('ج'); expect(q).toHaveBeenLastCalledWith(5, 'ج', { qtype: 'tf', difficulty: null, count: 1 });
  });

  it('after an abstain the student can ask for a general-knowledge answer; it is labelled external', async () => {
    const { f, api, c, el } = await mount();
    c.msgs.set([{ id: 1, role: 'user', content: 'سؤال برا المحاضرة', cites: [], abstained: false }, { id: 2, role: 'assistant', content: 'مش لاقي', cites: [], abstained: true },
                { id: 3, role: 'assistant', content: 'رد', cites: [2], abstained: false }]);
    c.tab.set('ask'); f.detectChanges();
    expect(el.querySelector('.askweb')).not.toBeNull();
    const ext = vi.spyOn(api, 'askExternal').mockResolvedValue({ id: 9, role: 'assistant', content: 'معلومة عامة', cites: [], abstained: false, source: 'external' });
    await c.askExternal(1); f.detectChanges();
    expect(ext).toHaveBeenCalledWith(5, 'سؤال برا المحاضرة'); expect(el.querySelector('.ext')!.textContent).toContain('من خارج المحاضرة');
    ext.mockRejectedValueOnce(new ApiError(503, 'ai_disabled', 'متوقفة')); await c.askExternal(1); expect(c.err()).toContain('متوقفة');
  });
  it('chat mode toggle is sent to the server; web answers show the outside label and source links; more-detail asks the web', async () => {
    const { f, api, c, el } = await mount();
    const ask = vi.spyOn(api, 'ask').mockResolvedValue({ id: 20, role: 'assistant', content: 'رد من النت', cites: [], abstained: false, source: 'web', web_sources: [{ title: 'فيروس', url: 'https://ar.wikipedia.org/wiki/X', licence: 'CC BY-SA 4.0' }] } as any);
    c.tab.set('ask'); c.q = 'ما هو الفيروس؟'; await c.ask();
    expect(ask).toHaveBeenLastCalledWith(5, 'ما هو الفيروس؟', expect.anything(), 'sources', []); c.setMode('web'); expect(localStorage.getItem('nb-mode-5-0')).toBe('web'); c.setMode('sources');
    f.detectChanges();
    expect(el.querySelector('.webnote')!.textContent).toContain('ويكيبيديا');
    expect(el.querySelector('.webnote a')!.getAttribute('href')).toBe('https://ar.wikipedia.org/wiki/X');
    c.setMode('sources'); c.q = 'سؤال تاني'; await c.ask(); expect(ask).toHaveBeenLastCalledWith(5, 'سؤال تاني', expect.anything(), 'sources', []);
    c.setMode('sources'); c.msgs.set([{ id: 1, role: 'user', content: 'س', cites: [], abstained: false }, { id: 2, role: 'assistant', content: 'ج', cites: [1], abstained: false, source: 'lecture' }]); f.detectChanges();
    expect(el.querySelector('.moreweb')).not.toBeNull();
    await c.moreFromWeb(1); expect(ask).toHaveBeenLastCalledWith(5, 'س', expect.anything(), 'web');
    f.detectChanges();
  });
  it('source selection: chosen lectures are sent, remembered per chat, and a cite from another lecture opens that lecture passage', async () => {
    const { f, api, c, el } = await mount();
    vi.spyOn(api, 'lectures').mockResolvedValue([{ id: 5, title: 'هنا', status: 'ready' }, { id: 8, title: 'محاضرة تانية', status: 'ready' }, { id: 9, title: 'لسه', status: 'processing' }] as any);
    await c.loadSources(); expect(c.others().map(x => x.id)).toEqual([8]);
    c.toggleSrc(8); expect(localStorage.getItem('nb-srcs-5-0')).toBe('[8]');
    const ask = vi.spyOn(api, 'ask').mockResolvedValue({ id: 30, role: 'assistant', content: 'رد', cites: [2], abstained: false, cite_refs: [{ g: 2, lecture_id: 8, n: 1, title: 'محاضرة تانية' }] } as any);
    c.tab.set('ask'); c.q = 'سؤال عبر محاضرتين'; await c.ask(); expect(ask).toHaveBeenLastCalledWith(5, 'سؤال عبر محاضرتين', expect.anything(), 'sources', [8]);
    f.detectChanges(); expect(el.querySelector('.refbtn')!.textContent).toContain('محاضرة تانية');
    vi.spyOn(api, 'lecture').mockResolvedValue({ segments: [{ n: 1, text: 'نص المحاضرة التانية', t: 75 }] } as any);
    await c.segRef({ lecture_id: 8, n: 1, title: 'محاضرة تانية' }); f.detectChanges();
    expect(el.querySelector('#refcard')!.textContent).toContain('نص المحاضرة التانية'); expect(el.querySelector('#refcard')!.textContent).toContain('1:15');
    c.setMode('web'); await c.ask().catch(() => 0); localStorage.removeItem('nb-srcs-5-0');
  });
});

describe('LecturePage sourced answers (ask-sourced)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));
  afterEach(() => { vi.restoreAllMocks(); });

  const ANSWER = {
    id: 40, content: 'نص', cites: [1, 2], abstained: false, label: '', dropped: 1,
    sentences: [{ text: 'الصمام المترالي بين الأذين الأيسر والبطين الأيسر.', refs: [1], support: 0.8 }],
    sources: [
      { number: 1, kind: 'lecture', label: 'L3', title: 'محاضرة', page: '', url: '', licence: '', attribution: '', n: 3, lecture_id: 5 },
      { number: 2, kind: 'source', label: 'K7', title: 'CDC — Valvular disease', page: '12', url: 'https://www.cdc.gov/x', licence: 'CC0 1.0', attribution: 'CDC', n: 7, source_id: 2 },
    ],
  };

  it('sends the question to ask-sourced, prints each sentence with its reference number, and links the approved source', async () => {
    const { f, api, c, el } = await mount();
    const sp = vi.spyOn(api, 'askSourced').mockResolvedValue(ANSWER as any);
    const askSpy = vi.spyOn(api, 'ask');
    c.tab.set('ask'); f.detectChanges();
    el.querySelector<HTMLButtonElement>('#m-sourced')!.click(); f.detectChanges();
    expect(c.mode()).toBe('sourced');
    expect(localStorage.getItem('nb-mode-5-0')).toBe('sourced');
    c.q = 'الصمام المترالي؟';
    await c.ask();
    expect(sp).toHaveBeenCalledWith(5, 'الصمام المترالي؟', expect.anything());
    expect(askSpy).not.toHaveBeenCalled();
    f.detectChanges();
    const box = el.querySelector('.sourced')!;
    expect(box.textContent).toContain('بين الأذين الأيسر');
    expect(box.querySelector('button.cite')!.textContent).toContain('1');
    expect(box.querySelector('[data-ref="2"] a')!.getAttribute('href')).toBe('https://www.cdc.gov/x');
    expect(box.querySelector('[data-ref="2"]')!.textContent).toContain('CC0 1.0');
    expect(box.querySelector('[data-ref="1"]')!.textContent).toContain('من محتواك');
    expect(c.asking()).toBe(false);
  });

  it('a question nothing supports shows the abstain text and no reference numbers', async () => {
    const { f, api, c, el } = await mount();
    vi.spyOn(api, 'askSourced').mockResolvedValue({ id: 41, content: 'مش موجود في المحتوى بتاعك.', cites: [], abstained: true, label: 'مش موجود في المحتوى بتاعك.', sentences: [], sources: [], dropped: 0 } as any);
    c.setMode('sourced'); c.tab.set('ask'); c.q = 'سؤال مش في المحتوى';
    await c.ask(); f.detectChanges();
    const bub = el.querySelectorAll('.bub')[1] as HTMLElement;
    expect(bub.textContent).toContain('مش موجود في المحتوى');
    expect(bub.querySelector('.sourced')).toBeNull();
    expect(bub.querySelector('.askweb')).not.toBeNull();
  });

  it('a medical term is a chip with the reference sentence behind it, and «بسّطها أكتر» adds a simpler answer', async () => {
    const { f, api, c, el } = await mount();
    const withTerms = { ...ANSWER, terms: [{ term: 'mitral valve', sentence: 'The mitral valve sits between the left atrium and the left ventricle.', ref: 2 }] };
    vi.spyOn(api, 'askSourced').mockResolvedValue(withTerms as any);
    c.setMode('sourced'); c.tab.set('ask'); c.q = 'الصمام المترالي؟';
    await c.ask(); f.detectChanges();
    const chip = el.querySelector('.sourced [data-term]') as HTMLButtonElement;
    expect(chip.textContent).toContain('mitral valve');
    expect(el.querySelector('[data-termsrc]')).toBeNull();
    chip.click(); f.detectChanges();
    expect(el.querySelector('[data-termsrc]')!.textContent).toContain('left atrium');
    const simpler = { ...ANSWER, id: 42, content: 'أبسط', sentences: [{ text: 'الصمام بين الأذين والبطين.', refs: [1], support: 0.6 }], terms: [] };
    const sp = vi.spyOn(api, 'simplifySourced').mockResolvedValue(simpler as any);
    expect(el.querySelector('.sourced [data-simplify]')).not.toBeNull();
    await c.simplifyMore(c.msgs()[1]);
    f.detectChanges();
    expect(sp).toHaveBeenCalledWith(5, 40, expect.anything());
    expect(c.msgs().length).toBe(3);
    expect(c.msgs()[2].sentences?.[0].text).toContain('بين الأذين');
  });

  it('a simplification that leaves the reference shows a plain sentence instead of a made-up answer', async () => {
    const { f, api, c } = await mount();
    vi.spyOn(api, 'askSourced').mockResolvedValue(ANSWER as any);
    c.setMode('sourced'); c.tab.set('ask'); c.q = 'الصمام المترالي؟';
    await c.ask();
    vi.spyOn(api, 'simplifySourced').mockResolvedValue({ ...ANSWER, id: 0, abstained: true, sentences: [], sources: [], terms: [] } as any);
    await c.simplifyMore(c.msgs()[1]); f.detectChanges();
    expect(c.err()).toContain('سيبتها زي ما هي');
    expect(c.msgs().length).toBe(2);
  });
});
