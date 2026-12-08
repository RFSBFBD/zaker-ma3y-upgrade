import { Component, inject, signal, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { T, EN_NAMES } from '../i18n';
import { Api, ApiError } from '../api';
import { Logo } from '../logo';

const CSS = `
  .wrap{display:grid;grid-template-columns:1.05fr 1fr;gap:2rem;align-items:start;margin-top:1rem}
  .hero{padding:1rem .5rem}
  .hero h1{font-size:var(--fs-6)}
  .hero h1 em{font-style:normal;white-space:nowrap;text-decoration-line:underline;
    text-decoration-color:var(--amber);text-decoration-thickness:.1em;
    text-underline-offset:.16em;text-decoration-skip-ink:auto}
  .steps{display:grid;gap:.8rem;margin:1.5rem 0;padding:0;list-style:none}
  .steps li{display:flex;gap:.8rem;align-items:flex-start}
  .steps b{flex:none;width:2rem;height:2rem;border-radius:50%;display:grid;place-items:center;color:#fff}
  .two{display:grid;grid-template-columns:1fr 1fr;gap:.8rem}
  .links{display:grid;gap:.45rem;justify-items:center;margin-top:.9rem;text-align:center}
  .links p{margin:0}
  .wrap>*,.two>*{min-width:0}
  @media (max-width:820px){.wrap{grid-template-columns:minmax(0,1fr)}.two{grid-template-columns:minmax(0,1fr)}}
`;

@Component({
  selector: 'login-page',
  imports: [FormsModule, RouterLink, Logo, T],
  styles: [CSS],
  template: `
  <div class="wrap">
    <section class="hero">
      <nb-logo [size]="56" />
      <h1>{{ 'سجّل المحاضرة.' | t:'Record the lecture.' }} <em>{{ 'ذاكر معي' | t:"Zaker Ma'aya" }}</em> {{ 'يذاكرها معاك.' | t:'studies it with you.' }}</h1>
      <p class="muted">{{ 'بعد ما التسجيل يخلص بتلاقي ملخص وشرح وخريطة محتوى وأسئلة، وكلها مربوطة بمكانها في المحاضرة.' | t:'When the recording ends you get a summary, an explanation, a concept map and questions, each linked to where it comes from in the lecture.' }}</p>
    </section>
    <form class="card" (ngSubmit)="go()" autocomplete="on">
      <h2>{{ 'تسجيل الدخول' | t:'Sign in' }}</h2>
      <div class="field"><label for="p">{{ 'رقم الموبايل' | t:'Mobile number' }}</label><input id="p" name="phone" [(ngModel)]="phone" inputmode="tel" autocomplete="tel" dir="ltr" required></div>
      <div class="field"><label for="w">{{ 'كلمة السر' | t:'Password' }}</label><input id="w" name="pw" type="password" [(ngModel)]="pw" autocomplete="current-password" required></div>
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      <button class="btn teal" [disabled]="busy()" style="width:100%">{{ busy() ? ('بندخلك…' | t:'Logging you in…') : ('دخول' | t:'Log in') }}</button>
      <div class="links">
        <p class="small"><a routerLink="/نسيت-كلمة-السر" id="forgot">{{ 'نسيت كلمة السر؟' | t:'Forgot your password?' }}</a></p>
        <p class="small muted">{{ 'لسه معندكش حساب؟' | t:'No account yet?' }} <a routerLink="/signup">{{ 'سجّل مجانًا' | t:'Sign up free' }}</a></p>
      </div>
    </form>
  </div>`,
})
export class LoginPage {
  EN = EN_NAMES;
  private api = inject(Api); private router = inject(Router);
  phone = ''; pw = ''; busy = signal(false); err = signal('');
  async go() {
    this.busy.set(true); this.err.set('');
    try { await this.api.login({ phone: this.phone, password: this.pw }); this.router.navigate(['/الرئيسية']); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}

@Component({
  selector: 'signup-page',
  imports: [FormsModule, RouterLink, Logo, T],
  styles: [CSS],
  template: `
  <div class="wrap">
    <section class="hero">
      <nb-logo [size]="56" />
      <h1>{{ 'ابدأ' | t:'Start' }} <em>{{ '3 أيام تجربة' | t:'a 3-day trial' }}</em> {{ 'من غير فلوس.' | t:'at no cost.' }}</h1>
      <ol class="steps">
        <li><b style="background:var(--teal)">1</b><span>{{ 'قولنا كليتك وفرقتك عشان الشرح يطلع على مستواك.' | t:'Tell us your faculty and year so the explanations fit your level.' }}</span></li>
        <li><b style="background:var(--coral)">2</b><span>{{ 'ارفع تسجيل أو ملف، وكمّل مذاكرتك. المعالجة بتحصل في الخلفية.' | t:'Upload a recording or a file and keep studying. Processing happens in the background.' }}</span></li>
        <li><b style="background:var(--plum)">3</b><span>{{ 'افتح الملخص والخريطة واسأل في اللي مش فاهمه.' | t:'Open the summary and the map and ask about what you do not understand.' }}</span></li>
      </ol>
      <div class="note">{{ 'الأصل بيتمسح بعد ما التحويل يتأكد. بنحتفظ بالنص المحوَّل والملخص بس، وبيتحسبوا من مساحتك.' | t:'The original is deleted once conversion is verified. We keep only the converted text and the summary, and they count toward your storage.' }}</div>
    </section>
    <form class="card" (ngSubmit)="go()">
      <h2>{{ 'حساب جديد' | t:'New account' }}</h2>
      <div class="field"><label for="n">{{ 'الاسم' | t:'Name' }}</label><input id="n" name="n" [(ngModel)]="f.name" autocomplete="name" required></div>
      <div class="field">
        <label for="p">{{ 'رقم الموبايل (واتساب)' | t:'Mobile number (WhatsApp)' }}</label>
        <input id="p" name="p" [(ngModel)]="f.phone" (ngModelChange)="onlyPhoneDigits($event)" inputmode="tel" autocomplete="tel" dir="ltr" placeholder="+201012345678" maxlength="16" required>
        <p class="small muted">{{ 'حط رقم عليه واتساب. أرقام إنجليزي بس، ورقم مصري (+20 أو 01…).' | t:'Use a number that has WhatsApp on it. Latin digits only, and an Egyptian number (+20 or 01…).' }}</p>
      </div>
      <div class="field"><label for="w">{{ 'كلمة السر (٨ حروف على الأقل)' | t:'Password (at least 8 characters)' }}</label><input id="w" name="w" type="password" [(ngModel)]="f.password" autocomplete="new-password" required></div>
      <div class="field"><label for="c">{{ 'الكلية' | t:'Faculty' }}</label>
        <select id="c" name="c" [(ngModel)]="f.faculty_id">@for (x of faculties(); track x.id) { <option [value]="x.id">{{ x.name | t:EN[x.id] }}</option> }</select></div>
      @if (isOther()) { <div class="field"><label for="o">{{ 'اسم الكلية أو التخصص' | t:'Faculty or specialty name' }}</label><input id="o" name="o" [(ngModel)]="f.faculty_other"></div> }
      <div class="two">
        <div class="field"><label for="l">{{ 'الفرقة' | t:'Year' }}</label><select id="l" name="l" [(ngModel)]="f.level">@for (x of levels(); track x) { <option [ngValue]="x">{{ x }}</option> }</select></div>
        <div class="field"><label for="s">{{ 'المرحلة' | t:'Stage' }}</label><select id="s" name="s" [(ngModel)]="f.stage">@for (x of stages(); track x.id) { <option [value]="x.id">{{ x.name | t:EN[x.id] }}</option> }</select></div>
      </div>
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      <button class="btn teal" [disabled]="busy()" style="width:100%">{{ busy() ? ('بنجهّز حسابك…' | t:'Setting up your account…') : ('ابدأ التجربة' | t:'Start the trial') }}</button>
      <p class="small muted">{{ 'عندك حساب؟' | t:'Have an account?' }} <a routerLink="/login">{{ 'دخول' | t:'Log in' }}</a></p>
    </form>
  </div>`,
})
export class SignupPage implements OnInit {
  EN = EN_NAMES;
  private api = inject(Api); private router = inject(Router);
  f: any = { name: '', phone: '', password: '', faculty_id: 'human-medicine', faculty_other: '', level: 1, stage: 'basic' };
  faculties = signal<{ id: string; name: string; free_text: boolean }[]>([]);
  stages = signal<{ id: string; name: string }[]>([]);
  levels = signal<number[]>([]);
  busy = signal(false); err = signal('');
  isOther() { return !!this.faculties().find(x => x.id === this.f.faculty_id)?.free_text; }
  /** The field keeps digits and at most one leading +, so a letter can never reach the server from this form. The server
   *  still decides whether the number is a real Egyptian mobile: this is only about not letting typos through. */
  onlyPhoneDigits(v: string) {
    const clean = (v || '').replace(/[^\d+]/g, '').replace(/(.)\+/g, '$1');
    if (clean !== v) this.f.phone = clean;
  }
  async ngOnInit() {
    const m = await this.api.meta();
    this.faculties.set(m.faculties); this.stages.set(m.stages); this.levels.set(m.levels);
    if (m.faculties.length) this.f.faculty_id = m.faculties[0].id;
  }
  async go() {
    this.busy.set(true); this.err.set('');
    try { await this.api.signup({ ...this.f, faculty_other: this.isOther() ? this.f.faculty_other : null }); this.router.navigate(['/الرئيسية']); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}


@Component({
  selector: 'forgot-page',
  imports: [FormsModule, RouterLink, Logo, T],
  styles: [CSS],
  template: `
  <div class="wrap">
    <section class="hero">
      <nb-logo [size]="56" />
      <h1>{{ 'استرجاع كلمة السر' | t:'Recover your password' }}</h1>
      <p class="muted">{{ 'كلّم الدعم واطلب كود استرجاع. الأدمن بيديك كود من 8 أرقام صالح 30 دقيقة ويتستخدم مرة واحدة. اكتب الكود هنا واختار كلمة سر جديدة.' | t:'Contact support and ask for a recovery code. The admin gives you an 8-digit code, valid for 30 minutes and usable once. Enter it here and choose a new password.' }}</p>
    </section>
    <form class="card" (ngSubmit)="go()">
      <h2>{{ 'كلمة سر جديدة' | t:'New password' }}</h2>
      <div class="field"><label for="p">{{ 'رقم الموبايل' | t:'Mobile number' }}</label><input id="p" name="phone" [(ngModel)]="phone" inputmode="tel" autocomplete="tel" dir="ltr" required></div>
      <div class="field"><label for="c">{{ 'كود الاسترجاع' | t:'Recovery code' }}</label><input id="c" name="code" [(ngModel)]="code" inputmode="numeric" dir="ltr" autocomplete="one-time-code" required></div>
      <div class="field"><label for="w">{{ 'كلمة السر الجديدة' | t:'New password' }}</label><input id="w" name="pw" type="password" [(ngModel)]="pw" autocomplete="new-password" required></div>
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      @if (done()) { <div class="note" role="status" id="resetok">{{ 'اتغيرت كلمة السر. ادخل بيها دلوقتي.' | t:'Password changed. You can log in now.' }}</div> }
      <button class="btn teal" [disabled]="busy()" style="width:100%">{{ 'تغيير كلمة السر' | t:'Change password' }}</button>
      <p class="small"><a routerLink="/login">{{ 'رجوع للدخول' | t:'Back to log in' }}</a></p>
    </form>
  </div>`,
})
export class ForgotPage {
  private api = inject(Api);
  phone = ''; code = ''; pw = ''; busy = signal(false); err = signal(''); done = signal(false);
  async go() {
    this.busy.set(true); this.err.set(''); this.done.set(false);
    try { await this.api.resetPassword({ phone: this.phone, code: this.code, new_password: this.pw }); this.done.set(true); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}


