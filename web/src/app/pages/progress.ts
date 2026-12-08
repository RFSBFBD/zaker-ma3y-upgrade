import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, ProgressOverview } from '../api';
import { T } from '../i18n';

/** Study streak, exam readiness per subject, weak/strong concepts and the last 14 days. Numbers come from the server; no AI. */
@Component({
  selector: 'progress-page',
  imports: [RouterLink, T],
  styles: [`.bar{height:var(--sp-2);border-radius:var(--r-xs);background:var(--line);overflow:hidden}.bar>i{display:block;height:100%;background:var(--teal)}
    .days{display:flex;gap:3px;align-items:flex-end;height:60px}.days>i{flex:1;background:var(--teal);min-height:2px;border-radius:2px}`],
  template: `
  <h1>{{ 'تقدمي' | t:'My progress' }}</h1>
  @if (err()) { <p role="alert" id="err">{{ err() }}</p> }
  @if (o(); as v) {
    <section class="card" id="streak"><h2>{{ 'سلسلة المذاكرة' | t:'Study streak' }}</h2>
      <p><b id="streak-n">{{ v.streak.current }}</b> {{ 'يوم متتالي' | t:'days in a row' }} · {{ 'أطول سلسلة' | t:'Longest' }}: {{ v.streak.longest }}
      @if (!v.streak.active_today) { · <span class="muted">{{ 'لسه ما ذاكرتش النهارده.' | t:'No study yet today.' }}</span> }</p>
      @if (v.due_cards) { <a routerLink="/البطاقات" class="btn teal small">{{ 'عندك بطاقات مستحقة:' | t:'Cards due:' }} {{ v.due_cards }}</a> }
    </section>
    @for (s of v.subjects; track s.subject_id) {
      <section class="card subj" style="margin-top:1rem"><h2>{{ s.name }}</h2>
        @if (s.band === 'no_data') { <p class="muted">{{ 'مفيش محاضرات جاهزة في المادة دي لسه.' | t:'No ready lectures in this subject yet.' }}</p> }
        @else {
          <p>{{ 'جاهزية الامتحان' | t:'Exam readiness' }}: <b class="ready">{{ s.readiness }}%</b> ({{ band(s.band) }}) · {{ 'التغطية' | t:'Coverage' }}: {{ s.coverage }}%</p>
          <div class="bar" role="progressbar" [attr.aria-valuenow]="s.readiness" aria-valuemin="0" aria-valuemax="100"><i [style.width.%]="s.readiness"></i></div>
          <p class="small muted">{{ 'ده تقدير من إجاباتك مش توقع للدرجة.' | t:'An estimate from your answers, not a grade prediction.' }}</p>
          @if (s.weak.length) { <h3>{{ 'محتاج مراجعة' | t:'Needs review' }}</h3><ul class="weak">@for (w of s.weak; track $index) { <li><a [routerLink]="['/محاضرة', w.lecture_id]">{{ w.concept }}</a>@if (!w.seen) { <span class="muted"> · {{ 'لسه ما اتسألتش' | t:'not tried' }}</span> }</li> }</ul> }
          @if (s.strong.length) { <h3>{{ 'نقاط القوة' | t:'Strengths' }}</h3><ul class="strong">@for (w of s.strong; track $index) { <li>{{ w.concept }}</li> }</ul> }
        }
      </section>
    } @empty { <p class="muted">{{ 'ضيف مادة ومحاضرة عشان نبدأ نتابع تقدمك.' | t:'Add a subject and a lecture to start tracking.' }}</p> }
    <section class="card" style="margin-top:1rem"><h2>{{ 'آخر 14 يوم' | t:'Last 14 days' }}</h2>
      <div class="days" id="days" aria-hidden="true">@for (d of hist(); track d.date) { <i [style.height.%]="h(d)" [attr.title]="d.date + ': ' + (d.answered + d.cards)"></i> }</div>
      <table class="small" id="hist"><thead><tr><th>{{ 'اليوم' | t:'Day' }}</th><th>{{ 'أسئلة' | t:'Answered' }}</th><th>{{ 'صح' | t:'Correct' }}</th><th>{{ 'بطاقات' | t:'Cards' }}</th></tr></thead>
        <tbody>@for (d of recent(); track d.date) { <tr><td>{{ d.date }}</td><td>{{ d.answered }}</td><td>{{ d.correct }}</td><td>{{ d.cards }}</td></tr> }</tbody></table>
    </section>
  } @else if (!err()) { <p class="muted">…</p> }`,
})
export class ProgressPage implements OnInit {
  private api = inject(Api);
  o = signal<ProgressOverview | null>(null); hist = signal<{ date: string; answered: number; correct: number; cards: number }[]>([]); err = signal('');
  band(b: string) { return b === 'high' ? 'جاهز' : b === 'medium' ? 'متوسط' : 'محتاج شغل'; }
  h(d: { answered: number; cards: number }) { const m = Math.max(1, ...this.hist().map(x => x.answered + x.cards)); return Math.max(3, 100 * (d.answered + d.cards) / m); }
  recent() { return this.hist().filter(d => d.answered || d.cards).slice(0, 7); }
  async ngOnInit() {
    try { const [o, h] = await Promise.all([this.api.progressOverview(), this.api.progressHistory(14)]); this.hist.set([...h].reverse()); this.o.set(o); }
    catch { this.err.set('مقدرناش نحمّل التقدم.'); }
  }
}
