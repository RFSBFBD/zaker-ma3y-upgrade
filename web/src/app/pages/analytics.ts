import { Component, OnInit, inject, signal } from '@angular/core';
import { Api } from '../api';
import { T } from '../i18n';

interface Count { key: string; count: number }
interface FunnelStep { id: string; label: string; visitors: number }
interface Recent { visitor: string; first_at: string; last_at: string; events: number; last_path: string; account: string | null; phone: string | null }
interface Report {
  days: number;
  totals: { visitors: number; sessions: number; pageviews: number; events: number };
  funnel: FunnelStep[];
  top_paths: Count[]; sources: Count[]; devices: Count[]; languages: Count[]; modes: Count[];
  daily: { day: string; visitors: number }[];
  recent: Recent[];
}

/**
 * Admin analytics: who came, with what, how far they got, and what they did.
 * Reads GET /api/admin/analytics, which only ever holds anonymous page views and named events - no lecture text,
 * no chat, no keystrokes. The funnel counts a visitor once per step, by account after sign-in and by the browser's
 * anonymous id before it.
 */
@Component({
  selector: 'analytics-page',
  imports: [T],
  template: `
  <h1>{{ 'تحليلات الصفحات' | t:'Page analytics' }}</h1>
  <p class="row">
    @for (d of [7, 14, 30]; track d) {
      <button class="btn small" [class.teal]="days() === d" (click)="show(d)" [id]="'days-' + d">{{ d }} {{ 'يوم' | t:'days' }}</button>
    }
  </p>
  @if (err()) { <p class="muted" id="err">{{ err() }}</p> }
  @if (r(); as d) {
    <div class="row cards" id="totals">
      <div class="card"><b class="big">{{ d.totals.visitors }}</b><span class="small muted">{{ 'زائر' | t:'visitors' }}</span></div>
      <div class="card"><b class="big">{{ d.totals.sessions }}</b><span class="small muted">{{ 'جلسة' | t:'sessions' }}</span></div>
      <div class="card"><b class="big">{{ d.totals.pageviews }}</b><span class="small muted">{{ 'صفحة' | t:'page views' }}</span></div>
      <div class="card"><b class="big">{{ d.totals.events }}</b><span class="small muted">{{ 'حدث' | t:'events' }}</span></div>
    </div>

    <h2 class="h2">{{ 'وصل فين' | t:'How far they got' }}</h2>
    <section class="card" id="funnel">
      @for (s of d.funnel; track s.id) {
        <div class="frow" [attr.data-step]="s.id">
          <span class="small grow">{{ s.label }}</span>
          <span class="small muted">{{ s.visitors }}</span>
          <span class="bar"><i [style.width.%]="pct(s.visitors, d.funnel[0].visitors)"></i></span>
        </div>
      }
    </section>

    <h2 class="h2">{{ 'دخل بإيه' | t:'Where they came from' }}</h2>
    <section class="card" id="sources">
      @if (d.sources.length === 0) { <p class="muted small">{{ 'مفيش مصادر مسجّلة.' | t:'No sources recorded.' }}</p> }
      @for (s of d.sources; track s.key) {
        <div class="frow"><span class="small grow" dir="ltr">{{ s.key }}</span><span class="small muted">{{ s.count }}</span></div>
      }
      <p class="small muted">{{ 'الأجهزة:' | t:'Devices:' }} @for (x of d.devices; track x.key) { <span class="chip">{{ x.key }} {{ x.count }}</span> }</p>
      <p class="small muted">{{ 'اللغة:' | t:'Language:' }} @for (x of d.languages; track x.key) { <span class="chip">{{ x.key }} {{ x.count }}</span> }</p>
      <p class="small muted">{{ 'الوضع:' | t:'Mode:' }} @for (x of d.modes; track x.key) { <span class="chip">{{ x.key }} {{ x.count }}</span> }</p>
    </section>

    <h2 class="h2">{{ 'عمل إيه' | t:'What they did' }}</h2>
    <section class="card" id="paths">
      @for (p of d.top_paths; track p.key) {
        <div class="frow"><span class="small grow" dir="auto">{{ p.key }}</span><span class="small muted">{{ p.count }}</span></div>
      }
    </section>

    <h2 class="h2">{{ 'يوم بيوم' | t:'Day by day' }}</h2>
    <section class="card" id="daily">
      <div class="spark">
        @for (x of d.daily; track x.day) {
          <span class="col" [attr.title]="x.day + ': ' + x.visitors"><i [style.height.%]="pct(x.visitors, maxDaily())"></i></span>
        }
      </div>
    </section>

    <h2 class="h2">{{ 'آخر الزوار' | t:'Recent visitors' }}</h2>
    <section class="card" id="recent">
      @if (d.recent.length === 0) { <p class="muted small">{{ 'مفيش زوار في الفترة دي.' | t:'No visitors in this period.' }}</p> }
      @for (v of d.recent; track v.visitor) {
        <div class="vrow" [attr.data-v]="v.visitor">
          <span class="small" dir="ltr">{{ v.visitor }}</span>
          <span class="small grow" dir="auto">{{ v.last_path || '/' }}</span>
          <span class="small muted">{{ v.events }}</span>
          <span class="small muted" dir="ltr">{{ v.last_at.slice(11, 16) }}</span>
          <span class="small">{{ v.account || ('زائر' | t:'anonymous') }}</span>
        </div>
      }
    </section>
  }
  `,
  styles: [`
    .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:.6rem}
    .card{display:grid;gap:.1rem}
    .big{font-size:var(--fs-5)}
    .h2{font-size:var(--fs-4);margin:1.2rem 0 .5rem}
    .frow,.vrow{display:flex;align-items:center;gap:.6rem;padding:.25rem 0;border-bottom:1px solid var(--line)}
    .frow:last-child,.vrow:last-child{border-bottom:0}
    .bar{width:45%;height:6px;border-radius:999px;background:color-mix(in srgb,var(--ink) 8%,transparent);overflow:hidden}
    .bar>i{display:block;height:100%;background:var(--teal)}
    .chip{display:inline-block;margin-inline-start:.3rem;padding:0 .4rem;border-radius:999px;background:color-mix(in srgb,var(--ink) 7%,transparent)}
    .spark{display:flex;align-items:flex-end;gap:2px;height:90px}
    .spark .col{flex:1;display:flex;align-items:flex-end;height:100%}
    .spark .col>i{display:block;width:100%;background:var(--teal);border-radius:2px 2px 0 0;min-height:2px}
  `],
})
export class AnalyticsPage implements OnInit {
  private api = inject(Api);
  days = signal(14);
  r = signal<Report | null>(null);
  err = signal('');

  ngOnInit() { void this.show(14); }

  async show(days: number) {
    this.days.set(days);
    this.err.set('');
    try { this.r.set(await this.api.analytics(days)); }
    catch { this.err.set('مش قادر أجيب التحليلات دلوقتي. جرّب تاني.'); }
  }

  maxDaily() { return Math.max(1, ...(this.r()?.daily ?? []).map(d => d.visitors)); }

  /** Width of a bar as a share of the first funnel step (or of the tallest day), never below a visible sliver. */
  pct(v: number, top: number) { return top > 0 ? Math.max(2, Math.round((v / top) * 100)) : 0; }
}
