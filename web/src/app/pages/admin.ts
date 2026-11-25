import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ApiError, mb } from '../api';
import { Prefs, T } from '../i18n';

const LABELS_EN: Record<string, string> = {
  trial_days: 'Trial days', trial_max_subjects: 'Subjects in trial', trial_total_recording_min: 'Total recording minutes in trial',
  trial_per_recording_min: 'Max recording length in trial (min)', trial_chat_questions: 'Chat questions in trial',
  daily_global_budget_usd: 'Daily spend cap, all users ($)', user_daily_budget_usd: 'Daily spend cap per student ($)',
  approval_cost_threshold_usd: 'Any operation costing more waits for approval ($)', max_llm_calls_per_run: 'Max AI calls per run',
  max_steps_per_run: 'Max steps per run', max_upload_mb: 'Max upload size (MB)', default_quota_mb: 'Default storage per student (MB)',
  temp_quota_mb: 'Temporary files storage (MB)', failed_retention_hours: 'Keep failed files (hours)',
  abandoned_upload_hours: 'Keep unfinished uploads (hours)', whatsapp_number: 'WhatsApp number for unlocking',
};
const LABELS: Record<string, string> = {
  trial_days: 'أيام التجربة', trial_max_subjects: 'عدد المواد في التجربة', trial_total_recording_min: 'إجمالي دقائق التسجيل في التجربة',
  trial_per_recording_min: 'أقصى طول للتسجيل في التجربة (دقيقة)', trial_chat_questions: 'أسئلة الشات في التجربة',
  daily_global_budget_usd: 'سقف الصرف اليومي الكلي ($)', user_daily_budget_usd: 'سقف الصرف اليومي للطالب ($)',
  approval_cost_threshold_usd: 'أي عملية أغلى من ده تستنى موافقتك ($)', max_llm_calls_per_run: 'أقصى نداءات ذكاء اصطناعي في التشغيل',
  max_steps_per_run: 'أقصى خطوات في التشغيل', max_upload_mb: 'أقصى حجم رفع (م.ب)', default_quota_mb: 'المساحة الافتراضية للطالب (م.ب)',
  temp_quota_mb: 'مساحة الملفات المؤقتة (م.ب)', failed_retention_hours: 'مدة الاحتفاظ بملف فشل (ساعة)',
  abandoned_upload_hours: 'مدة الاحتفاظ برفع ناقص (ساعة)', whatsapp_number: 'رقم واتساب لفتح الحساب',
};

