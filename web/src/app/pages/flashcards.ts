import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ApiError, FlashCard } from '../api';
import { T } from '../i18n';

/** Flashcards with spaced repetition (SM-2 on the server). Review one due card at a time: show the question, reveal, grade. */
@Component({
  selector: 'flashcards-page',
  imports: [FormsModule, T],
  styles: [`
    .big{font-size:1.25rem;padding:1.2rem;border:1.5px solid var(--line);border-radius:14px;background:var(--card);min-height:7rem;white-space:pre-wrap;overflow-wrap:anywhere}
    .grades{display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.7rem}
    .grades button{min-height:44px;flex:1 1 6rem}
    input,textarea{border:1.5px solid var(--line);border-radius:10px;padding:.5rem;width:100%;box-sizing:border-box}
    .row{display:flex;gap:.5rem;align-items:center;padding:.5rem 0;border-top:1px solid var(--line)}
    .row span{flex:1;overflow-wrap:anywhere}
  `],
  template: `
  <h1>{{ 'بطاقات المراجعة' | t:'Flashcards' }}</h1>
  @if (stats(); as s) { <p id="stats" class="muted">{{ 'المستحق دلوقتي' | t:'Due now' }}: <b id="due-n">{{ s.due }}</b> · {{ 'الإجمالي' | t:'Total' }}: {{ s.total }} · {{ 'اتراجع النهارده' | t:'Reviewed today' }}: {{ s.reviewed_today }}</p> }
  @if (err()) { <p role="alert" id="err" style="color:var(--bad,#a40)">{{ err() }}</p> }
  <section class="card" id="review">
    @if (cur(); as c) {
      <div class="big" dir="auto" id="front">{{ c.front }}</div>
      @if (shown()) {
        <div class="big" dir="auto" id="back" style="margin-top:.6rem">{{ c.back }}</div>
        <div class="grades">
          <button class="btn ghost" (click)="grade(0)">{{ 'نسيت' | t:'Again' }}</button>
          <button class="btn ghost" (click)="grade(1)">{{ 'صعبة' | t:'Hard' }}</button>
          <button class="btn teal" (click)="grade(2)">{{ 'كويس' | t:'Good' }}</button>
          <button class="btn ghost" (click)="grade(3)">{{ 'سهلة' | t:'Easy' }}</button>
        </div>
      } @else { <button class="btn teal" id="reveal" style="margin-top:.7rem" (click)="shown.set(true)">{{ 'اظهر الإجابة' | t:'Show answer' }}</button> }
    } @else { <p class="muted" id="none-due">{{ 'مفيش بطاقات مستحقة دلوقتي.' | t:'No cards due right now.' }}</p> }
  </section>
  <section class="card" style="margin-top:1rem" id="add"><h2>{{ 'بطاقة جديدة' | t:'New card' }}</h2>
    <label for="cf">{{ 'السؤال' | t:'Question' }}</label><textarea id="cf" rows="2" dir="auto" maxlength="500" [(ngModel)]="front"></textarea>
    <label for="cb">{{ 'الإجابة' | t:'Answer' }}</label><textarea id="cb" rows="2" dir="auto" maxlength="1000" [(ngModel)]="back"></textarea>
    <button class="btn teal" id="addbtn" style="margin-top:.6rem" (click)="add()">{{ 'ضيف' | t:'Add' }}</button>
  </section>
  <section class="card" style="margin-top:1rem" id="gen"><h2>{{ 'بطاقات بالذكاء الاصطناعي' | t:'AI cards' }}</h2>
    <label for="gl">{{ 'المحاضرة' | t:'Lecture' }}</label>
    <select id="gl" [(ngModel)]="genLecture">@for (l of lectures(); track l.id) { <option [ngValue]="l.id">{{ l.title }}</option> }</select>
    <label for="gc">{{ 'المفهوم' | t:'Concept' }}</label><input id="gc" dir="auto" maxlength="120" [(ngModel)]="genConcept">
    <button class="btn teal" id="genbtn" style="margin-top:.6rem" [disabled]="busy()" [attr.aria-busy]="busy() ? 'true' : null" (click)="generate()">{{ busy() ? ('بنجهّز البطاقات…' | t:'Preparing the cards…') : ('اعمل بطاقات (لحد 3)' | t:'Generate (up to 3)') }}</button>
    @if (genErr()) { <p id="generr" role="alert" style="color:var(--bad,#a40)">{{ genErr() }}</p> }
    @if (genMsg()) { <p id="genmsg" role="status">{{ genMsg() }}</p> }
  </section>
  <section class="card" style="margin-top:1rem"><h2>{{ 'كل البطاقات' | t:'All cards' }}</h2>
    @for (c of all(); track c.id) { <div class="row"><span dir="auto">{{ c.front }}</span><button class="btn ghost small" (click)="remove(c)">{{ 'امسح' | t:'Delete' }}</button></div> }
    @empty { <p class="muted">{{ 'لسه مفيش بطاقات.' | t:'No cards yet.' }}</p> }
  </section>`,
})
export class FlashcardsPage implements OnInit {
  private api = inject(Api);
  stats = signal<{ total: number; due: number; reviewed_today: number } | null>(null);
  queue = signal<FlashCard[]>([]); all = signal<FlashCard[]>([]); shown = signal(false); err = signal('');
  front = ''; back = ''; genLecture: number | null = null; genConcept = '';
  lectures = signal<{ id: number; title: string }[]>([]); busy = signal(false); genMsg = signal(''); genErr = signal('');
  cur() { return this.queue()[0] ?? null; }
  async ngOnInit() {
    await this.load();
    try { const ls = (await this.api.lectures()).filter(l => l.status === 'ready'); this.genLecture = ls[0]?.id ?? null; this.lectures.set(ls); } catch { /* optional section */ }
  }
  /** The message belongs next to the button that was pressed. It used to land at the top of the page, off screen, so a click with an
   *  empty concept looked like nothing happened at all. */
  async generate() {
    this.err.set(''); this.genMsg.set(''); this.genErr.set('');
    const concept = this.genConcept.trim();
    if (this.genLecture == null) { this.genErr.set('اختار المحاضرة الأول.'); return; }
    // An empty concept is a real request: cards for the whole lecture. Only the error text changes.
    this.genErr.set('');
    this.busy.set(true);
    try { const r = await this.api.genCards(this.genLecture, concept); const tail = r.note ? ' ' + r.note : (r.anchor_kind && r.anchor_kind !== 'concept' && r.anchor ? ` البطاقات على الموضوع «${r.anchor}».` : ''); this.genMsg.set((r.saved ? `اتضافت ${r.saved} بطاقة.` : 'البطاقات دي موجودة قبل كده.') + tail); await this.load(); }
    catch (e) { this.genErr.set(e instanceof ApiError ? e.message : 'مقدرناش نعمل البطاقات. جرّب تاني.'); }
    finally { this.busy.set(false); }
  }
  async load() {
    try { const [q, a, s] = await Promise.all([this.api.dueCards(), this.api.cards(), this.api.cardStats()]); this.queue.set(q); this.all.set(a); this.stats.set(s); this.shown.set(false); }
    catch { this.err.set('الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
  }
  async add() {
    this.err.set('');
    if (!this.front.trim() || !this.back.trim()) { this.err.set('اكتب السؤال والإجابة.'); return; }
    try { await this.api.addCard(this.front.trim(), this.back.trim()); this.front = ''; this.back = ''; await this.load(); }
    catch (e) { this.err.set(e instanceof ApiError && e.code === 'too_many_cards' ? 'وصلت للحد الأقصى من البطاقات. امسح بطاقات مش محتاجها وجرّب تاني.' : 'مقدرناش نضيف البطاقة. جرّب تاني.'); }
  }
  async grade(g: number) {
    const c = this.cur(); if (!c) return; this.err.set('');
    try { await this.api.reviewCard(c.id, g); await this.load(); } catch { this.err.set('مقدرناش نسجل التقييم. جرب تاني.'); }
  }
  async remove(c: FlashCard) { try { await this.api.deleteCard(c.id); await this.load(); } catch { this.err.set('مقدرناش نمسح البطاقة. جرّب تاني.'); } }
}
