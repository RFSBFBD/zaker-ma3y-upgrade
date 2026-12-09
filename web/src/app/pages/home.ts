import { mediaErrorMessage, requestMedia } from './media-permission';
import { Component, computed, inject, OnDestroy, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { T, EN_NAMES } from '../i18n';
import { Api, ApiError, Card, mb, STATUS } from '../api';
import { MySubjects } from './my-subjects';

@Component({
  selector: 'home-page',
  imports: [FormsModule, RouterLink, T, MySubjects],
  styles: [`
    .grid{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:1.2rem;align-items:start}
    .grid>*,.grid section,.grid aside{min-width:0}
    @media (max-width:860px){.grid{grid-template-columns:minmax(0,1fr)}}
    .lec{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;padding:.8rem 0;border-top:1px solid var(--line)}
    .lec .grow{min-width:9rem}
    .lec:first-child{border-top:0}
    .lec a.t{font-weight:700;color:var(--ink);text-decoration:none}
    .dot{flex:none;width:12px;height:12px;border-radius:50%}
    .drop{border:2px dashed var(--line);border-radius:var(--r);padding:1.2rem;text-align:center;background:rgba(255,255,255,.5)}
    .drop.on{border-color:var(--teal);background:rgba(14,124,115,.08)}
    .locked a.btn{margin-top:.9rem;display:inline-flex;text-decoration:none}
    .locked{background:linear-gradient(135deg,color-mix(in srgb,var(--warn) 12%,var(--card)),color-mix(in srgb,var(--bad) 10%,var(--card)));border-color:color-mix(in srgb,var(--warn) 35%,var(--line));color:var(--ink)}
    .remind{display:grid;gap:.4rem;margin-top:1rem;background:color-mix(in srgb,var(--ok) 10%,var(--card));border-color:color-mix(in srgb,var(--ok) 30%,var(--line))}
    .rec{display:inline-flex;gap:.5rem;align-items:center}
    .recdot{width:12px;height:12px;border-radius:50%;background:var(--coral)}
    .page-head{display:flex;align-items:flex-start;justify-content:space-between;gap:1rem;margin:0 0 1rem;flex-wrap:wrap}
    .page-head h1{margin:0}
    .page-head .sub{margin:.15rem 0 0}
    .hidden{display:none}
    .lec-head{display:flex;align-items:center;justify-content:space-between;gap:.6rem;margin-bottom:.2rem}
    .lec-head h2{margin:0}
    .drop{background:transparent}
  `],
  template: `
  @if (api.me(); as m) {
    <div class="page-head">
      <div>
        <h1>{{ 'محاضراتي' | t:'My lectures' }}</h1>
        <p class="muted small sub">{{ m.user.faculty | t:(m.user.faculty_id === 'other-medical' ? undefined : EN[m.user.faculty_id]) }} · {{ 'الفرقة' | t:'Year' }} {{ m.user.level }}</p>
      </div>
      @if (m.access.state !== 'locked') {
        <button class="btn" type="button" id="new-lecture" [class.ghost]="panelOpen()" [attr.aria-expanded]="panelOpen()" (click)="panelOpen.set(!panelOpen())">
          {{ panelOpen() ? ('إغلاق' | t:'Close') : ('محاضرة جديدة' | t:'New lecture') }}
        </button>
      }
    </div>
    @if (m.access.reason === 'phone_unverified') {
      <section class="card locked" id="verifybox">
        <h2>{{ 'أكّد رقم موبايلك' | t:'Confirm your mobile number' }}</h2>
        <p>{{ 'حسابك اتعمل، وفاضل خطوة واحدة: تأكيد رقم الموبايل. بنأكد الأرقام واحد واحد عشان نحمي حسابات الطلبة، والتجربة المجانية بتبدأ أول ما يتأكد.' | t:'Your account is created. One step left: confirming your mobile number. We confirm numbers one by one to keep student accounts safe, and the free trial starts as soon as it is confirmed.' }}</p>
        @if (waPretty(); as num) {
          <p class="small muted">{{ 'نتأكدلك الرقم على طول لو كلّمتنا على واتساب:' | t:'We confirm it right away if you message us on WhatsApp:' }} <b dir="ltr">{{ num }}</b></p>
          <a class="btn ghost small" [href]="wa()" target="_blank" rel="noopener">{{ 'كلّمنا على واتساب للتأكيد' | t:'Message us on WhatsApp to confirm' }}</a>
        } @else {
          <p class="small muted">{{ 'لو وصلك كود تأكيد من الإدارة اكتبه تحت. لو لسه، استنى شوية واضغط «حدّث الحالة» — بنأكد الأرقام على مدار اليوم.' | t:'If the admins sent you a confirmation code, enter it below. If not, wait a little and press “Refresh status” — we confirm numbers through the day.' }}</p>
        }
        <div class="field"><label for="vc">{{ 'كود التأكيد (لو وصلك)' | t:'Confirmation code (if you got one)' }}</label><input id="vc" name="vc" [(ngModel)]="vcode" inputmode="numeric" dir="ltr" autocomplete="one-time-code"></div>
        @if (vErr()) { <div class="err" role="alert">{{ vErr() }}</div> }
        <button class="btn teal" id="vgo" [disabled]="vBusy()" (click)="verify()">{{ 'تأكيد' | t:'Confirm' }}</button>
        <button class="btn ghost small" id="vcheck" [disabled]="vBusy()" (click)="recheck()">{{ 'حدّث الحالة' | t:'Refresh status' }}</button>
        @if (vMsg()) { <div class="note" role="status" id="vcheck-msg">{{ vMsg() }}</div> }
      </section>
    }
    @if (m.access.state === 'locked' && m.access.reason !== 'phone_unverified') {
      <section class="card locked">
        <h2>{{ 'الحساب مقفول' | t:'Account locked' }}</h2>
        <p>{{ m.access.reason === 'abuse' ? ('الحساب اتقفل مؤقتًا بسبب محاولات متكررة.' | t:'The account was locked temporarily after repeated attempts.') : m.access.reason === 'trial_ended' ? ('التجربة خلصت.' | t:'The trial has ended.') : m.access.reason === 'subscription_ended' ? ('الاشتراك خلص.' | t:'The subscription has ended.') : ('الحساب مقفول من الإدارة.' | t:'The account was locked by the admin.') }} {{ 'المحاضرات القديمة لسه موجودة وتقدر تمسحها.' | t:'Your old lectures are still here and you can delete them.' }}</p>
        @if (waPretty(); as num) {
          <p class="small muted">{{ 'لفتح الحساب كلمنا على واتساب:' | t:'To unlock the account, message us on WhatsApp:' }} <b dir="ltr">{{ num }}</b></p>
          <a class="btn teal" [href]="wa()" target="_blank" rel="noopener">{{ 'افتح واتساب واطلب فتح الحساب' | t:'Open WhatsApp and ask to unlock' }}</a>
        }
        @else { <p class="small muted">{{ 'لفتح الحساب كلّم الإدارة على أي وسيلة تانية — رقم التواصل لسه متظبطش من الإدارة.' | t:'To unlock the account, reach the admins another way — the contact number has not been set by the admin yet.' }}</p> }
      </section>
    }
    @if (rem(); as r) {
      <section class="card remind" id="remind" role="status">
        <b>{{ 'تذكير المذاكرة' | t:'Study reminder' }}</b>
        <span>@if (r.today) { {{ r.today }} {{ 'مهمة النهارده' | t:'tasks today' }} } @if (r.overdue) { · {{ r.overdue }} {{ 'متأخرة' | t:'overdue' }} } @if (r.cards_due) { · {{ r.cards_due }} {{ 'بطاقة مستحقة' | t:'cards due' }} }</span>
        @if (r.titles.length) { <span class="small muted">{{ r.titles.join(' · ') }}</span> }
        <span class="acts"><a class="btn small teal" routerLink="/الخطة">{{ 'افتح الخطة' | t:'Open the plan' }}</a><a class="btn small ghost" routerLink="/البطاقات">{{ 'البطاقات' | t:'Flashcards' }}</a>
          <button class="btn small ghost" id="remindoff" (click)="hideRem()">{{ 'اخفيه النهارده' | t:'Hide for today' }}</button></span>
        <span class="small muted">{{ 'التذكير بيظهر لما تفتح التطبيق بس. مفيش إشعارات على الموبايل.' | t:'Reminders show when you open the app. There are no phone notifications.' }}</span>
      </section>
    }
    <div class="grid" [style.margin-top.rem]="1">
      <div style="display:grid;gap:1.2rem">
        @if (m.access.state !== 'locked') {
          <section class="card" [class.hidden]="!panelOpen()">
            <h2>{{ 'محاضرة جديدة' | t:'New lecture' }}</h2>
            @if (subjects().length === 0) {
              <div class="row"><div class="field grow" style="margin:0"><label for="sn">{{ 'اسم المادة' | t:'Subject name' }}</label><input id="sn" [(ngModel)]="newSubject" placeholder="مثال: تشريح"></div>
              <button class="btn teal" (click)="addSubject()" style="align-self:end">{{ 'إضافة' | t:'Add' }}</button></div>
              @if (m.access.state === 'trial') { <p class="small muted">{{ 'التجربة بتسمح بمادة واحدة.' | t:'The trial allows one subject.' }}</p> }
            } @else {
              <div class="field"><label for="ti">{{ 'العنوان (اختياري)' | t:'Title (optional)' }}</label><input id="ti" [(ngModel)]="title"></div>
              <div class="drop" [class.on]="over()" (dragover)="$event.preventDefault();over.set(true)" (dragleave)="over.set(false)" (drop)="drop($event)">
                <p style="margin:.2rem 0 .8rem">{{ 'تسجيل صوتي، أو نص، أو PDF فيه نص، أو صور. لحد 10 ملفات مرة واحدة.' | t:'Audio, text, a PDF with text, or photos. Up to 10 at once.' }}</p>
                <div class="row" style="justify-content:center">
                  <label class="btn ghost" tabindex="0">{{ 'اختار ملف' | t:'Choose a file' }}<input type="file" hidden accept="audio/*,image/jpeg,image/png,image/webp,.pdf,.txt,.md" multiple (change)="pick($event)"></label>
                  @if (!cam()) { <button class="btn ghost" id="cam-open" (click)="startCam()">{{ 'صوّر بالكاميرا' | t:'Use the camera' }}</button> }
                  @if (!recording()) { <button class="btn" (click)="startRec()">{{ 'سجّل دلوقتي' | t:'Record now' }}</button> }
                  @else { <button class="btn" (click)="stopRec()"><span class="rec"><i class="recdot pulse"></i>{{ 'وقّف' | t:'Stop' }} ({{ secs() }}{{ 'ث' | t:'s' }})</span></button> }
                </div>
                @if (cam()) {
                  <div id="cam-panel" style="margin-top:.8rem">
                    <video id="camv" autoplay playsinline muted style="width:100%;max-height:50vh;border-radius:.5rem;background:#000"></video>
                    <div class="row" style="justify-content:center;margin-top:.5rem">
                      <button class="btn" id="cam-shot" (click)="shot()">{{ 'التقط صورة' | t:'Take photo' }}</button>
                      <button class="btn teal" id="cam-done" [disabled]="!shots().length" (click)="finishShots()">{{ 'خلّص وارفع' | t:'Done, upload' }} ({{ shots().length }})</button>
                      <button class="btn ghost" (click)="stopCam()">{{ 'إلغاء' | t:'Cancel' }}</button>
                    </div>
                  </div>
                }
              </div>
            }
            @if (note()) { <div class="note" role="status" id="dup-note">{{ note() }}</div> }
            @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
            @if (uploading()) {
              <div class="note" role="status" id="upload-box">{{ 'بنرفع' | t:'Uploading' }} «{{ uploading() }}»… {{ upPct() }}%
                <div class="bar" role="progressbar" [attr.aria-valuenow]="upPct()" aria-valuemin="0" aria-valuemax="100" style="height:.6rem;background:#0001;border-radius:1rem;overflow:hidden;margin-top:.4rem"><div id="upload-bar" [style.width.%]="upPct()" style="height:100%;background:var(--teal,#127);transition:width .2s"></div></div>
                @if (attempt() > 0) { <div class="small muted">{{ 'الشبكة ضعيفة شوية، بنحاول تاني من نفسنا…' | t:'The connection is shaky, trying again by ourselves…' }}</div> }
              </div> }
            @for (n of notes(); track n.id) { <div class="note ok" role="status" style="display:flex;justify-content:space-between;gap:.5rem"><span>{{ n.text }}</span><button class="btn ghost small" (click)="dismissNotes()">{{ 'تمام' | t:'OK' }}</button></div> }
          </section>
        }
        <section class="card">
          <div class="lec-head">
            <h2>{{ 'محاضراتك' | t:'Your lectures' }}</h2>
            @if (lectures().length) { <span class="pill">{{ lectures().length }}</span> }
          </div>
          @if (!loaded()) { <p class="muted pulse">{{ 'بنحمّل…' | t:'Loading…' }}</p> }
          @else if (lectures().length === 0) { <p class="muted">{{ 'لسه مفيش محاضرات. ارفع أول واحدة وهتظهر هنا.' | t:'No lectures yet. Upload your first one and it will show here.' }}</p> }
          @for (l of lectures(); track l.id) {
            <div class="lec">
              <i class="dot" [style.background]="dot(l)" [class.pulse]="busy(l)"></i>
              <div class="grow">
                <a class="t" [routerLink]="['/محاضرة', l.id]"><bdi>{{ l.title }}</bdi></a>
                <div class="small muted">{{ l.duration_min ? l.duration_min + (' دقيقة · ' | t:' min · ') : '' }}{{ mbv(l.bytes) }}</div>
                @if (l.error === 'similar_content') { <div class="small muted" style="color:var(--warn,#a60)">{{ l.error_ar }}</div> }
                @else if (l.error_ar) { <div class="small" style="color:var(--bad)">{{ l.error_ar }}</div> }
                @if (busy(l)) { <div class="small muted wait" style="display:flex;gap:.4rem;align-items:center;margin-top:.25rem"><i class="dot pulse"></i> {{ slow(l) ? ('لسه شغال، المحاضرات الطويلة بتاخد وقت أطول.' | t:'Still working, long lectures take longer.') : ('بنقرا محاضرتك ونجهّزها — عادة بتاخد من دقيقة لدقيقتين.' | t:'Reading your lecture and preparing it, usually one to two minutes.') }}</div> }
              </div>
              <span class="pill" [class]="'pill ' + tone(l)">{{ label(l) | t:enLabel(l) }}</span>
              @if (l.error === 'image_content_not_converted') { <button class="btn ghost small" (click)="retry(l, true)">{{ 'كمّل من غير الصور' | t:'Continue without the images' }}</button> }
              @else if (l.error === 'duplicate_content' || l.error === 'recording_too_long') { }
              @else if (l.status === 'failed' || l.status === 'needs_ai') { <button class="btn ghost small" (click)="retry(l)">{{ 'أعد المحاولة' | t:'Retry' }}</button> }
              <button class="btn ghost small" (click)="del(l)" aria-label="مسح">{{ 'مسح' | t:'Delete' }}</button>
            </div>
          }
        </section>
      </div>
      <aside style="display:grid;gap:1.2rem">
        <section class="card">
          <h3>{{ 'حسابك' | t:'Your account' }}</h3>
          <p style="margin:.2rem 0"><span class="pill" [class]="'pill ' + (m.access.state === 'locked' ? 'bad' : (m.access.state === 'active' || m.access.state === 'admin') ? 'ok' : 'warn')">{{ m.access.state === 'trial' ? ('تجربة' | t:'Trial') : m.access.state === 'active' ? ('مفعّل' | t:'Active') : m.access.state === 'admin' ? ('إدارة' | t:'Admin') : ('مقفول' | t:'Locked') }}</span>
            @if (m.access.days_left !== null && m.access.state !== 'locked') { <span class="small muted"> {{ 'باقي' | t:'Left:' }} {{ m.access.days_left }} {{ 'يوم' | t:'days' }}</span> }</p>
          <p class="small muted" style="margin:.4rem 0 0">{{ m.user.faculty | t:(m.user.faculty_id === 'other-medical' ? undefined : EN[m.user.faculty_id]) }} · {{ 'الفرقة' | t:'Year' }} {{ m.user.level }}</p>
        </section>
        <my-subjects></my-subjects>
        <section class="card">
          <h3>{{ 'المساحة' | t:'Storage' }}</h3>
          <div class="bar" role="progressbar" aria-label="المساحة المستخدمة" [attr.aria-valuenow]="pct()" aria-valuemin="0" aria-valuemax="100"><i [style.width.%]="pct()"></i></div>
          <p class="small" style="margin:.4rem 0 0">{{ mbv(m.storage.derived_bytes) }} {{ 'من' | t:'of' }} {{ mbv(m.storage.quota_bytes) }} · <b id="remain">{{ 'المتبقي' | t:'Remaining' }}: {{ mbv(max0(m.storage.quota_bytes - m.storage.derived_bytes - (m.storage.temp_bytes ?? 0))) }}</b></p>
          @if (pct() >= 80) {
            <p class="small" role="alert" id="quota-warn" style="margin:.4rem 0 0;color:var(--bad,#a40)">{{ pct() >= 100 ? ('المساحة امتلأت. امسح حاجة قديمة أو اطلب زيادة.' | t:'Storage is full. Delete something old or ask for more.') : ('قربت تخلّص مساحتك (80% أو أكتر).' | t:'You have used 80% or more of your storage.') }}</p>
            @if (quotaReq() === 'pending') { <p class="small muted" id="quota-pending">{{ 'طلبك وصل للإدارة وهيتراجع.' | t:'Your request reached the admin and will be reviewed.' }}</p> }
            @else { <button class="btn ghost small" id="quota-ask" (click)="askQuota()">{{ 'اطلب زيادة المساحة' | t:'Ask for more storage' }}</button> }
          }
          <p class="small muted" style="margin:.2rem 0 0">{{ 'بنحتفظ بالنص والملخص بس. الأصل بيتمسح بعد التحويل.' | t:'We keep only the text and the summary. The original is deleted after conversion.' }}</p>
        </section>
      </aside>
    </div>
  }`,
})
export class HomePage implements OnInit, OnDestroy {
  EN = EN_NAMES;
  api = inject(Api);
  lectures = signal<Card[]>([]); subjects = signal<{ id: number; name: string }[]>([]);
  loaded = signal(false); err = signal(''); note = signal(''); uploading = signal(''); over = signal(false);
  panelOpen = signal(false);
  recording = signal(false); secs = signal(0);
  upPct = signal(0); attempt = signal(0); notes = signal<{ id: number; text: string }[]>([]);
  cam = signal(false); shots = signal<Blob[]>([]); private camStream?: MediaStream;
  newSubject = ''; title = '';
  private timer: any; private rec?: MediaRecorder; private chunks: Blob[] = []; private tick: any;
  mbv = mb;
  max0(n: number) { return Math.max(0, n); }
  pct = computed(() => { const s = this.api.me()?.storage; return s ? Math.min(100, Math.round(100 * s.derived_bytes / s.quota_bytes)) : 0; });
  /** The admin's WhatsApp number as digits, or '' when the admin has not set one yet. */
  waDigits() { return (this.api.me()?.whatsapp_number ?? '').replace(/\D/g, ''); }
  /** The same number the way a student would type it into WhatsApp: +20 10 0000 0001. Empty until the admin sets it.
   *  The admin may store it as 01… or already with the country code (201…), so both shapes are handled. */
  waPretty() {
    const d = this.waDigits();
    if (d.length < 8) return '';
    const local = d.length === 12 && d.startsWith('20') ? d.slice(2) : d.replace(/^0/, '');
    return local.length === 10 ? `+20 ${local.slice(0, 2)} ${local.slice(2, 6)} ${local.slice(6)}` : `+${d}`;
  }
  wa() { const n = this.waDigits(); if (n.length < 8) return ''; return `https://wa.me/${n}?text=${encodeURIComponent('عايز أفتح حسابي في ذاكر معي')}`; }
  busy(l: Card) { return STATUS[l.status]?.busy ?? false; }
  slow(l: Card) { const t = Date.parse(l.created_at || ''); return !!t && Date.now() - t > 180000; }
  enLabel(l: Card) { return ({ queued: 'Queued', transcribing: 'Transcribing', converting: 'Converting to text', processing: 'Studying it', awaiting_approval: 'Waiting for admin approval', ready: 'Ready', failed: 'Failed', needs_ai: 'Waiting for AI' } as Record<string, string>)[l.status] ?? l.status; }
  label(l: Card) { return STATUS[l.status]?.label ?? l.status; }
  tone(l: Card) { return STATUS[l.status]?.tone ?? ''; }
  dot(l: Card) { const t = this.tone(l); return t === 'ok' ? 'var(--ok)' : t === 'bad' ? 'var(--bad)' : t === 'warn' ? 'var(--amber)' : 'var(--sky)'; }
  quotaReq = signal<string | null>(null);
  async askQuota() { try { await this.api.askQuota(); } catch { /* already pending is fine */ } this.quotaReq.set('pending'); }
  async ngOnInit() { await this.load(); if (!this.lectures().length) this.panelOpen.set(true); void this.loadRem(); this.schedule(); try { this.quotaReq.set((await this.api.quotaRequest()).status); } catch { /* optional */ } }
  ngOnDestroy() { this.stopCam(); clearTimeout(this.timer); clearInterval(this.tick); }
  vcode = ''; vErr = signal(''); vBusy = signal(false);
  async verify() { this.vBusy.set(true); this.vErr.set(''); try { await this.api.verifyPhone(this.vcode); await this.api.refresh(); await this.load(); } catch (e) { this.vErr.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); } this.vBusy.set(false); }
  vMsg = signal('');
  /** «حدّث الحالة» has to answer. A button that refreshes silently reads as broken, so say what the refresh found. */
  async recheck() {
    this.vBusy.set(true); this.vMsg.set('');
    try {
      await this.api.refresh();
      await this.load();
      const a = this.api.me()?.access;
      this.vMsg.set(a?.state === 'locked' && a?.reason === 'phone_unverified'
        ? 'لسه مستني تفعيل الإدارة. أول ما نتأكد من رقمك الحساب هيفتح لوحده، ومش محتاج تعمل حاجة تانية.'
        : 'تمام، الحساب مفتوح. جرّب تعمل أي حاجة تاني.');
    } catch {
      this.vMsg.set('مفيش اتصال بالسيرفر. جرّب تاني بعد شوية.');
    }
    this.vBusy.set(false);
  }
  rem = signal<{ today: number; overdue: number; cards_due: number; titles: string[] } | null>(null);
  hideRem() { localStorage.setItem('nb_rem_off', new Date().toDateString()); this.rem.set(null); }
  private async loadRem() { try { const r = await this.api.reminders(); if ((r.today || r.overdue || r.cards_due) && localStorage.getItem('nb_rem_off') !== new Date().toDateString()) this.rem.set(r); } catch { /* optional */ } }
  async load() {
    try {
      const [l, s] = await Promise.all([this.api.lectures(), this.api.subjects()]);
      this.lectures.set(l); this.subjects.set(s);
      this.api.notifications().then(n => this.notes.set(n)).catch(() => undefined);
    } catch { /* keep last known state */ }
    this.loaded.set(true);
  }
  private schedule() {
    this.timer = setTimeout(async () => {
      if (this.lectures().some(l => STATUS[l.status]?.busy)) { await this.load(); await this.api.refresh().catch(() => {}); }
      this.schedule();
    }, 3000);
  }
  async addSubject() {
    try { await this.api.addSubject(this.newSubject); this.newSubject = ''; this.err.set(''); await this.load(); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
  }
  pick(ev: Event) { const el = ev.target as HTMLInputElement; this.route(Array.from(el.files ?? [])); el.value = ''; }
  drop(ev: DragEvent) { ev.preventDefault(); this.over.set(false); this.route(Array.from(ev.dataTransfer?.files ?? [])); }
  /** Photos go together as one lecture; any other file keeps the single-file path. */
  route(files: File[]) {
    const imgs = files.filter(f => f.type.startsWith('image/')), other = files.filter(f => !f.type.startsWith('image/'));
    if (imgs.length) { this.sendImages(imgs, imgs.map(f => f.name)); return; }
    if (other[0]) this.send(other[0], other[0].name);
  }
  async sendImages(blobs: Blob[], names: string[]) {
    if (blobs.length > 10) { this.err.set('أقصى عدد صور في المرة الواحدة 10.'); return; }
    const fd = new FormData();
    fd.set('subject_id', String(this.subjects()[0].id)); fd.set('title', this.title || 'صور محاضرة'); fd.set('accept_loss', 'false');
    blobs.forEach((b, i) => fd.append('files', b, names[i] || `صورة${i + 1}.jpg`));
    this.err.set(''); this.note.set(''); this.uploading.set(`${blobs.length} صور`); this.upPct.set(0); this.attempt.set(0);
    try { const r = await this.api.uploadImages(fd, (p, a) => { this.upPct.set(p); this.attempt.set(a); }); if (r.duplicate) this.note.set(r.duplicate_ar ?? ''); this.title = ''; await this.load(); await this.api.refresh(); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.uploading.set('');
  }
  async dismissNotes() { this.notes.set([]); await this.api.readNotifications().catch(() => undefined); }
  async startCam() {
    try {
      this.camStream = await requestMedia('camera'); this.shots.set([]); this.cam.set(true);
      setTimeout(() => { const v = document.getElementById('camv') as HTMLVideoElement | null; if (v) { v.srcObject = this.camStream!; v.play().catch(() => {}); } }, 0);
    } catch (e) { this.err.set(mediaErrorMessage(e, 'camera')); }
  }
  shot() {
    const v = document.getElementById('camv') as HTMLVideoElement | null;
    if (!v || !v.videoWidth || this.shots().length >= 10) return;
    const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext('2d')!.drawImage(v, 0, 0);
    c.toBlob(b => { if (b) this.shots.update(x => [...x, b]); }, 'image/jpeg', 0.85);
  }
  async finishShots() { const b = this.shots(); this.stopCam(); if (b.length) await this.sendImages(b, b.map((_, i) => `صورة${i + 1}.jpg`)); }
  stopCam() { this.camStream?.getTracks().forEach(t => t.stop()); this.camStream = undefined; this.cam.set(false); this.shots.set([]); }
  async send(file: Blob, name: string, acceptLoss = false) {
    const fd = new FormData();
    // Only a title the student typed is sent; otherwise the server uses the file's own name, so a title never gets a
    // subject number or any other prefix glued to it.
    fd.set('subject_id', String(this.subjects()[0].id)); fd.set('title', this.title);
    fd.set('accept_loss', String(acceptLoss)); fd.set('file', file, name);
    this.err.set(''); this.note.set(''); this.uploading.set(name); this.upPct.set(0); this.attempt.set(0);
    const seen = new Set(this.lectures().map(l => l.id));
    try { const r = await this.api.upload(fd, (p, a) => { this.upPct.set(p); this.attempt.set(a); }); if (r.duplicate) this.note.set(r.duplicate_ar ?? ''); this.title = ''; await this.load(); await this.api.refresh(); }
    catch (e) {
      // One failure gets one message: a rejected upload can leave a lecture row behind, and that row already carries the
      // reason and its retry button, so the banner stays quiet instead of saying the same thing a second time.
      const msg = e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.';
      try { await this.load(); } catch { /* the list keeps its old rows; the banner still reports the failure */ }
      const row = this.lectures().find(l => !seen.has(l.id) && (l.error || l.status === 'failed' || l.status === 'needs_ai'));
      this.err.set(row ? '' : msg);
    }
    this.uploading.set('');
  }
  async startRec() {
    try {
      const s = await requestMedia('mic');
      this.rec = new MediaRecorder(s); this.chunks = [];
      this.rec.ondataavailable = e => this.chunks.push(e.data);
      this.rec.onstop = () => { s.getTracks().forEach(t => t.stop()); const type = this.rec!.mimeType || 'audio/webm'; this.send(new Blob(this.chunks, { type }), 'تسجيل.' + (type.includes('mp4') ? 'm4a' : 'webm')); };
      this.rec.start(); this.recording.set(true); this.secs.set(0);
      this.tick = setInterval(() => this.secs.update(x => x + 1), 1000);
    } catch (e) { this.err.set(mediaErrorMessage(e, 'mic')); }
  }
  stopRec() { this.rec?.stop(); this.recording.set(false); clearInterval(this.tick); }
  async retry(l: Card, acceptLoss = false) { try { await this.api.retry(l.id, acceptLoss); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); } }
  async del(l: Card) {
    if (!confirm(`مسح «${l.title}» نهائيًا؟ الملخص والنص والمحادثة هيتمسحوا.`)) return;
    await this.api.remove(l.id); await this.load(); await this.api.refresh();
  }
}


