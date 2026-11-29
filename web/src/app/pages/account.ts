import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { T, EN_NAMES } from '../i18n';
import { Api, ApiError } from '../api';

@Component({
  selector: 'account-page',
  imports: [FormsModule, T],
  styles: [`
    .stack{display:grid;gap:1.2rem;max-width:620px;margin:1rem auto}
    .two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:.8rem}
    @media (max-width:520px){.two{grid-template-columns:minmax(0,1fr)}}
    .danger{border-color:#e3a6a0}
    .ok{color:var(--ok,#1b7a4b);margin:.6rem 0}
  `],
  template: `
  @if (api.me(); as m) {
  <div class="stack">
    <form class="card" (ngSubmit)="saveProfile()">
      <h2>{{ 'بياناتي' | t:'My details' }}</h2>
      <div class="field"><label for="an">{{ 'الاسم' | t:'Name' }}</label><input id="an" name="n" [(ngModel)]="f.name" required></div>
      <div class="field"><label>{{ 'رقم الموبايل' | t:'Mobile number' }}</label><div class="muted">{{ 'مش بيتغيّر من هنا: هو هوية الحساب.' | t:'Cannot be changed here: it is the account identity.' }}</div></div>
      <div class="field"><label for="ac">{{ 'الكلية' | t:'Faculty' }}</label>
        <select id="ac" name="c" [(ngModel)]="f.faculty_id">@for (x of faculties(); track x.id) { <option [value]="x.id">{{ x.name | t:EN[x.id] }}</option> }</select></div>
      @if (isOther()) { <div class="field"><label for="ao">{{ 'اسم الكلية أو التخصص' | t:'Faculty or specialty name' }}</label><input id="ao" name="o" [(ngModel)]="f.faculty_other"></div> }
      <div class="two">
        <div class="field"><label for="al">{{ 'الفرقة' | t:'Year' }}</label><select id="al" name="l" [(ngModel)]="f.level">@for (x of levels(); track x) { <option [ngValue]="x">{{ x }}</option> }</select></div>
        <div class="field"><label for="as">{{ 'المرحلة' | t:'Stage' }}</label><select id="as" name="s" [(ngModel)]="f.stage">@for (x of stages(); track x.id) { <option [value]="x.id">{{ x.name | t:EN[x.id] }}</option> }</select></div>
      </div>
      @if (pErr()) { <div class="err" role="alert">{{ pErr() }}</div> }
      @if (pOk()) { <div class="ok" role="status">{{ pOk() }}</div> }
      <button class="btn teal">{{ 'حفظ البيانات' | t:'Save details' }}</button>
    </form>

    @if (usage(); as u) {
      <section class="card" data-ai-usage>
        <h2>{{ 'استهلاكي النهارده من الذكاء الاصطناعي' | t:'My AI use today' }}</h2>
        @if (u.blocked) { <p class="err" role="alert">{{ 'الذكاء الاصطناعي متوقف على حسابك من الإدارة.' | t:'AI is switched off on your account by the admin.' }}</p> }
        @else if (!u.ai_enabled) { <p class="note">{{ 'الذكاء الاصطناعي متوقف حاليًا من الإدارة.' | t:'AI is currently switched off by the admin.' }}</p> }
        <p data-req>{{ 'الطلبات:' | t:'Requests:' }} <b>{{ u.requests_used }}</b>@if (u.requests_limit) { / <b>{{ u.requests_limit }}</b> ({{ 'باقي' | t:'left' }} {{ u.requests_limit - u.requests_used > 0 ? u.requests_limit - u.requests_used : 0 }}) } @else { <span class="muted">{{ '(من غير حد يومي)' | t:'(no daily limit)' }}</span> }</p>
        @if (u.tokens_limit) { <p data-tok>{{ 'الاستهلاك:' | t:'Usage:' }} <b>{{ u.tokens_used }}</b> / <b>{{ u.tokens_limit }}</b></p> }
        @if (u.trial_questions_left !== null) { <p data-trial>{{ 'أسئلة الشات الباقية في التجربة:' | t:'Chat questions left in the trial:' }} <b>{{ u.trial_questions_left }}</b></p> }
        <p class="small muted">{{ 'الإجابات اللي جت من الأجوبة المحفوظة النهارده (من غير ما تتحسب عليك):' | t:'Answers served from saved answers today (not counted against you):' }} {{ u.answers_from_cache_today }} · {{ 'بيتصفّر الساعة' | t:'resets at' }} <span dir="ltr">{{ u.resets_at.slice(11, 16) }} UTC</span></p>
      </section>
    }

    <form class="card" (ngSubmit)="changePw()">
      <h2>{{ 'تغيير كلمة السر' | t:'Change password' }}</h2>
      <div class="field"><label for="cp">{{ 'كلمة السر الحالية' | t:'Current password' }}</label><input id="cp" name="cp" type="password" [(ngModel)]="cur" autocomplete="current-password"></div>
      <div class="field"><label for="np">{{ 'كلمة السر الجديدة (٨ حروف على الأقل)' | t:'New password (at least 8 characters)' }}</label><input id="np" name="np" type="password" [(ngModel)]="nw" autocomplete="new-password"></div>
      @if (wErr()) { <div class="err" role="alert">{{ wErr() }}</div> }
      @if (wOk()) { <div class="ok" role="status">{{ wOk() }}</div> }
      <button class="btn teal">{{ 'غيّر كلمة السر' | t:'Change password' }}</button>
      <p class="small muted">{{ 'بعد التغيير بتخرج من أي جهاز تاني.' | t:'After the change you are logged out of every other device.' }}</p>
    </form>

    @if (m.user.role !== 'admin') {
    <form class="card danger" (ngSubmit)="del()">
      <h2>{{ 'مسح الحساب' | t:'Delete account' }}</h2>
      <p>{{ 'الحساب هيتقفل فورًا ومش هتقدر تدخل. بياناتك (المحاضرات والنصوص والملخصات والمحادثات والتقدم) بتتحفظ 15 يوم، وفي المدة دي الإدارة تقدر ترجّع حسابك لو كلّمتهم. بعد 15 يوم بتتمسح نهائيًا ومش بتترجع.' | t:'The account is locked right away and you cannot log in. Your data (lectures, texts, summaries, chats and progress) is kept for 15 days, and in that time the admins can restore your account if you contact them. After 15 days it is erased for good and cannot be recovered.' }}</p>
      <p class="small muted">{{ 'هنحتفظ بقيمة مشفّرة من رقم موبايلك مع تواريخ التجربة بس، عشان مسح الحساب والتسجيل من جديد ما يبدأش تجربة جديدة. مفيش اسم ولا محتوى بيتحفظ.' | t:'We keep only an encoded value of your mobile number with the trial dates, so deleting and signing up again does not start a new trial. No name or content is kept.' }}</p>
      <div class="field"><label for="dp">{{ 'كلمة السر' | t:'Password' }}</label><input id="dp" name="dp" type="password" [(ngModel)]="delPw" autocomplete="current-password"></div>
      <div class="field"><label for="dc">{{ 'اكتب «احذف حسابي» للتأكيد' | t:'Type «احذف حسابي» to confirm' }}</label><input id="dc" name="dc" [(ngModel)]="delConfirm"></div>
      @if (dErr()) { <div class="err" role="alert">{{ dErr() }}</div> }
      <button class="btn coral" [disabled]="busy()">{{ 'مسح الحساب' | t:'Delete account' }}</button>
    </form>
    }
  </div>
  }`,
})
export class AccountPage implements OnInit {
  EN = EN_NAMES;
  api = inject(Api); private router = inject(Router);
  faculties = signal<{ id: string; name: string; free_text: boolean }[]>([]); stages = signal<{ id: string; name: string }[]>([]); levels = signal<number[]>([]);
  f = { name: '', faculty_id: '', faculty_other: '', level: 1, stage: '' };
  cur = ''; nw = ''; delPw = ''; delConfirm = '';
  pErr = signal(''); pOk = signal(''); wErr = signal(''); wOk = signal(''); dErr = signal(''); busy = signal(false);
  isOther() { return !!this.faculties().find(x => x.id === this.f.faculty_id)?.free_text; }
  usage = signal<import('../api').AiUsage | null>(null);
  async ngOnInit() {
    this.api.aiUsage().then(u => this.usage.set(u)).catch(() => undefined);
    const m = this.api.me()!; this.f = { name: m.user.name, faculty_id: m.user.faculty_id, faculty_other: '', level: m.user.level, stage: m.user.stage };
    try { const x = await this.api.meta(); this.faculties.set(x.faculties); this.stages.set(x.stages); this.levels.set(x.levels); } catch { this.pErr.set('مقدرناش نحمّل قايمة الكليات.'); }
  }
  async saveProfile() {
    this.pErr.set(''); this.pOk.set('');
    try { await this.api.updateProfile({ ...this.f, faculty_other: this.isOther() ? this.f.faculty_other : null }); this.pOk.set('اتحفظت بياناتك.'); }
    catch (e) { this.pErr.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
  }
  async changePw() {
    this.wErr.set(''); this.wOk.set('');
    try { await this.api.changePassword(this.cur, this.nw); this.cur = this.nw = ''; this.wOk.set('اتغيّرت كلمة السر.'); }
    catch (e) { this.wErr.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
  }
  async del() {
    this.dErr.set(''); this.busy.set(true);
    try { await this.api.deleteAccount(this.delPw, this.delConfirm); this.router.navigate(['/دخول']); }
    catch (e) { this.dErr.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.busy.set(false);
  }
}
