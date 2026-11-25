import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ApiError, mb } from '../api';

@Component({
  selector: 'admin-page',
  imports: [FormsModule],
  styles: [`.tbl{width:100%;min-width:620px;border-collapse:collapse;font-size:.92rem}.tbl th,.tbl td{white-space:nowrap;padding:.5rem;border-bottom:1px solid var(--line);text-align:start}
    .scroll{overflow-x:auto} input.q{width:6rem;border:1.5px solid var(--line);border-radius:10px;padding:.3rem}.kv{display:grid;grid-template-columns:1fr 130px;gap:.4rem .8rem;align-items:center}`],
  template: `
  <h1>الإدارة</h1>
  @if (ov(); as o) {
    <section class="card" style="margin-bottom:1rem">
      <div class="row"><h2 class="grow" style="margin:0">الذكاء الاصطناعي</h2>
        <span class="pill" [class]="'pill ' + (o.ai.connected ? 'ok' : 'warn')">{{ o.ai.connected ? 'متوصل: ' + o.ai.model : 'مش متوصل' }}</span></div>
      @if (!o.ai.connected) { <p class="muted">من غير مفتاح، التحويل والتخزين والحسابات شغالة، لكن الملخص والشرح والإجابات مش هتتولد.</p> }
      @if (o.ai.privacy_note) { <div class="note">{{ o.ai.privacy_note }}</div> }
      <p class="small">صُرف النهارده: <b>\${{ o.spent_today_usd }}</b> · عدد الحسابات: {{ o.users }}</p>
    </section>
    <section class="card" style="margin-bottom:1rem"><h2>الحدود</h2>
      <div class="kv">@for (k of keys(o); track k) { <label [for]="k">{{ k }}</label><input [id]="k" [(ngModel)]="vals[k]" dir="ltr" style="border:1.5px solid var(--line);border-radius:10px;padding:.4rem"> }</div>
      <div class="row" style="margin-top:.8rem"><button class="btn teal" (click)="save()">حفظ</button>@if (msg()) { <span class="small">{{ msg() }}</span> }</div>
    </section>
  }
  <section class="card"><h2>الطلبة</h2><div class="scroll"><table class="tbl">
    <tr><th>الاسم</th><th>الموبايل</th><th>الحالة</th><th>المساحة</th><th></th></tr>
    @for (u of users(); track u.id) { <tr><td>{{ u.name }}</td><td dir="ltr">{{ u.phone }}</td><td>{{ u.access }}</td>
      <td>{{ mbv(u.derived_bytes) }}/{{ mbv(u.quota_bytes) }}</td>
      <td class="row"><button class="btn small teal" (click)="act(u.id,'activate',{days:30})">تفعيل 30 يوم</button><button class="btn small ghost" (click)="act(u.id,'lock')">قفل</button>
        <input class="q" type="number" min="1" max="5000" [(ngModel)]="quota[u.id]" placeholder="م.ب" aria-label="الحصة بالميجا" dir="ltr">
        <button class="btn small ghost" (click)="setQuota(u.id)">حفظ الحصة</button></td></tr> }
  </table></div></section>
  <section class="card" style="margin-top:1rem"><h2>تشغيلات الوكيل</h2>
    <p class="small muted">بنعرض الأداة والحالة والتكلفة والوقت بس. محتوى المحاضرات مش بيظهر للإدارة.</p>
    <div class="scroll"><table class="tbl"><tr><th>#</th><th>الهدف</th><th>الحالة</th><th>نداءات</th><th>التكلفة $</th><th></th></tr>
    @for (r of runs(); track r.id) { <tr><td>{{ r.id }}</td><td>{{ r.goal }}</td><td>{{ r.status }}{{ r.error ? ' (' + r.error + ')' : '' }}</td><td>{{ r.llm_calls }}</td><td dir="ltr">{{ r.cost_usd }}</td>
      <td class="row"><button class="btn small ghost" (click)="trace(r.id)">الخطوات</button>
        @if (r.status === 'awaiting_approval') { <button class="btn small coral" (click)="approve(r.id)">موافقة</button> }</td></tr> }
    @if (!runs().length) { <tr><td colspan="6" class="muted">مفيش تشغيلات لسه.</td></tr> }
    </table></div>
    @if (steps(); as st) { <h3 style="margin-top:1rem">خطوات التشغيل {{ st.id }}</h3>
      @for (x of st.steps; track x.idx) { <div class="small">{{ x.idx }}. {{ x.tool }} · {{ x.status }} · {{ x.duration_ms }}ms · \${{ x.cost_usd }}{{ x.error ? ' · ' + x.error : '' }}</div> } }
  </section>
  @if (err()) { <div class="err">{{ err() }}</div> }`,
})
export class AdminPage implements OnInit {
  private api = inject(Api);
  ov = signal<any>(null); runs = signal<any[]>([]); steps = signal<any>(null); quota: Record<number, number | null> = {}; users = signal<any[]>([]); err = signal(''); msg = signal(''); vals: Record<string, string> = {}; mbv = mb;
  keys(o: any) { return Object.keys(o.setting_defaults); }
  async ngOnInit() { await this.load(); }
  async load() {
    try {
      const o: any = await this.api.admin('GET', '/overview'); this.ov.set(o);
      this.vals = Object.fromEntries(Object.keys(o.setting_defaults).map(k => [k, String(o.settings[k] ?? o.setting_defaults[k])]));
      this.users.set(await this.api.admin<any[]>('GET', '/users'));
      this.runs.set(await this.api.admin<any[]>('GET', '/runs'));
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'خطأ'); }
  }
  async save() { try { await this.api.admin('PUT', '/settings', { values: this.vals }); this.msg.set('اتحفظ'); } catch (e) { this.msg.set(e instanceof ApiError ? e.message : 'خطأ'); } }
  async setQuota(id: number) { try { await this.api.admin('POST', `/users/${id}/quota`, { mb: this.quota[id] ?? null }); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'خطأ'); } }
  async trace(id: number) { this.steps.set(await this.api.admin('GET', `/runs/${id}`)); }
  async approve(id: number) { try { await this.api.admin('POST', `/runs/${id}/approve`); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'خطأ'); } }
  async act(id: number, a: string, b?: object) { await this.api.admin('POST', `/users/${id}/${a}`, b ?? {}); await this.load(); }
}
