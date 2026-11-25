import { Component, computed, inject, OnDestroy, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, ApiError, Card, mb, STATUS } from '../api';

@Component({
  selector: 'home-page',
  imports: [FormsModule, RouterLink],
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
    .locked{background:linear-gradient(135deg,#fff4e0,#fde2d6);border-color:#f0b9a5}
    .rec{display:inline-flex;gap:.5rem;align-items:center}
    .recdot{width:12px;height:12px;border-radius:50%;background:var(--coral)}
  `],
  template: `
  @if (api.me(); as m) {
    @if (m.access.state === 'locked') {
      <section class="card locked">
        <h2>الحساب مقفول</h2>
        <p>{{ m.access.reason === 'trial_ended' ? 'التجربة خلصت.' : m.access.reason === 'subscription_ended' ? 'الاشتراك خلص.' : 'الحساب مقفول من الإدارة.' }} المحاضرات القديمة لسه موجودة وتقدر تمسحها. لفتح الحساب كلمنا على واتساب.</p>
        @if (wa(); as link) { <a class="btn teal" [href]="link" target="_blank" rel="noopener">افتح واتساب</a> }
        @else { <p class="small muted">رقم التواصل لسه متظبطش من الإدارة. جرّب تتواصل معاهم بأي طريقة تانية.</p> }
      </section>
    }
    <div class="grid" [style.margin-top.rem]="1">
      <div style="display:grid;gap:1.2rem">
        @if (m.access.state !== 'locked') {
          <section class="card">
            <h2>محاضرة جديدة</h2>
            @if (subjects().length === 0) {
              <div class="row"><div class="field grow" style="margin:0"><label for="sn">اسم المادة</label><input id="sn" [(ngModel)]="newSubject" placeholder="مثال: تشريح"></div>
              <button class="btn teal" (click)="addSubject()" style="align-self:end">إضافة</button></div>
              @if (m.access.state === 'trial') { <p class="small muted">التجربة بتسمح بمادة واحدة.</p> }
            } @else {
              <div class="field"><label for="ti">العنوان (اختياري)</label><input id="ti" [(ngModel)]="title"></div>
              <div class="drop" [class.on]="over()" (dragover)="$event.preventDefault();over.set(true)" (dragleave)="over.set(false)" (drop)="drop($event)">
                <p style="margin:.2rem 0 .8rem">اسحب ملف هنا أو اختار: صوت أو نص أو PDF فيه نص.</p>
                <div class="row" style="justify-content:center">
                  <label class="btn ghost" tabindex="0">اختار ملف<input type="file" hidden accept="audio/*,.pdf,.txt,.md" (change)="pick($event)"></label>
                  @if (!recording()) { <button class="btn coral" (click)="startRec()">سجّل دلوقتي</button> }
                  @else { <button class="btn" (click)="stopRec()"><span class="rec"><i class="recdot pulse"></i>وقّف ({{ secs() }}ث)</span></button> }
                </div>
                <p class="small muted" style="margin:.8rem 0 0">الملخص بيتعمل بعد ما التسجيل يخلص. تقدر تكمّل تتصفح وهو شغال.</p>
              </div>
            }
            @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
            @if (uploading()) { <div class="note pulse" role="status">بنرفع «{{ uploading() }}»… تقدر تكمّل في الصفحة.</div> }
          </section>
        }
        <section class="card">
          <h2>محاضراتك</h2>
          @if (!loaded()) { <p class="muted pulse">بنحمّل…</p> }
          @else if (lectures().length === 0) { <p class="muted">لسه مفيش محاضرات. ارفع أول واحدة وهتظهر هنا.</p> }
          @for (l of lectures(); track l.id) {
            <div class="lec">
              <i class="dot" [style.background]="dot(l)" [class.pulse]="busy(l)"></i>
              <div class="grow">
                <a class="t" [routerLink]="['/محاضرة', l.id]">{{ l.title }}</a>
                <div class="small muted">{{ l.duration_min ? l.duration_min + ' دقيقة · ' : '' }}{{ mbv(l.bytes) }}</div>
                @if (l.error_ar) { <div class="small" style="color:var(--bad)">{{ l.error_ar }}</div> }
              </div>
              <span class="pill" [class]="'pill ' + tone(l)">{{ label(l) }}</span>
              @if (l.error === 'image_content_not_converted') { <button class="btn ghost small" (click)="retry(l, true)">كمّل من غير الصور</button> }
              @else if (l.status === 'failed' || l.status === 'needs_ai') { <button class="btn ghost small" (click)="retry(l)">أعد المحاولة</button> }
              <button class="btn ghost small" (click)="del(l)" aria-label="مسح">مسح</button>
            </div>
          }
        </section>
      </div>
      <aside style="display:grid;gap:1.2rem">
        <section class="card">
          <h3>حسابك</h3>
          <p style="margin:.2rem 0"><span class="pill" [class]="'pill ' + (m.access.state === 'locked' ? 'bad' : m.access.state === 'active' ? 'ok' : 'warn')">{{ m.access.state === 'trial' ? 'تجربة' : m.access.state === 'active' ? 'مفعّل' : 'مقفول' }}</span>
            @if (m.access.days_left !== null && m.access.state !== 'locked') { <span class="small muted"> باقي {{ m.access.days_left }} يوم</span> }</p>
          <p class="small muted" style="margin:.4rem 0 0">{{ m.user.faculty }} · الفرقة {{ m.user.level }}</p>
        </section>
        <section class="card">
          <h3>المساحة</h3>
          <div class="bar" role="progressbar" aria-label="المساحة المستخدمة" [attr.aria-valuenow]="pct()" aria-valuemin="0" aria-valuemax="100"><i [style.width.%]="pct()"></i></div>
          <p class="small" style="margin:.4rem 0 0">{{ mbv(m.storage.derived_bytes) }} من {{ mbv(m.storage.quota_bytes) }}</p>
          <p class="small muted" style="margin:.2rem 0 0">بنحتفظ بالنص والملخص بس. الأصل بيتمسح بعد التحويل.</p>
        </section>
      </aside>
    </div>
  }`,
})
export class HomePage implements OnInit, OnDestroy {
  api = inject(Api);
  lectures = signal<Card[]>([]); subjects = signal<{ id: number; name: string }[]>([]);
  loaded = signal(false); err = signal(''); uploading = signal(''); over = signal(false);
  recording = signal(false); secs = signal(0);
  newSubject = ''; title = '';
  private timer: any; private rec?: MediaRecorder; private chunks: Blob[] = []; private tick: any;
  mbv = mb;
  pct = computed(() => { const s = this.api.me()?.storage; return s ? Math.min(100, Math.round(100 * s.derived_bytes / s.quota_bytes)) : 0; });
  wa() { const n = (this.api.me()?.whatsapp_number ?? '').replace(/\D/g, ''); if (n.length < 8) return ''; return `https://wa.me/${n}?text=${encodeURIComponent('عايز أفتح حسابي في نبراس')}`; }
  busy(l: Card) { return STATUS[l.status]?.busy ?? false; }
  label(l: Card) { return STATUS[l.status]?.label ?? l.status; }
  tone(l: Card) { return STATUS[l.status]?.tone ?? ''; }
  dot(l: Card) { const t = this.tone(l); return t === 'ok' ? 'var(--ok)' : t === 'bad' ? 'var(--bad)' : t === 'warn' ? 'var(--amber)' : 'var(--sky)'; }
  async ngOnInit() { await this.load(); this.schedule(); }
  ngOnDestroy() { clearTimeout(this.timer); clearInterval(this.tick); }
  async load() {
    try {
      const [l, s] = await Promise.all([this.api.lectures(), this.api.subjects()]);
      this.lectures.set(l); this.subjects.set(s);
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
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصل خطأ'); }
  }
  pick(ev: Event) { const f = (ev.target as HTMLInputElement).files?.[0]; if (f) this.send(f, f.name); (ev.target as HTMLInputElement).value = ''; }
  drop(ev: DragEvent) { ev.preventDefault(); this.over.set(false); const f = ev.dataTransfer?.files?.[0]; if (f) this.send(f, f.name); }
  async send(file: Blob, name: string, acceptLoss = false) {
    const fd = new FormData();
    fd.set('subject_id', String(this.subjects()[0].id)); fd.set('title', this.title || name.replace(/\.[^.]+$/, ''));
    fd.set('accept_loss', String(acceptLoss)); fd.set('file', file, name);
    this.err.set(''); this.uploading.set(name);
    try { await this.api.upload(fd); this.title = ''; await this.load(); await this.api.refresh(); }
    catch (e) {
      this.err.set(e instanceof ApiError ? e.message : 'الرفع فشل. اتأكد من النت وحاول تاني.');
    }
    this.uploading.set('');
  }
  async startRec() {
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      this.rec = new MediaRecorder(s); this.chunks = [];
      this.rec.ondataavailable = e => this.chunks.push(e.data);
      this.rec.onstop = () => { s.getTracks().forEach(t => t.stop()); const type = this.rec!.mimeType || 'audio/webm'; this.send(new Blob(this.chunks, { type }), 'تسجيل.' + (type.includes('mp4') ? 'm4a' : 'webm')); };
      this.rec.start(); this.recording.set(true); this.secs.set(0);
      this.tick = setInterval(() => this.secs.update(x => x + 1), 1000);
    } catch { this.err.set('مقدرناش نفتح الميكروفون. اسمح بالوصول من إعدادات المتصفح.'); }
  }
  stopRec() { this.rec?.stop(); this.recording.set(false); clearInterval(this.tick); }
  async retry(l: Card, acceptLoss = false) { try { await this.api.retry(l.id, acceptLoss); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصل خطأ'); } }
  async del(l: Card) {
    if (!confirm(`مسح «${l.title}» نهائيًا؟ الملخص والنص والمحادثة هيتمسحوا.`)) return;
    await this.api.remove(l.id); await this.load(); await this.api.refresh();
  }
}
