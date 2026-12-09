import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ApiError, PlanList } from '../api';
import { T } from '../i18n';

/** Study planner: exam date per subject, an automatic plan (rule-based, no AI) that the student can regenerate, and manual tasks. */
@Component({
  selector: 'plan-page',
  imports: [FormsModule, T],
  styles: [`.task{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap;padding:.5rem 0;border-top:1px solid var(--line)}
    .task>span{flex:1 1 12rem;min-width:0;overflow-wrap:anywhere}.task input[type=checkbox]{width:1.4rem;height:1.4rem;flex:0 0 auto}
    .task input[type=date]{flex:0 1 11rem;width:auto}.task button{flex:0 0 auto}.addrow{display:flex;flex-direction:column;gap:.5rem;align-items:stretch;border-top:1px solid var(--line);padding-top:.7rem;margin-top:.5rem}
    .od{color:var(--bad);font-weight:700}.done>span{text-decoration:line-through;opacity:.6}
    input[type=date],input[type=text]{border:1px solid var(--line);border-radius:var(--r-ctl);background:var(--card);color:var(--ink);
      font:inherit;font-size:var(--fs-2);padding:.45rem .6rem;min-height:44px}
    input[type=text]:focus-visible,input[type=date]:focus-visible{outline:2px solid var(--focus,var(--teal2));outline-offset:2px}
    .task{padding:.6rem 0}
    .task small{font-size:var(--fs-1)}
    h2 .small{font-weight:500}`],
  template: `
  <h1>{{ 'خطة المذاكرة' | t:'Study plan' }}</h1>
  @if (err()) { <p role="alert" id="err">{{ err() }}</p> }
  <section class="card" id="exams"><h2>{{ 'مواعيد الامتحانات' | t:'Exam dates' }}</h2>
    @for (s of subjects(); track s.id) { <div class="task"><span>{{ s.name }}</span>
      <button type="button" class="btn ghost small" (click)="pick(ep)" [attr.aria-label]="s.name">{{ examOf(s.id) ? fmtDate(examOf(s.id)) : ('اختار تاريخ' | t:'Pick a date') }}</button>
      <input #ep type="date" [ngModel]="examOf(s.id)" (ngModelChange)="setExam(s.id, $event)" [name]="'e' + s.id" style="position:absolute;width:1px;height:1px;opacity:0;pointer-events:none"></div> }
    @empty { <p class="muted">{{ 'ضيف مادة الأول.' | t:'Add a subject first.' }}</p> }
    <button class="btn teal" id="gen" style="margin-top:.6rem" (click)="generate()">{{ 'اعمل / حدّث الخطة' | t:'Build / update plan' }}</button>
    <p class="small muted">{{ 'الخطة بتتبني من مواعيد الامتحانات ونقاط ضعفك، والمهام اللي خلّصتها أو كتبتها بنفسك بتفضل زي ما هي.' | t:'Built from your exam dates and weak points. Finished and self-written tasks are kept.' }}</p>
    @if (msg()) { <p id="msg" role="status">{{ msg() }}</p> }
  </section>
  @if (p(); as v) {
    <section class="card" style="margin-top:1rem" id="tasks"><h2>{{ 'المهام' | t:'Tasks' }} <span class="small muted">({{ v.done }}/{{ v.total }})</span>
      @if (v.overdue) { <span class="od" id="overdue">· {{ 'متأخرة' | t:'Overdue' }}: {{ v.overdue }}</span> }</h2>
      @for (t of v.tasks; track t.id) {
        <div class="task" [class.done]="t.done"><input type="checkbox" [checked]="t.done" [attr.aria-label]="t.title" (change)="toggle(t.id, !t.done)">
          <span dir="auto">{{ t.title }} <small class="muted">· {{ fmtDate(t.due_date) }} · {{ t.minutes }} {{ 'د' | t:'min' }}</small>
            @if (t.overdue) { <b class="od"> {{ 'متأخرة' | t:'Overdue' }}</b> } @if (t.today && !t.done) { <b> · {{ 'النهارده' | t:'Today' }}</b> }</span>
          <button class="btn ghost small" (click)="remove(t.id)">{{ 'امسح' | t:'Delete' }}</button></div>
      } @empty { <p class="muted">{{ 'مفيش مهام لسه.' | t:'No tasks yet.' }}</p> }
      <div class="addrow"><input type="text" id="nt" dir="auto" maxlength="160" [placeholder]="'مهمة جديدة'" [(ngModel)]="title" name="nt"><button type="button" class="btn ghost small" id="ndb" (click)="pick(dp)">{{ due ? fmtDate(due) : ('اختار تاريخ' | t:'Pick a date') }}</button>
        <input #dp type="date" id="nd" [(ngModel)]="due" name="nd" style="position:absolute;width:1px;height:1px;opacity:0;pointer-events:none">
        <button class="btn teal small" id="addt" (click)="add()">{{ 'ضيف' | t:'Add' }}</button></div>
    </section>
  }`,
})
export class PlanPage implements OnInit {
  private api = inject(Api);
  subjects = signal<{ id: number; name: string }[]>([]); exams = signal<Record<number, string>>({}); p = signal<PlanList | null>(null); err = signal(''); msg = signal('');
  title = ''; due = '';
  examOf(id: number) { return this.exams()[id] ?? ''; }
  /** The native picker is still what opens, but the field itself is hidden: the student reads «8 ديسمبر 2026», never mm/dd/yyyy. */
  pick(el: HTMLInputElement) {
    const any = el as HTMLInputElement & { showPicker?: () => void };
    if (typeof any.showPicker === 'function') { try { any.showPicker(); return; } catch { /* not allowed without a gesture: fall through */ } }
    el.focus(); el.click();
  }
  async ngOnInit() { await this.load(); }
  /** The native date picker follows the phone's own locale (mm/dd/yyyy on an en-US phone), so the day the student actually picked
   *  is spelled out next to it in Latin digits with the month named. */
  fmtDate(d: string) {
    if (!d) return '';
    const p = d.split('-').map(Number);
    if (p.length !== 3 || !p[0] || !p[1] || !p[2]) return d;
    try { return new Intl.DateTimeFormat('ar-EG-u-nu-latn', { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(Date.UTC(p[0], p[1] - 1, p[2]))); } catch { return d; }
  }
  async load() {
    try { const [s, e, p] = await Promise.all([this.api.subjects(), this.api.planExams(), this.api.planTasks()]);
      this.exams.set(Object.fromEntries(e.map(x => [x.subject_id, x.exam_date]))); this.subjects.set(s); this.p.set(p); if (!this.due) this.due = p.today; }
    catch { this.err.set('مقدرناش نحمّل الخطة. جرّب تاني.'); }
  }
  async setExam(id: number, d: string) {
    this.err.set(''); if (!d) return;
    try { await this.api.setExam(id, d); this.exams.update(m => ({ ...m, [id]: d })); }
    catch (e) { this.err.set(e instanceof ApiError && e.code === 'exam_in_past' ? 'الموعد ده عدّى. اختار تاريخ بعد النهارده.' : 'مقدرناش نحفظ الموعد. جرّب تاني.'); }
  }
  async generate() {
    this.err.set(''); this.msg.set('');
    try { const r = await this.api.planGenerate(); this.msg.set(r.created ? `اتعملت ${r.created} مهمة.` : 'حدد موعد امتحان لمادة واحدة على الأقل.'); await this.load(); }
    catch { this.err.set('مقدرناش نعمل الخطة. جرّب تاني.'); }
  }
  async toggle(id: number, done: boolean) { try { await this.api.markTask(id, done); await this.load(); } catch { this.err.set('مقدرناش نحدّث المهمة. جرّب تاني.'); } }
  async remove(id: number) { try { await this.api.deleteTask(id); await this.load(); } catch { this.err.set('مقدرناش نمسح المهمة. جرّب تاني.'); } }
  async add() {
    this.err.set(''); if (!this.title.trim() || !this.due) { this.err.set('اكتب المهمة واختار التاريخ.'); return; }
    try { await this.api.addTask(this.title.trim(), this.due); this.title = ''; await this.load(); } catch { this.err.set('مقدرناش نضيف المهمة. جرّب تاني.'); }
  }
}

