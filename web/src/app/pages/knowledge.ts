import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ApiError } from '../api';
import { T } from '../i18n';

interface Src { id: number; title: string; kind: string; licence: string; status: string; chunks: number; chars: number; faculties: string[]; language: string; url: string; year: number | null; publisher: string; authors: string; attribution: string; reviewed_at: string | null }
interface Chunk { n: number; heading: string; page: string; text: string }

/** The medical reference library. A source is a draft until an admin publishes it, and only published sources can be quoted. */
@Component({
  selector: 'knowledge-admin-page',
  imports: [FormsModule, RouterLink, T],
  styles: ['.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:.5rem} label{display:flex;flex-direction:column;gap:.2rem;font-size:.85rem} textarea{width:100%;min-height:9rem} .row{display:grid;gap:.4rem;padding:.7rem 0;border-bottom:1px solid var(--line,#ddd)} .acts{display:flex;gap:.4rem;flex-wrap:wrap;align-items:center}'],
  template: `
  <p><a routerLink="/الإدارة" class="btn ghost small">{{ 'رجوع' | t:'Back' }}</a></p>
  <h1>{{ 'المكتبة الطبية' | t:'Medical library' }}</h1>
  <p class="small muted">{{ 'كل مصدر بيتسجل مسودة، ومحدش بيتجاوب منه لحد ما تنشره. المصدر لازم يكون ليه ترخيص يسمح بالاستخدام التجاري وسطر إسناد. المصادر اللي ترخيصها NC أو ND بترفض.' | t:'Every source starts as a draft and nothing is answered from it until you publish it. A source needs a licence that allows commercial use and a credit line. NC and ND licences are refused.' }}</p>
  @if (msg()) { <div class="note" role="status">{{ msg() }}</div> }
  @if (err()) { <div class="err" role="alert">{{ err() }}</div> }

  <section class="card">
    <h2>{{ 'إضافة مصدر' | t:'Add a source' }}</h2>
    <div class="grid">
      <label>{{ 'العنوان' | t:'Title' }}<input [(ngModel)]="f.title" name="title" data-f="title" dir="auto"></label>
      <label>{{ 'المؤلفون' | t:'Authors' }}<input [(ngModel)]="f.authors" name="authors" data-f="authors" dir="auto"></label>
      <label>{{ 'الناشر' | t:'Publisher' }}<input [(ngModel)]="f.publisher" name="publisher" data-f="publisher" dir="auto"></label>
      <label>{{ 'السنة' | t:'Year' }}<input type="number" [(ngModel)]="f.year" name="year" data-f="year"></label>
      <label>{{ 'الترخيص' | t:'Licence' }}<select [(ngModel)]="f.licence" name="licence" data-f="licence">@for (l of licenceKeys(); track l) { <option [value]="l">{{ licences()[l] }}</option> }</select></label>
      <label>{{ 'اللغة' | t:'Language' }}<select [(ngModel)]="f.language" name="language" data-f="language"><option value="ar">العربية</option><option value="en">English</option></select></label>
      <label>{{ 'النوع' | t:'Kind' }}<select [(ngModel)]="f.kind" name="kind" data-f="kind">@for (k of kinds; track k) { <option [value]="k">{{ kindLabel(k) }}</option> }</select></label>
      <label>{{ 'الكليات (فاصلة، أو * للكل)' | t:'Faculties (comma, or * for all)' }}<input [(ngModel)]="f.faculties" name="faculties" data-f="faculties" dir="ltr"></label>
    </div>
    <label style="margin-top:.5rem">{{ 'لينك https للمصدر' | t:'https link to the source' }}<input [(ngModel)]="f.url" name="url" data-f="url" dir="ltr" placeholder="https://"></label>
    <label style="margin-top:.5rem">{{ 'سطر الإسناد' | t:'Credit line' }}<input [(ngModel)]="f.attribution" name="attribution" data-f="attribution" dir="auto"></label>
    <label style="margin-top:.5rem">{{ 'النص' | t:'Text' }}<textarea [(ngModel)]="f.text" name="text" data-f="text" dir="auto" [placeholder]="'# فصل\\n## عنوان فرعي\\n[ص 12]\\nالنص…'"></textarea></label>
    <div class="acts" style="margin-top:.5rem">
      <button class="btn teal small" data-add [disabled]="busy()" (click)="add()">{{ busy() ? ('بيتحفظ…' | t:'Saving…') : ('حفظ كمسودة' | t:'Save as draft') }}</button>
      <span class="small muted">{{ 'الحد الأدنى 200 حرف. النص بيتقسم لمقاطع تلقائيًا.' | t:'At least 200 characters. The text is split into chunks automatically.' }}</span>
    </div>
  </section>

  <section class="card" style="margin-top:1rem">
    <h2>{{ 'المصادر' | t:'Sources' }}</h2>
    @if (rows().length > per) { <div class="acts" style="margin:.2rem 0 .4rem">
      <button class="btn small ghost" data-page-prev [disabled]="page() === 0" (click)="prevPage()">{{ 'السابق' | t:'Previous' }}</button>
      <span class="small muted" data-page-info>{{ 'صفحة' | t:'Page' }} {{ page() + 1 }} / {{ pages() }} · {{ rows().length }} {{ 'مصدر' | t:'sources' }}</span>
      <button class="btn small ghost" data-page-next [disabled]="page() + 1 >= pages()" (click)="nextPage()">{{ 'التالي' | t:'Next' }}</button>
    </div> }
    @for (s of paged(); track s.id) {
      <div class="row" [attr.data-src]="s.id">
        <div><b dir="auto" style="unicode-bidi:isolate">{{ s.title }}</b> <span class="pill" [class.ok]="s.status === 'published'" [attr.data-status]="s.id">{{ statusLabel(s.status) }}</span></div>
        <div class="small muted"><bdi dir="ltr" style="white-space:nowrap">{{ s.licence }}</bdi> · {{ s.chunks }} {{ 'مقطع' | t:'chunks' }} · {{ s.chars }} {{ 'حرف' | t:'chars' }} · <bdi dir="ltr">{{ s.faculties.join(',') }}</bdi></div>
        <div class="small muted" dir="auto" style="unicode-bidi:isolate">{{ s.attribution }}</div>
        <div class="acts">
          @if (s.status !== 'published') { <button class="btn small teal" [attr.data-publish]="s.id" (click)="act(s, 'publish')">{{ 'نشر' | t:'Publish' }}</button> }
          @if (s.status !== 'retired') { <button class="btn small ghost" [attr.data-retire]="s.id" (click)="act(s, 'retire')">{{ 'سحب' | t:'Retire' }}</button> }
          <button class="btn small ghost" [attr.data-preview]="s.id" (click)="preview(s)">{{ 'معاينة المقاطع' | t:'Preview chunks' }}</button>
          @if (s.url) { <a class="small" [href]="s.url" target="_blank" rel="noopener noreferrer" dir="ltr">{{ 'المصدر' | t:'Source' }}</a> }
        </div>
        @if (open() === s.id) { <div class="small" [attr.data-chunks]="s.id">@for (c of chunks(); track c.n) { <div style="margin:.25rem 0"><bdi dir="ltr"><b>#{{ c.n }}</b></bdi>&nbsp;<span class="muted">{{ c.heading }}</span>@if (c.page) { <span class="muted">&nbsp;·&nbsp;{{ 'ص' | t:'p.' }} {{ c.page }}</span> } <div dir="auto">{{ c.text }}</div></div> } @empty { <span class="muted">{{ 'مفيش مقاطع.' | t:'No chunks.' }}</span> }</div> }
      </div>
    } @empty { <p class="muted">{{ 'المكتبة فاضية.' | t:'The library is empty.' }}</p> }
  </section>`,
})
export class KnowledgeAdminPage implements OnInit {
  private api = inject(Api);
  rows = signal<Src[]>([]); licences = signal<Record<string, string>>({}); msg = signal(''); err = signal('');
  busy = signal(false); open = signal(0); chunks = signal<Chunk[]>([]); page = signal(0); per = 10;
  pages() { return Math.max(1, Math.ceil(this.rows().length / this.per)); }
  paged() { const p = Math.min(this.page(), this.pages() - 1); return this.rows().slice(p * this.per, p * this.per + this.per); }
  prevPage() { this.page.set(Math.max(0, this.page() - 1)); }
  nextPage() { this.page.set(Math.min(this.pages() - 1, this.page() + 1)); }
  kinds = ['textbook', 'guideline', 'reference', 'paper', 'notes'];
  private static KINDS: Record<string, [string, string]> = { textbook: ['كتاب', 'Textbook'], guideline: ['إرشاد', 'Guideline'], reference: ['مرجع', 'Reference'], paper: ['بحث', 'Paper'], notes: ['ملاحظات', 'Notes'] };
  kindLabel(k: string) { const v = KnowledgeAdminPage.KINDS[k]; return v ? v[0] : k; }
  statusLabel(s: string) { return s === 'published' ? 'منشور' : s === 'retired' ? 'مسحوب' : 'مسودة'; }
  f = { title: '', authors: '', publisher: '', year: null as number | null, licence: 'cc-by-4.0', language: 'ar', kind: 'textbook', faculties: '*', url: '', attribution: '', text: '' };
  licenceKeys() { return Object.keys(this.licences()); }
  async ngOnInit() { await this.load(); }
  async load() {
    try {
      const r = await this.api.admin<{ sources: Src[]; licences: Record<string, string> }>('GET', '/knowledge/sources');
      this.rows.set(r.sources); this.licences.set(r.licences);
      if (this.page() > this.pages() - 1) this.page.set(this.pages() - 1);
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
  }
  private fac() { const v = this.f.faculties.split(',').map(x => x.trim()).filter(Boolean); return v.length ? v : ['*']; }
  async add() {
    this.err.set(''); this.msg.set(''); this.busy.set(true);
    try {
      const r = await this.api.admin<{ id: number; chunks: number }>('POST', '/knowledge/sources', {
        title: this.f.title.trim(), text: this.f.text, licence: this.f.licence, attribution: this.f.attribution.trim(),
        url: this.f.url.trim(), authors: this.f.authors.trim(), publisher: this.f.publisher.trim(),
        year: this.f.year || null, language: this.f.language, kind: this.f.kind, faculties: this.fac(),
      });
      this.msg.set(`اتحفظ كمسودة (${r.chunks} مقطع). انشره عشان الطلبة يستخدموه.`);
      this.f.text = ''; this.f.title = ''; this.f.attribution = '';
      await this.load();
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مقدرتش أحفظ المصدر.'); }
    this.busy.set(false);
  }
  async act(s: Src, a: 'publish' | 'retire') {
    this.err.set(''); this.msg.set('');
    try { await this.api.admin('POST', `/knowledge/sources/${s.id}/${a}`); this.msg.set(a === 'publish' ? 'اتنشر.' : 'اتسحب.'); await this.load(); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
  }
  async preview(s: Src) {
    if (this.open() === s.id) { this.open.set(0); return; }
    this.err.set('');
    try { const r = await this.api.admin<{ chunks: Chunk[] }>('GET', `/knowledge/sources/${s.id}?limit=3`); this.chunks.set(r.chunks); this.open.set(s.id); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
  }
}
