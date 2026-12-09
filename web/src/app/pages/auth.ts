import { Component, OnInit, ViewEncapsulation, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { T, EN_NAMES, Prefs } from '../i18n';
import { Api, ApiError } from '../api';
import { Logo } from '../logo';

/**
 * ستايل واحد للصفحات التلاتة (دخول، حساب جديد، استرجاع). متكتوب تحت .auth عشان يشتغل على
 * المحتوى اللي بيتحط جوه الإطار، وViewEncapsulation.None هي اللي بتخلّيه يوصل له.
 */
const CSS = `
  .auth{display:grid;grid-template-columns:minmax(0,1fr);gap:0;width:100%;max-width:1000px;margin:1rem auto 1.6rem;
    background:var(--card);border:1px solid var(--line);border-radius:var(--r);overflow:hidden;box-shadow:var(--shadow-2)}
  @media (min-width:900px){.auth{grid-template-columns:minmax(0,1fr) minmax(0,.92fr)}}

  .auth .pane{width:100%;max-width:28rem;margin-inline:auto;padding:1.5rem 1.1rem 2.2rem;display:grid;align-content:start}
  @media (min-width:900px){.auth .pane{padding:2rem 2.2rem 2.4rem}}

  .auth .brand{display:inline-flex;align-items:center;gap:.45rem;font-weight:800;font-size:var(--fs-3);
    color:var(--ink);text-decoration:none;margin-bottom:1.15rem;justify-self:start}
  .auth .brand:hover{color:var(--teal2)}

  /* المسارين: واحد للحساب اللي موجود، وواحد لحساب جديد */
  .auth .tabs{display:grid;grid-template-columns:1fr 1fr;gap:.15rem;padding:.2rem;background:var(--surface-2);
    border:1px solid var(--line);border-radius:var(--r-pill);margin-bottom:1.1rem}
  .auth .tabs a{display:grid;place-items:center;min-height:40px;border-radius:var(--r-pill);color:var(--ink2);
    text-decoration:none;font-size:var(--fs-2);font-weight:700;transition:background .18s ease,color .18s ease}
  .auth .tabs a.on{background:var(--card);color:var(--ink);box-shadow:0 1px 2px rgba(0,0,0,.12)}
  .auth .tabs a:focus-visible{outline:2px solid var(--focus);outline-offset:2px}

  .auth h1{font-size:clamp(1.4rem,4.4vw,1.8rem);line-height:1.3;margin:0 0 .3rem}
  .auth .lead{margin:0 0 1.15rem;color:var(--ink2);font-size:var(--fs-2);line-height:1.85}

  .auth .form{display:grid}
  .auth .form .field{margin-bottom:.8rem}
  .auth .form .field input,.auth .form .field select{min-height:46px}
  .auth .pw{position:relative;display:grid}
  .auth .pw input{padding-inline-end:2.9rem}
  .auth .eye{position:absolute;inset-inline-end:.3rem;top:50%;transform:translateY(-50%);width:36px;height:36px;
    display:grid;place-items:center;border:0;border-radius:var(--r-sm);background:transparent;color:var(--ink2);cursor:pointer}
  .auth .eye:hover{color:var(--ink)}
  .auth .eye:focus-visible{outline:2px solid var(--focus);outline-offset:1px}
  .auth .forgot{margin:.35rem 0 0;font-size:var(--fs-1)}

  /* التجربة: بتبان عند خطوة الحساب، وبتقول الشروط كاملة في سطر واحد */
  .auth .trial{display:flex;align-items:center;gap:.5rem;padding:.6rem .75rem;margin:.1rem 0 .95rem;
    border-radius:var(--r-ctl);background:color-mix(in srgb,var(--teal) 9%,transparent);
    border:1px solid color-mix(in srgb,var(--teal) 30%,transparent);
    font-size:var(--fs-2);font-weight:700;color:var(--ink);line-height:1.6}
  .auth .trial svg{flex:none;color:var(--teal2)}
  .auth .trial b{color:var(--teal2);font-weight:800}

  .auth .wide{width:100%}
  .auth .swap{margin:1rem 0 0;text-align:center;font-size:var(--fs-2);color:var(--ink2)}
  .auth .swap a{font-weight:700}

  /* خطوتين في التسجيل: الحساب، وبعده المذاكرة */
  .auth .prog{display:flex;align-items:center;gap:.4rem;margin:0 0 .95rem;font-size:var(--fs-1);color:var(--ink2)}
  .auth .prog .dot{width:22px;height:22px;flex:none;border-radius:50%;display:grid;place-items:center;
    border:1px solid var(--line);background:var(--surface-2);color:var(--ink2);font-weight:800;font-size:.72rem}
  .auth .prog .dot.on{background:var(--teal);border-color:var(--teal);color:var(--btn-fg)}
  .auth .prog i{width:24px;height:2px;border-radius:2px;background:var(--line);flex:none}
  .auth .prog b{margin-inline-start:auto;font-weight:700;color:var(--ink);font-size:var(--fs-1)}
  .auth .step-hide{display:none!important}
  .auth .pair{display:grid;grid-template-columns:1fr 1fr;gap:.7rem}
  @media (max-width:430px){.auth .pair{grid-template-columns:minmax(0,1fr)}}
  .auth .row-btns{display:flex;gap:.5rem;align-items:center;margin-top:.15rem}
  .auth .row-btns .btn.ghost{flex:none}
  .auth .row-btns .btn.teal{flex:1}

  /* الجانب المرسوم: شكل العملية، مش سكرين شوت من المنصة */
  .auth .side{display:none}
  @media (min-width:900px){
    .auth .side{display:grid;align-content:center;gap:1.1rem;padding:2.2rem;
      background:color-mix(in srgb,var(--teal) 7%,var(--card));border-inline-start:1px solid var(--line)}
  }
  .auth .side-h{margin:0;font-size:var(--fs-4);line-height:1.4;color:var(--ink)}
  .auth .side-h b{color:var(--teal2)}
  .auth .side-p{margin:0;color:var(--ink2);font-size:var(--fs-2);line-height:1.85;max-width:26rem}

  .auth .mini{display:grid;gap:.65rem;background:var(--card);border:1px solid var(--line);border-radius:16px;
    padding:.85rem;box-shadow:var(--shadow);max-width:23rem}
  .auth .mini-top{display:flex;justify-content:space-between;align-items:center;gap:.4rem}
  .auth .mini-chip{font-size:var(--fs-1);font-weight:700;color:var(--teal2);
    background:color-mix(in srgb,var(--teal) 12%,transparent);border-radius:var(--r-pill);padding:.1rem .5rem;white-space:nowrap}
  .auth .mini-wave{display:flex;align-items:center;gap:.14rem;height:2.5rem;padding:.2rem;border-radius:10px;
    background:color-mix(in srgb,var(--teal) 8%,transparent)}
  .auth .mini-wave i{flex:1;border-radius:var(--r-pill);background:color-mix(in srgb,var(--teal) 55%,transparent);min-height:8%}
  .auth .mini-rows{display:grid;gap:.4rem}
  .auth .mini-row{display:flex;align-items:center;gap:.45rem}
  .auth .mini-row b{width:1.15rem;height:1.15rem;flex:none;display:grid;place-items:center;border-radius:50%;
    background:color-mix(in srgb,var(--teal) 16%,transparent);color:var(--teal2);font-size:.66rem}
  .auth .mini-row span{display:grid;gap:.2rem;flex:1;min-width:0}
  .auth .mini-row i{height:.34rem;border-radius:var(--r-pill);background:color-mix(in srgb,var(--ink) 14%,transparent)}
  .auth .mini-row i.s{width:58%}
  .auth .mini-row em{font-style:normal;font-size:.62rem;color:var(--ink2);white-space:nowrap}

  .auth .proof{list-style:none;margin:0;padding:0;display:grid;gap:.55rem}
  .auth .proof li{display:flex;gap:.5rem;align-items:flex-start;font-size:var(--fs-2);color:var(--ink);line-height:1.7}
  .auth .proof svg{flex:none;color:var(--teal2);margin-top:.15rem}
  .auth .proof b{display:block;font-weight:800}
  .auth .proof span{color:var(--ink2);font-size:var(--fs-1)}

  @media (prefers-reduced-motion:reduce){.auth .tabs a{transition:none}}
`;

/**
 * الإطار المشترك: علامة، مسارين، عنوان، والفورم اللي الصفحة بتحطه.
 * الدخول وحساب جديد بيستخدموه، فالفرق بينهم في الفورم بس.
 */
@Component({
  selector: 'nb-auth',
  imports: [RouterLink, Logo, T],
  encapsulation: ViewEncapsulation.None,
  styles: [CSS],
  template: `
  <div class="auth">
    <div class="pane">
      <a class="brand" routerLink="/"><nb-logo [size]="26" /><span>{{ 'ذاكر معي' | t:"Zaker Ma'aya" }}</span></a>
      <nav class="tabs" [attr.aria-label]="'الدخول أو حساب جديد' | t:'Sign in or create an account'">
        <a routerLink="/login" id="tab-in" [class.on]="mode() === 'in'" [attr.aria-current]="mode() === 'in' ? 'page' : null">{{ 'معايا حساب' | t:'I have an account' }}</a>
        <a routerLink="/signup" id="tab-up" [class.on]="mode() === 'up'" [attr.aria-current]="mode() === 'up' ? 'page' : null">{{ 'إنشاء حساب' | t:'Create an account' }}</a>
      </nav>
      <h1>{{ title() }}</h1>
      <p class="lead">{{ lead() }}</p>
      <ng-content></ng-content>
    </div>

    <aside class="side">
      <div class="mini" aria-hidden="true">
        <div class="mini-top">
          <span class="mini-chip">{{ 'محاضرة ٣ · ٤٧ دقيقة' | t:'Lecture 3 · 47 min' }}</span>
          <span class="mini-chip">{{ 'الملخص جاهز' | t:'Summary ready' }}</span>
        </div>
        <div class="mini-wave">@for (h of wave; track $index) { <i [style.height.%]="h"></i> }</div>
        <div class="mini-rows">
          @for (r of rows; track r.n) {
            <div class="mini-row"><b>{{ r.n }}</b><span><i></i><i class="s"></i></span><em>{{ r.src }}</em></div>
          }
        </div>
      </div>

      <h2 class="side-h">{{ 'من محاضرتك إنت،' | t:'From your own lecture,' }} <b>{{ 'مش من كتاب تاني.' | t:'not from some other book.' }}</b></h2>
      <p class="side-p">{{ 'بنطلّع النص، ونقسّمه، ونبني ملخص وشرح وخريطة محتوى، وكل نقطة مربوطة بالمقطع اللي جت منه.' | t:'We pull the text, split it, and build a summary, an explanation and a concept map, each point linked to the part it came from.' }}</p>

      <ul class="proof">
        <li>
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1"/><path d="M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/></svg>
          <div><b>{{ 'كل نقطة بمقطعها' | t:'Every point has its clip' }}</b><span>{{ 'تفتح المقطع وتتأكد بنفسك.' | t:'Open the clip and check it yourself.' }}</span></div>
        </li>
        <li>
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 4 6v6c0 4.4 3.2 7.7 8 9 4.8-1.3 8-4.6 8-9V6l-8-3Z"/><path d="m9 12 2 2 4-4"/></svg>
          <div><b>{{ 'بيقف عند اللي يعرفه' | t:'It stops where it stops knowing' }}</b><span>{{ 'لو الحاجة مش في المحاضرة، بيقول «مش لاقي».' | t:'If it is not in the lecture, it says it cannot find it.' }}</span></div>
        </li>
        <li>
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>
          <div><b>{{ 'الأصل بيتشال' | t:'The original is removed' }}</b><span>{{ 'بنحتفظ بالنص والملخص بس.' | t:'We keep only the text and the summary.' }}</span></div>
        </li>
      </ul>

      @if (mode() === 'up') {
        <p class="trial">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/></svg>
          <span>{{ '٣ أيام · مادة واحدة · من غير أي دفع' | t:'3 days · one subject · no payment' }}</span>
        </p>
      }
    </aside>
  </div>`,
})
export class AuthFrame {
  mode = input<'in' | 'up'>('in');
  title = input.required<string>();
  lead = input('');
  wave = [22, 48, 34, 72, 56, 88, 40, 66, 30, 78, 52, 92, 44, 62, 28, 70, 38, 84, 50, 60, 32, 74, 46, 58];
  rows = [
    { n: '١', src: 'مصدر ٣' },
    { n: '٢', src: 'مصدر ٧' },
    { n: '٣', src: 'مصدر ١٢' },
  ];
}

@Component({
  selector: 'login-page',
  imports: [FormsModule, RouterLink, T, AuthFrame],
  template: `
  <nb-auth mode="in"
    [title]="'أهلًا بيك تاني.' | t:'Welcome back.'"
    [lead]="'ادخل برقم الموبايل وكلمة السر، وكمّل من المحاضرة اللي وقفت عندها.' | t:'Sign in with your mobile number and password and pick up where you stopped.'">
    <form class="form" (ngSubmit)="go()" autocomplete="on" novalidate>
      <div class="field">
        <label for="p">{{ 'رقم الموبايل' | t:'Mobile number' }}</label>
        <input id="p" name="phone" [(ngModel)]="phone" inputmode="tel" autocomplete="tel" dir="ltr" placeholder="01xxxxxxxxx" required>
      </div>
      <div class="field">
        <label for="w">{{ 'كلمة السر' | t:'Password' }}</label>
        <div class="pw">
          <input id="w" name="pw" [type]="show() ? 'text' : 'password'" [(ngModel)]="pw" autocomplete="current-password" required>
          <button class="eye" type="button" (click)="show.set(!show())" [attr.aria-pressed]="show()"
                  [attr.aria-label]="show() ? ('إخفاء كلمة السر' | t:'Hide password') : ('إظهار كلمة السر' | t:'Show password')"
                  [attr.title]="show() ? ('إخفاء' | t:'Hide') : ('إظهار' | t:'Show')">
            @if (show()) {
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4l16 16"/><path d="M9.6 5.9A9.6 9.6 0 0 1 12 5.5c6.4 0 10 6.5 10 6.5a17 17 0 0 1-3.3 4.2M6.2 7.9A17 17 0 0 0 2 12s3.6 6.5 10 6.5a9.9 9.9 0 0 0 4-.8"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>
            } @else {
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12Z"/><circle cx="12" cy="12" r="2.6"/></svg>
            }
          </button>
        </div>
        <p class="forgot"><a routerLink="/نسيت-كلمة-السر" id="forgot">{{ 'نسيت كلمة السر؟' | t:'Forgot your password?' }}</a></p>
      </div>
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      <button class="btn teal wide" type="submit" [disabled]="busy()">{{ busy() ? ('بندخلك…' | t:'Logging you in…') : ('دخول' | t:'Log in') }}</button>
    </form>
    <p class="swap">{{ 'لسه معندكش حساب؟' | t:'No account yet?' }} <a routerLink="/signup">{{ 'خد ٣ أيام مجانًا' | t:'Take the 3-day trial' }}</a></p>
  </nb-auth>`,
})
export class LoginPage {
  private api = inject(Api); private router = inject(Router);
  phone = ''; pw = ''; show = signal(false); busy = signal(false); err = signal('');
  async go() {
    if (this.busy()) return;
    this.busy.set(true); this.err.set('');
    try { await this.api.login({ phone: this.phone, password: this.pw }); this.router.navigate(['/الرئيسية']); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}

/** رقم مصري: ‎01…‎ أو ‎+201…‎ أو ‎201…‎، والفورم بيتأكد منه قبل ما يكمّل الخطوة. السيرفر لسه هو اللي بيقرر في الآخر. */
const PHONE = /^(?:\+?20|0)?1[0125]\d{8}$/;

@Component({
  selector: 'signup-page',
  imports: [FormsModule, RouterLink, T, AuthFrame],
  template: `
  <nb-auth mode="up" [title]="headTitle()" [lead]="headLead()">
    <form class="form" (ngSubmit)="go()" novalidate>
      <div class="prog">
        <span class="dot on">١</span><i></i><span class="dot" [class.on]="step() === 2">٢</span>
        <b>
          @if (step() === 1) { <span>{{ 'خطوة ١ من ٢ · الحساب' | t:'Step 1 of 2 · account' }}</span> }
          @else { <span>{{ 'خطوة ٢ من ٢ · المذاكرة' | t:'Step 2 of 2 · study' }}</span> }
        </b>
      </div>

      <div [class.step-hide]="step() === 2">
        <div class="field">
          <label for="n">{{ 'الاسم' | t:'Name' }}</label>
          <input id="n" name="n" [(ngModel)]="f.name" autocomplete="name" required>
          @if (tried() && !okName()) { <p class="bad">{{ 'اكتب اسمك، حرفين على الأقل.' | t:'Write your name, at least two letters.' }}</p> }
        </div>
        <div class="field">
          <label for="p">{{ 'رقم الموبايل (واتساب)' | t:'Mobile number (WhatsApp)' }}</label>
          <input id="p" name="p" [(ngModel)]="f.phone" (ngModelChange)="onlyPhoneDigits($event)" inputmode="tel"
                 autocomplete="tel" dir="ltr" placeholder="+201012345678" maxlength="16" required>
          @if (tried() && !okPhone()) {
            <p class="bad">{{ 'رقم مصري صحيح، مثال ‎+201012345678‎ أو ‎01012345678‎.' | t:'A valid Egyptian number, e.g. +201012345678 or 01012345678.' }}</p>
          } @else {
            <p class="hint">{{ 'حط رقم عليه واتساب. أرقام إنجليزي بس، ورقم مصري (+20 أو 01…).' | t:'Use a number that has WhatsApp on it. Latin digits only, and an Egyptian number (+20 or 01…).' }}</p>
          }
        </div>
        <div class="field">
          <label for="w">{{ 'كلمة السر (٨ حروف على الأقل)' | t:'Password (at least 8 characters)' }}</label>
          <div class="pw">
            <input id="w" name="w" [type]="show() ? 'text' : 'password'" [(ngModel)]="f.password" autocomplete="new-password" required>
            <button class="eye" type="button" (click)="show.set(!show())" [attr.aria-pressed]="show()"
                    [attr.aria-label]="show() ? ('إخفاء كلمة السر' | t:'Hide password') : ('إظهار كلمة السر' | t:'Show password')"
                    [attr.title]="show() ? ('إخفاء' | t:'Hide') : ('إظهار' | t:'Show')">
              @if (show()) {
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4l16 16"/><path d="M9.6 5.9A9.6 9.6 0 0 1 12 5.5c6.4 0 10 6.5 10 6.5a17 17 0 0 1-3.3 4.2M6.2 7.9A17 17 0 0 0 2 12s3.6 6.5 10 6.5a9.9 9.9 0 0 0 4-.8"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>
              } @else {
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12Z"/><circle cx="12" cy="12" r="2.6"/></svg>
              }
            </button>
          </div>
          @if (tried() && !okPw()) { <p class="bad">{{ '٨ حروف على الأقل.' | t:'At least 8 characters.' }}</p> }
        </div>

        <p class="trial">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/></svg>
          <span>{{ '٣ أيام · مادة واحدة · من غير أي دفع' | t:'3 days · one subject · no payment' }}</span>
        </p>
      </div>

      <div [class.step-hide]="step() === 1">
        <div class="field">
          <label for="c">{{ 'الكلية' | t:'Faculty' }}</label>
          <select id="c" name="c" [(ngModel)]="f.faculty_id">@for (x of faculties(); track x.id) { <option [value]="x.id">{{ x.name | t:EN[x.id] }}</option> }</select>
        </div>
        @if (isOther()) {
          <div class="field">
            <label for="o">{{ 'اسم الكلية أو التخصص' | t:'Faculty or specialty name' }}</label>
            <input id="o" name="o" [(ngModel)]="f.faculty_other">
          </div>
        }
        <div class="pair">
          <div class="field"><label for="l">{{ 'الفرقة' | t:'Year' }}</label><select id="l" name="l" [(ngModel)]="f.level">@for (x of levels(); track x) { <option [ngValue]="x">{{ x }}</option> }</select></div>
          <div class="field"><label for="s">{{ 'المرحلة' | t:'Stage' }}</label><select id="s" name="s" [(ngModel)]="f.stage">@for (x of stages(); track x.id) { <option [value]="x.id">{{ x.name | t:EN[x.id] }}</option> }</select></div>
        </div>
      </div>

      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      <div class="row-btns">
        @if (step() === 2) {
          <button class="btn ghost" type="button" (click)="back()">{{ 'رجوع' | t:'Back' }}</button>
          <button class="btn teal" type="submit" [disabled]="busy()">{{ busy() ? ('بنجهّز حسابك…' | t:'Setting up your account…') : ('ابدأ التجربة' | t:'Start the trial') }}</button>
        } @else {
          <button class="btn teal" type="button" (click)="next()">{{ 'كمّل' | t:'Continue' }}</button>
        }
      </div>
    </form>
    <p class="swap">{{ 'عندك حساب؟' | t:'Have an account?' }} <a routerLink="/login">{{ 'دخول' | t:'Log in' }}</a></p>
  </nb-auth>`,
})
export class SignupPage implements OnInit {
  EN = EN_NAMES;
  private api = inject(Api); private router = inject(Router);
  private prefs = inject(Prefs);
  /** العنوان والوصف بيتغيّروا مع الخطوة، واللغة بتتاخد من التفضيلات زي باقي الصفحة. */
  headTitle() {
    const en = this.prefs.lang() === 'en';
    if (this.step() === 1) return en ? 'Take 3 days free.' : 'خد ٣ أيام مجانًا.';
    return en ? 'One last step.' : 'آخر خطوة.';
  }
  headLead() {
    const en = this.prefs.lang() === 'en';
    if (this.step() === 1) return en
      ? 'An account with your mobile number and a password. No card, no payment.'
      : 'حساب برقم موبايلك وكلمة سر. مفيش كارت، ومفيش دفع.';
    return en
      ? 'Tell us your faculty and year so the explanations fit your level.'
      : 'قولنا كليتك وفرقتك، عشان الشرح يطلع على مستواك.';
  }
  f: any = { name: '', phone: '', password: '', faculty_id: 'human-medicine', faculty_other: '', level: 1, stage: 'basic' };
  faculties = signal<{ id: string; name: string; free_text: boolean }[]>([]);
  stages = signal<{ id: string; name: string }[]>([]);
  levels = signal<number[]>([]);
  busy = signal(false); err = signal('');
  step = signal<1 | 2>(1);
  tried = signal(false);
  show = signal(false);

  isOther() { return !!this.faculties().find(x => x.id === this.f.faculty_id)?.free_text; }
  okName() { return (this.f.name || '').trim().length >= 2; }
  okPhone() { return PHONE.test((this.f.phone || '').trim()); }
  okPw() { return (this.f.password || '').length >= 8; }

  /** الخطوة الأولى بتقف عند الحساب، والتانية بتبعت. Enter في الخطوة الأولى بيكمّل مش بيبعت. */
  next() {
    this.tried.set(true);
    if (this.okName() && this.okPhone() && this.okPw()) { this.err.set(''); this.step.set(2); }
  }
  back() { this.step.set(1); }

  /** الحقل بيمسك أرقام وزائد واحد في الأول، فالغلط بيتشال قبل ما يوصل للسيرفر. */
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
    if (this.step() === 1) { this.next(); return; }
    if (this.busy()) return;
    this.busy.set(true); this.err.set('');
    try {
      const r = await this.api.signup({ ...this.f, faculty_other: this.isOther() ? this.f.faculty_other : null });
      try {
        // 202 من غير جلسة: بندخل على طول بنفس الرقم والباسورد اللي الطالب لسه كاتبهم، عشان ميمشيش على شاشة زيادة
        await this.api.login({ phone: this.f.phone, password: this.f.password });
        this.router.navigate(['/الرئيسية']);
      } catch {
        // الحساب لسه مستني تفعيل الأدمن: رسالة واحدة واضحة بدل ما يفضل واقف من غير تفسير
        this.err.set(r?.message || 'طلبك تحت المراجعة، هنبلغك أول ما الحساب يتفتح.');
      }
    }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}

@Component({
  selector: 'forgot-page',
  imports: [FormsModule, RouterLink, T, AuthFrame],
  template: `
  <nb-auth mode="in"
    [title]="'كلمة سر جديدة.' | t:'A new password.'"
    [lead]="'كلّم الدعم واطلب كود استرجاع، واكتبه هنا مع كلمة السر الجديدة.' | t:'Ask support for a recovery code, then enter it here with your new password.'">
    <form class="form" (ngSubmit)="go()" novalidate>
      <div class="field"><label for="p">{{ 'رقم الموبايل' | t:'Mobile number' }}</label><input id="p" name="phone" [(ngModel)]="phone" inputmode="tel" autocomplete="tel" dir="ltr" required></div>
      <div class="field"><label for="c">{{ 'كود الاسترجاع' | t:'Recovery code' }}</label><input id="c" name="code" [(ngModel)]="code" inputmode="numeric" dir="ltr" autocomplete="one-time-code" required>
        <p class="hint">{{ '٨ أرقام، صالح ٣٠ دقيقة، وبيتستخدم مرة واحدة.' | t:'8 digits, valid for 30 minutes, usable once.' }}</p>
      </div>
      <div class="field"><label for="w">{{ 'كلمة السر الجديدة' | t:'New password' }}</label><input id="w" name="pw" type="password" [(ngModel)]="pw" autocomplete="new-password" required></div>
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      @if (done()) { <div class="note" role="status" id="resetok">{{ 'اتغيرت كلمة السر. ادخل بيها دلوقتي.' | t:'Password changed. You can log in now.' }}</div> }
      <button class="btn teal wide" type="submit" [disabled]="busy()">{{ 'تغيير كلمة السر' | t:'Change password' }}</button>
    </form>
    <p class="swap"><a routerLink="/login">{{ 'رجوع للدخول' | t:'Back to log in' }}</a></p>
  </nb-auth>`,
})
export class ForgotPage {
  private api = inject(Api);
  phone = ''; code = ''; pw = ''; busy = signal(false); err = signal(''); done = signal(false);
  async go() {
    if (this.busy()) return;
    this.busy.set(true); this.err.set(''); this.done.set(false);
    try { await this.api.resetPassword({ phone: this.phone, code: this.code, new_password: this.pw }); this.done.set(true); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}
