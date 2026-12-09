import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ApiError } from '../api';
import { T } from '../i18n';

interface Row { id: number; lecture_id: number; question: string; answer: string; cites: number[]; reviewed: boolean; flagged: boolean; hits: number; up: number; down: number }
interface Shared { id: number; question: string; answer: string; faculties: string[]; license: string; attribution: string; source_url: string; status: string }
const LICENSES = ['CC0-1.0', 'PD', 'CC-BY-4.0', 'CC-BY-3.0', 'CC-BY-SA-4.0', 'CC-BY-SA-3.0'];

@Component({
  selector: 'qa-review-page',
  imports: [FormsModule, RouterLink, T],
  styles: ['.row{display:grid;gap:.4rem;padding:.7rem 0;border-bottom:1px solid var(--line,#ddd)} textarea{width:100%;min-height:4rem} .acts{display:flex;gap:.4rem;flex-wrap:wrap;align-items:center} .acts input,.acts select{width:auto;min-width:0;max-width:100%}'],
  template: `
  <p><a routerLink="/الإدارة" class="btn ghost small">{{ 'رجوع' | t:'Back' }}</a></p>
  <h1>{{ 'مراجعة الأجوبة' | t:'Answer review' }}</h1>
  <p class="small muted">{{ 'هنا بس الأجوبة على محاضرات الأدمن نفسه (مصادر مفتوحة الترخيص). محاضرات وأسئلة الطلبة مش بتظهر هنا ومش بتتشارك.' | t:'Only answers on lectures owned by an admin (open-licence sources) appear here. Students lectures and questions are never shown or shared.' }}</p>
  <p class="small"><a class="btn ghost small" id="export-qa" href="/api/admin/export/qa.jsonl" download>{{ 'تصدير الأسئلة والأجوبة المنشورة (JSONL) لتدريب موديل محلي' | t:'Export published Q&A (JSONL) for local model training' }}</a> <span class="muted">{{ 'بس المنشور المراجَع بترخيص ومصدر. من غير أي بيانات طلبة.' | t:'Published, reviewed, licensed items only. No student data.' }}</span></p>
  @if (own(); as o) { <div class="note" id="ownshare">{{ 'اتجاوب من نظامنا من غير ذكاء اصطناعي:' | t:'Answered by our own stored answers (no AI):' }} <b>{{ o.own }}</b> · {{ 'من الموديل:' | t:'by the model:' }} <b>{{ o.model }}</b> · <b dir="ltr">{{ (o.share * 100).toFixed(0) }}%</b></div> }
  @if (msg()) { <div class="note" role="status">{{ msg() }}</div> } @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
  <section class="card"><h2>{{ 'الطابور' | t:'Queue' }}</h2>
    @for (r of rows(); track r.id) {
      <div class="row" [attr.data-qa]="r.id">
        <div><b>{{ r.question }}</b> @if (r.flagged) { <span class="pill warn">{{ 'متعلّم غلط' | t:'Flagged' }}</span> } @if (r.reviewed) { <span class="pill ok">{{ 'مراجَع' | t:'Reviewed' }}</span> }
          <span class="small muted"> 👍{{ r.up }} 👎{{ r.down }} · {{ r.hits }} {{ 'مرة اتقدّم' | t:'served' }}</span></div>
        <textarea [(ngModel)]="edit[r.id]" [attr.data-edit]="r.id" aria-label="answer"></textarea>
        <div class="acts">
          <button class="btn small teal" [attr.data-review]="r.id" (click)="review(r)">{{ 'اعتماد (مع التعديل)' | t:'Approve (with edit)' }}</button>
          <button class="btn small ghost" [attr.data-reject]="r.id" (click)="reject(r)">{{ 'مسح' | t:'Remove' }}</button>
        </div>
        @if (r.reviewed) { <div class="acts">
          <input [(ngModel)]="pf[r.id].faculties" placeholder="dentistry,pharmacy أو *" dir="ltr" [attr.data-pfac]="r.id">
          <select [(ngModel)]="pf[r.id].license" [attr.data-plic]="r.id">@for (l of lics; track l) { <option [value]="l">{{ l }}</option> }</select>
          <input [(ngModel)]="pf[r.id].source_url" placeholder="https://source" dir="ltr" [attr.data-psrc]="r.id">
          <input [(ngModel)]="pf[r.id].attribution" placeholder="credit line" [attr.data-pat]="r.id">
          <button class="btn small ghost" [attr.data-promote]="r.id" (click)="promote(r)">{{ 'حفظ كمسودة في المكتبة المشتركة' | t:'Save as draft in the shared library' }}</button></div> }
      </div>
    } @empty { <p class="muted">{{ 'مفيش أجوبة محفوظة على محاضرات أدمن لسه.' | t:'No stored answers on admin lectures yet.' }}</p> }
  </section>
  <section class="card" style="margin-top:1rem"><h2>{{ 'المكتبة المشتركة (أجوبة)' | t:'Shared library (answers)' }}</h2>
    @for (a of shared(); track a.id) {
      <div class="row" [attr.data-shared]="a.id"><b>{{ a.question }}</b><div>{{ a.answer }}</div>
        <div class="small muted" dir="ltr">{{ a.license }} · {{ a.attribution }} · {{ a.faculties.join(',') }}</div>
        <div class="acts"><span class="pill" [class.ok]="a.status === 'published'">{{ a.status }}</span>
          @if (a.status !== 'published') { <button class="btn small teal" [attr.data-publish]="a.id" (click)="setStatus(a, 'publish')">{{ 'نشر' | t:'Publish' }}</button> }
          @else { <button class="btn small ghost" (click)="setStatus(a, 'retire')">{{ 'سحب' | t:'Retire' }}</button> }</div></div>
    } @empty { <p class="muted">{{ 'فاضية.' | t:'Empty.' }}</p> }
  </section>`,
})
export class QaReviewPage implements OnInit {
  private api = inject(Api);
  rows = signal<Row[]>([]); shared = signal<Shared[]>([]); own = signal<{ own: number; model: number; share: number } | null>(null);
  msg = signal(''); err = signal(''); edit: Record<number, string> = {}; lics = LICENSES;
  pf: Record<number, { faculties: string; license: string; source_url: string; attribution: string }> = {};
  async ngOnInit() { await this.load(); }
  async load() {
    try {
      const [r, s, o] = await Promise.all([this.api.admin<Row[]>('GET', '/qa-review'), this.api.admin<Shared[]>('GET', '/shared-answers'), this.api.admin<{ own: number; model: number; share: number }>('GET', '/own-share')]);
      for (const x of r) { this.edit[x.id] ??= x.answer; this.pf[x.id] ??= { faculties: '*', license: 'CC-BY-4.0', source_url: '', attribution: '' }; }
      this.shared.set(s); this.own.set(o); this.rows.set(r);
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
  }
  private async run(path: string, body?: object, ok = 'تم.') { this.err.set(''); try { await this.api.admin('POST', path, body ?? {}); this.msg.set(ok); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); } }
  review(r: Row) { return this.run(`/qa-review/${r.id}/review`, { answer: this.edit[r.id] }, 'اتعتمدت.'); }
  reject(r: Row) { return this.run(`/qa-review/${r.id}/reject`, {}, 'اتمسحت.'); }
  promote(r: Row) { const f = this.pf[r.id]; return this.run(`/qa-review/${r.id}/promote`, { faculties: f.faculties.split(',').map(x => x.trim()).filter(Boolean), license: f.license, source_url: f.source_url, attribution: f.attribution }, 'اتحفظت كمسودة. محدش من الطلبة بيشوفها لحد ما تنشرها.'); }
  setStatus(a: Shared, action: string) { return this.run(`/shared-answers/${a.id}/${action}`, {}, 'تم.'); }
}

