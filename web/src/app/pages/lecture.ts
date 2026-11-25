import { Component, inject, input, OnDestroy, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, ApiError, INTENT_LABEL, Detail, mb, Msg, Progress, Quiz, STATUS } from '../api';
import { MindMap } from './mindmap';

@Component({
  selector: 'lecture-page',
  imports: [FormsModule, RouterLink, MindMap],
  styles: [`
    .tabs{display:flex;gap:.4rem;flex-wrap:wrap;margin:1rem 0}
    .tab{border:1.5px solid var(--line);background:#fff;border-radius:99px;padding:.4rem 1rem;cursor:pointer;font-weight:600}
    .tab[aria-selected=true]{background:var(--ink);color:#fff;border-color:var(--ink)}
    .cite{display:inline-block;min-width:1.5rem;text-align:center;font-size:.72rem;font-weight:700;background:#d8e9f7;color:#245d8f;border-radius:6px;margin:0 .15rem;cursor:pointer;border:0}
    .weak{border-inline-start:4px solid var(--amber);padding-inline-start:.7rem}
    .crow{display:grid;gap:.25rem;padding:.8rem 0;border-top:1px solid var(--line)} .crow:first-of-type{border-top:0}
    .cname{font-weight:700;font-size:1.05rem}
    .cbtn{display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.3rem}
    .sec{padding:.9rem 0;border-top:1px solid var(--line)} .sec:first-child{border-top:0}
    .bub{padding:.7rem 1rem;border-radius:16px;max-width:88%;white-space:pre-wrap}
    .me{background:var(--ink);color:#fff;margin-inline-start:auto} .ai{background:#fff;border:1px solid var(--line)}
    .chat{display:grid;gap:.6rem;margin-bottom:1rem}
    .idea{display:flex;gap:.6rem;padding:.6rem 0}
    .idea i{flex:none;width:1.6rem;height:1.6rem;border-radius:50%;background:var(--amber);color:#fff;display:grid;place-items:center;font-style:normal;font-weight:700;font-size:.85rem}
    pre.seg{white-space:pre-wrap;background:#f1ead9;border-radius:12px;padding:.8rem;font-family:inherit;font-size:.92rem;max-height:340px;overflow:auto}
  `],
  template: `
  <a routerLink="/" class="small">← محاضراتك</a>
  @if (d(); as l) {
    <div class="row" style="margin-top:.4rem"><h1 class="grow" style="margin:0">{{ l.title }}</h1>
      <span class="pill" [class]="'pill ' + tone()">{{ label() }}</span></div>
    @if (busy()) { <div class="note pulse" role="status">بنجهّز المحاضرة في الخلفية. تقدر تقفل الصفحة وترجع، مش هتضيع.</div> }
    @if (l.error_ar) { <div class="err">{{ l.error_ar }}</div> }
    @if (l.status === 'needs_ai') { <div class="note">النص جاهز، لكن خدمة الذكاء الاصطناعي لسه مش متوصلة عند الإدارة. الملخص هيتعمل أول ما تتوصل.</div> }
    @if (l.status === 'awaiting_approval') { <div class="note">المعالجة دي كبيرة وبتستنى موافقة الإدارة.</div> }
    @if (l.pack; as p) {
      <div class="tabs" role="tablist">
        @for (t of tabs; track t.id) { <button class="tab" role="tab" [attr.aria-selected]="tab() === t.id" (click)="tab.set(t.id)">{{ t.name }}</button> }
      </div>
      <section class="card">
      @switch (tab()) {
        @case ('sum') { @for (s of p.summary; track $index) { <p [class.weak]="s.weak">{{ s.text }} @for (c of s.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p> } }
        @case ('exp') { @for (s of p.explanation; track $index) { <div class="sec" [class.weak]="s.weak"><h3>{{ s.title }}</h3><p style="margin:0">{{ s.text }} @for (c of s.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p></div> } }
        @case ('map') {
          <nb-map [data]="p.map" />
          @if (!illustrationsOn()) { <div class="note" role="status" style="margin-top:1rem"><b>رسومات توضيحية مولّدة:</b> مش متاحة دلوقتي. الخريطة اللي فوق مرسومة بالكود من محتوى المحاضرة ومش بديل عن رسم طبي حقيقي. رجّع للمراجع المعتمدة في أي شكل أو تشريح.</div> }
        }
        @case ('prog') {
          @if (nextHint(); as nx) { <div class="note" role="status"><b>الأنسب دلوقتي:</b> {{ nx.concept }} <span class="small muted">({{ reasonText(nx.reason) }} · مستوى {{ levelText(nx.level) }})</span> <button class="btn ghost small" (click)="startQuiz(nx.concept)">اختبرني فيه</button></div> }
          @if (prog(); as g) {
            <p>قيّمت نفسك إنك فاهم <b>{{ g.mastered }}</b> من {{ g.total }} مفهوم. ده تقييم ذاتي منك، مش قياس لمستواك. المفاهيم اللي محتاجة مراجعة بتظهر الأول.</p>
            <div class="bar" role="progressbar" aria-label="المفاهيم اللي فهمتها" [attr.aria-valuenow]="g.total ? 100 * g.mastered / g.total : 0" aria-valuemin="0" aria-valuemax="100" style="margin-bottom:1rem"><i [style.width.%]="g.total ? 100 * g.mastered / g.total : 0"></i></div>
            @for (i of g.items; track i.concept) {
              <div class="crow">
                <div class="cname">{{ i.concept }}</div>
                <div class="small muted">{{ i.due ? 'محتاجة مراجعة' : 'مؤجّلة' }} · مستوى {{ i.box }} من 4</div>
                <div class="cbtn"><button class="btn small teal" (click)="mark(i.concept, true)">أنا فاهمها</button>
                <button class="btn small ghost" (click)="mark(i.concept, false)">مش فاهمها</button>
                <button class="btn small" (click)="startQuiz(i.concept)" [disabled]="quizBusy()">اختبرني</button></div>
              </div>
            }
            @if (quizBusy()) { <div class="note pulse" role="status">بنجهّز سؤال من نص المحاضرة…</div> }
            @if (quizErr()) { <div class="err" role="alert">{{ quizErr() }}</div> }
            @if (quiz(); as z) {
              <div class="card" style="margin-top:1rem;border-color:var(--teal)">
                <h3>سؤال عن «{{ z.concept }}»</h3>
                <p>{{ z.question }}</p>
                <div style="display:grid;gap:.5rem">
                  @for (o of z.options; track $index) {
                    <button class="btn ghost" style="text-align:start;white-space:normal" [disabled]="!!result()" (click)="choose($index)"
                      [style.border-color]="result() && $index === result()!.answer_idx ? 'var(--ok)' : ''">{{ o }}</button>
                  }
                </div>
                @if (result(); as r) {
                  <p [style.color]="r.correct ? 'var(--ok)' : 'var(--bad)'"><b>{{ r.correct ? 'إجابتك صح.' : 'إجابتك غلط.' }}</b> {{ r.explanation }}
                    @for (c of r.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p>
                  <p class="small muted">السؤال اتولّد بالذكاء الاصطناعي من نص محاضرتك ومتراجع بفحص آلي بسيط، مش من دكتور. راجع مصدرك.</p>
                }
              </div>
            }
            <p class="small muted">التقييم الذاتي بيرتّب مراجعتك بس. مش اختبار ولا دليل إنك أتقنت المفهوم.</p>
          }
        }
        @case ('ask') {
          <div class="chat">
            @for (m of msgs(); track m.id) { <div class="bub" [class.me]="m.role === 'user'" [class.ai]="m.role !== 'user'">{{ m.content }}@if (m.intent && m.role !== 'user' && !m.abstained) { <span class="small muted"> · فهمت إنك عايز: {{ intentLabel(m.intent) }}</span> }
              @if (m.cites.length) { <div style="margin-top:.3rem">@for (c of m.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</div> } </div> }
            @if (asking()) { <div class="bub ai pulse">بيفكر…</div> }
          </div>
          @for (b of p.brainstorm; track $index) { <div class="idea"><i>؟</i><button class="btn ghost small" (click)="q = b">{{ b }}</button></div> }
          <form class="row" (ngSubmit)="ask()"><input class="grow" name="q" [(ngModel)]="q" placeholder="اسأل عن حاجة في المحاضرة" style="border:1.5px solid var(--line);border-radius:12px;padding:.65rem .8rem;min-height:46px;background:#fff">
            <button class="btn teal" [disabled]="asking() || q.trim().length < 2">اسأل</button></form>
          @if (err()) { <div class="err">{{ err() }}</div> }
          <p class="small muted">الإجابات من نص المحاضرة بس. لو الإجابة مش موجودة فيها هنقولك كده.</p>
        }
      }
      </section>
      @if (shown()) { <section class="card" style="margin-top:1rem"><h3>المقطع {{ shown() }} من المحاضرة</h3><pre class="seg">{{ shownText() }}</pre></section> }
    }
    <p class="small muted" style="margin-top:1rem">{{ mbv(l.bytes) }} من مساحتك. <button class="btn ghost small" (click)="del()">مسح المحاضرة</button></p>
  } @else { <p class="muted pulse">بنحمّل…</p> }`,
})
export class LecturePage implements OnInit, OnDestroy {
  id = input.required<string>();
  private api = inject(Api); private router = inject(Router);
  d = signal<Detail | null>(null); msgs = signal<Msg[]>([]); tab = signal('sum'); asking = signal(false); err = signal(''); shown = signal(0);
  q = ''; mbv = mb; private t: any;
  tabs = [{ id: 'sum', name: 'الملخص' }, { id: 'exp', name: 'الشرح' }, { id: 'map', name: 'خريطة المحتوى' }, { id: 'ask', name: 'اسأل وفكّر' }, { id: 'prog', name: 'راجع تقدمك' }];
  busy() { return STATUS[this.d()?.status ?? '']?.busy ?? false; }
  label() { return STATUS[this.d()?.status ?? '']?.label ?? ''; }
  tone() { return STATUS[this.d()?.status ?? '']?.tone ?? ''; }
  shownText() {
    const t = this.d()?.transcript ?? ''; const parts = t.split(/\n{2,}/);
    return parts[this.shown() - 1] ?? 'المقطع مش متاح.';
  }
  prog = signal<Progress | null>(null);
  quiz = signal<Quiz | null>(null); result = signal<{ correct: boolean; answer_idx: number; explanation: string; cites: number[] } | null>(null);
  quizBusy = signal(false); quizErr = signal('');
  async startQuiz(c: string) {
    this.quizBusy.set(true); this.quizErr.set(''); this.result.set(null); this.quiz.set(null);
    try { this.quiz.set(await this.api.quiz(+this.id(), c)); } catch (e) { this.quizErr.set(e instanceof ApiError ? e.message : 'حصل خطأ'); }
    this.quizBusy.set(false);
  }
  async choose(i: number) {
    const q = this.quiz(); if (!q) return;
    try { this.result.set(await this.api.answerQuiz(q.id, i)); this.prog.set(await this.api.progress(+this.id())); await this.refreshNext(); } catch (e) { this.quizErr.set(e instanceof ApiError ? e.message : 'حصل خطأ'); }
  }
  illustrationsOn() { return !!this.api.me()?.capabilities?.illustrations; }
  intentLabel(i: string) { return INTENT_LABEL[i] ?? i; }
  nextHint = signal<{ concept: string; reason: string; level: string } | null>(null);
  reasonText(r: string) { return ({ never_seen: 'لسه ما بدأتش فيه', missed_recently: 'غلطت فيه قريب', due_for_review: 'جه ميعاد مراجعته', all_caught_up: 'كل حاجة متراجعة' } as Record<string, string>)[r] ?? r; }
  levelText(l: string) { return ({ foundation: 'أساسي', application: 'تطبيق', challenge: 'تحدي' } as Record<string, string>)[l] ?? l; }
  async mark(c: string, ok: boolean) { this.prog.set(await this.api.mark(+this.id(), c, ok)); await this.refreshNext(); }
  async refreshNext() { try { this.nextHint.set((await this.api.next(+this.id())).next); } catch { this.nextHint.set(null); } }
  seg(n: number) { this.shown.set(n); }
  async ngOnInit() { await this.load(); this.poll(); }
  ngOnDestroy() { clearTimeout(this.t); }
  private poll() { this.t = setTimeout(async () => { if (this.busy()) await this.load(); this.poll(); }, 3000); }
  async load() { try { const x = await this.api.lecture(+this.id()); this.d.set(x); this.msgs.set(x.chat); if (x.pack) { this.prog.set(await this.api.progress(+this.id())); await this.refreshNext(); } } catch { this.router.navigate(['/']); } }
  async ask() {
    const text = this.q.trim(); this.q = ''; this.err.set(''); this.asking.set(true);
    this.msgs.update(m => [...m, { id: -Date.now(), role: 'user', content: text, cites: [], abstained: false }]);
    try {
      const a = await this.api.ask(+this.id(), text); this.msgs.update(m => [...m, { ...a, role: 'assistant' }]);
      if (a.action === 'quiz' && a.concept) { this.tab.set('prog'); this.asking.set(false); await this.startQuiz(a.concept); return; }
    }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصل خطأ'); }
    this.asking.set(false);
  }
  async del() { if (confirm('مسح المحاضرة نهائيًا؟')) { await this.api.remove(+this.id()); this.router.navigate(['/']); } }
}