@Component({
  selector: 'admin-page',
  imports: [FormsModule, T],
  styles: [`
    .item{display:grid;gap:.35rem;padding:.85rem 0;border-top:1px solid var(--line)} .item:first-of-type{border-top:0}
    .nm{font-weight:700} .acts{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center}
    input.q{width:6.5rem;border:1.5px solid var(--line);border-radius:10px;padding:.4rem;min-height:36px}
    .set{display:grid;grid-template-columns:minmax(0,1fr) 8rem;gap:.4rem .8rem;align-items:center}
    .set input{border:1.5px solid var(--line);border-radius:10px;padding:.4rem;min-height:40px}
    @media (max-width:520px){.set{grid-template-columns:minmax(0,1fr)}}
    .sw{display:flex;align-items:center;gap:.6rem;min-height:44px}
    .sw input{width:1.4rem;height:1.4rem}
    .key{color:var(--mute);font-size:.75rem}
  `],
  template: `
  <h1>{{ 'الإدارة' | t:'Admin' }}</h1>
  @if (ov(); as o) {
    <section class="card" style="margin-bottom:1rem">
      <div class="row"><h2 class="grow" style="margin:0">{{ 'الذكاء الاصطناعي' | t:'Artificial intelligence' }}</h2>
        <span class="pill" [class]="'pill ' + (o.ai.connected ? 'ok' : 'warn')">{{ o.ai.connected ? (('متوصل: ' | t:'Connected: ') + o.ai.model) : ('مش متوصل (مفيش مفتاح)' | t:'Not connected (no key)') }}</span></div>
      @if (!o.ai.connected) { <p class="muted">{{ 'من غير مفتاح، التحويل والتخزين والحسابات شغالة، لكن الملخص والشرح والأسئلة والإجابات مش هتتولد.' | t:'Without a key, conversion, storage and accounts work, but summaries, explanations, questions and answers are not generated.' }}</p> }
      @if (o.ai.privacy_note) { <div class="note">{{ o.ai.privacy_note }}</div> }
      <label class="sw"><input type="checkbox" [(ngModel)]="aiOn" id="kill"> <span><b>{{ 'تشغيل الذكاء الاصطناعي' | t:'AI enabled' }}</b><br><span class="small muted">{{ 'لو قفلته، أي عملية ذكاء اصطناعي جديدة بتترفض فورًا.' | t:'If you turn it off, any new AI operation is refused immediately.' }}</span></span></label>
      <p class="small">{{ 'صُرف النهارده:' | t:'Spent today:' }} <b>\${{ o.spent_today_usd }}</b> · {{ 'عدد الحسابات:' | t:'Accounts:' }} {{ o.users }}</p>
    </section>
    <section class="card" style="margin-bottom:1rem"><h2>{{ 'الحدود' | t:'Limits' }}</h2>
      <div class="set">@for (k of keys(o); track k) {
        <label [for]="k">{{ label(k) }}<br><span class="key" dir="ltr">{{ k }}</span></label><input [id]="k" [(ngModel)]="vals[k]" dir="ltr"> }</div>
      <div class="row" style="margin-top:.8rem"><button class="btn teal" id="save" (click)="save()">{{ 'حفظ' | t:'Save' }}</button>@if (msg()) { <span class="small" role="status">{{ msg() }}</span> }</div>
    </section>
  }
  <section class="card"><h2>{{ 'الطلبة' | t:'Students' }}</h2>
    @for (u of users(); track u.id) {
      <div class="item">
        <div class="nm">{{ u.name }} <span class="pill" [class]="'pill ' + (u.access === 'locked' ? 'bad' : u.access === 'active' ? 'ok' : 'warn')">{{ u.access }}</span></div>
        <div class="small muted" dir="ltr" style="text-align:start">{{ u.phone }}</div>
        <div class="small">{{ 'المساحة:' | t:'Storage:' }} {{ mbv(u.derived_bytes) }} {{ 'من' | t:'of' }} {{ mbv(u.quota_bytes) }}</div>
        <div class="acts">
          <button class="btn small teal" (click)="act(u.id,'activate',{days:30})">{{ 'تفعيل 30 يوم' | t:'Activate 30 days' }}</button>
          <button class="btn small ghost" (click)="act(u.id,'lock')">{{ 'قفل' | t:'Lock' }}</button>
          <input class="q" type="number" min="1" max="5000" [(ngModel)]="quota[u.id]" [placeholder]="'م.ب' | t:'MB'" [attr.aria-label]="'الحصة بالميجا' | t:'Quota in MB'" dir="ltr">
          <button class="btn small ghost" (click)="setQuota(u.id)">{{ 'حفظ الحصة' | t:'Save quota' }}</button>
        </div>
      </div>
    }
  </section>
  <section class="card" style="margin-top:1rem"><h2>{{ 'تشغيلات الوكيل' | t:'Agent runs' }}</h2>
    <p class="small muted">{{ 'بنعرض الأداة والحالة والتكلفة والوقت بس. محتوى المحاضرات مش بيظهر للإدارة.' | t:'We show only the tool, status, cost and time. Lecture content is never shown to admins.' }}</p>
    @for (r of runs(); track r.id) {
      <div class="item">
        <div class="nm">#{{ r.id }} · {{ r.goal }}</div>
        <div class="small">{{ 'الحالة:' | t:'Status:' }} <b>{{ runStatus(r) }}</b>{{ r.error ? ' (' + r.error + ')' : '' }} · {{ 'نداءات:' | t:'Calls:' }} {{ r.llm_calls }} · {{ 'التكلفة:' | t:'Cost:' }} <span dir="ltr">\${{ r.cost_usd }}</span></div>
        <div class="acts"><button class="btn small ghost" (click)="trace(r.id)">{{ 'الخطوات' | t:'Steps' }}</button>
          @if (r.status === 'awaiting_approval' && r.approved) { <span class="pill ok">{{ 'تمت الموافقة' | t:'Approved' }}</span> }
          @if (r.status === 'awaiting_approval' && !r.approved) { <button class="btn small coral" (click)="approve(r.id)">{{ 'موافقة' | t:'Approve' }}</button> }</div>
      </div>
    }
    @if (!runs().length) { <p class="muted">{{ 'مفيش تشغيلات لسه.' | t:'No runs yet.' }}</p> }
    @if (steps(); as st) { <h3 style="margin-top:1rem">{{ 'خطوات التشغيل' | t:'Run steps' }} {{ st.id }}</h3>
      @for (x of st.steps; track x.idx) { <div class="small">{{ x.idx }}. {{ x.tool }} · {{ x.status }} · {{ x.duration_ms }}ms · \${{ x.cost_usd }}{{ x.error ? ' · ' + x.error : '' }}</div> }
      @if (!st.steps.length) { <p class="small muted">{{ 'مفيش خطوات اتسجلت للتشغيل ده.' | t:'No steps were recorded for this run.' }}</p> } }
  </section>
  @if (err()) { <div class="err" role="alert">{{ err() }}</div> }`,
})
export class AdminPage implements OnInit {
  private api = inject(Api);
  private prefs = inject(Prefs);
  ov = signal<any>(null); runs = signal<any[]>([]); steps = signal<any>(null); users = signal<any[]>([]);
  err = signal(''); msg = signal(''); vals: Record<string, string> = {}; quota: Record<number, number | null> = {}; aiOn = true; mbv = mb;
  keys(o: any) { return Object.keys(o.setting_defaults).filter(k => k !== 'ai_enabled'); }
  label(k: string) { return (this.prefs.lang() === 'en' ? LABELS_EN[k] : undefined) ?? LABELS[k] ?? k; }
  async ngOnInit() { await this.load(); }
  async load() {
    try {
      const o: any = await this.api.admin('GET', '/overview'); this.ov.set(o);
      this.vals = Object.fromEntries(Object.keys(o.setting_defaults).map(k => [k, String(o.settings[k] ?? o.setting_defaults[k])]));
      this.aiOn = this.vals['ai_enabled'] !== '0';
      this.users.set(await this.api.admin<any[]>('GET', '/users'));
      this.runs.set(await this.api.admin<any[]>('GET', '/runs'));
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'خطأ'); }
  }
  async save() {
    this.err.set('');
    try { await this.api.admin('PUT', '/settings', { values: { ...this.vals, ai_enabled: this.aiOn ? '1' : '0' } }); this.msg.set('اتحفظ'); }
    catch (e) { this.msg.set(''); this.err.set(e instanceof ApiError ? e.message : 'خطأ'); }
  }
  async setQuota(id: number) { this.err.set(''); try { await this.api.admin('POST', `/users/${id}/quota`, { mb: this.quota[id] ?? null }); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'القيمة مش مقبولة'); } }
  async trace(id: number) { this.err.set(''); try { this.steps.set(await this.api.admin('GET', `/runs/${id}`)); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'خطأ'); } }
  async approve(id: number) { this.err.set(''); try { await this.api.admin('POST', `/runs/${id}/approve`); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مش ممكن الموافقة على التشغيل ده'); } }
  async act(id: number, a: string, b?: object) { this.err.set(''); try { await this.api.admin('POST', `/users/${id}/${a}`, b ?? {}); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'خطأ'); } }

  runStatus(r: { status: string; approved?: boolean }): string {
    const en = this.prefs.lang() === 'en';
    const m: Record<string, string> = en
      ? { running: 'Running', done: 'Done', failed: 'Failed', abstained: 'Declined to answer', awaiting_approval: 'Awaiting approval' }
      : { running: 'شغّال', done: 'خلص', failed: 'فشل', abstained: 'امتنع', awaiting_approval: 'مستني موافقة' };
    if (r.status === 'awaiting_approval' && r.approved) return en ? 'Approved, waiting for the worker' : 'موافق عليه، مستني الـworker';
    return m[r.status] ?? r.status;
  }
}