@Component({
  selector: 'shared-answers-page',
  imports: [T],   // no routerLink in this template: importing RouterLink here was dead weight and failed the build warning
  template: `
  <h1>{{ 'أسئلة وأجوبة مراجَعة' | t:'Reviewed questions and answers' }}</h1>
  <p class="small muted">{{ 'أجوبة راجعتها الإدارة من مصادر مفتوحة الترخيص، مع اسم المصدر والترخيص.' | t:'Answers reviewed by the admins from open-licence sources, with source and licence.' }}</p>
  @for (a of items(); track a.id) { <section class="card" style="margin-bottom:.8rem" [attr.data-sa]="a.id"><b>{{ a.question }}</b><p>{{ a.answer }}</p>
    <div class="small muted" dir="ltr">{{ a.license }} · {{ a.attribution }} · <a [href]="a.source_url" target="_blank" rel="noopener noreferrer">source</a></div></section> }
  @empty { <p class="muted">{{ 'مفيش أجوبة مراجَعة لكليتك لسه.' | t:'No reviewed answers for your faculty yet.' }}</p> }`,
})
export class SharedAnswersPage implements OnInit {
  private api = inject(Api);
  items = signal<{ id: number; question: string; answer: string; license: string; attribution: string; source_url: string }[]>([]);
  async ngOnInit() { this.items.set(await this.api.sharedAnswers()); }
}
