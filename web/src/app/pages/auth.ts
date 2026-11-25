import { Component, inject, signal, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, ApiError } from '../api';
import { Logo } from '../logo';

const CSS = `
  .wrap{display:grid;grid-template-columns:1.05fr 1fr;gap:2rem;align-items:start;margin-top:1rem}
  .hero{padding:1rem .5rem}
  .hero h1{font-size:clamp(1.9rem,5vw,2.9rem)}
  .hero h1 em{font-style:normal;background:linear-gradient(transparent 62%,rgba(240,166,31,.55) 62%)}
  .steps{display:grid;gap:.8rem;margin:1.5rem 0;padding:0;list-style:none}
  .steps li{display:flex;gap:.8rem;align-items:flex-start}
  .steps b{flex:none;width:2rem;height:2rem;border-radius:50%;display:grid;place-items:center;color:#fff}
  .two{display:grid;grid-template-columns:1fr 1fr;gap:.8rem}
  .wrap>*,.two>*{min-width:0}
  @media (max-width:820px){.wrap{grid-template-columns:minmax(0,1fr)}.two{grid-template-columns:minmax(0,1fr)}}
`;

@Component({
  selector: 'login-page',
  imports: [FormsModule, RouterLink, Logo],
  styles: [CSS],
  template: `
  <div class="wrap">
    <section class="hero">
      <nb-logo [size]="56" />
      <h1>سجّل المحاضرة. <em>نبراس</em> يذاكرها معاك.</h1>
      <p class="muted">بعد ما التسجيل يخلص بتلاقي ملخص وشرح وخريطة محتوى وأسئلة، وكلها مربوطة بمكانها في المحاضرة.</p>
    </section>
    <form class="card" (ngSubmit)="go()" autocomplete="on">
      <h2>دخول</h2>
      <div class="field"><label for="p">رقم الموبايل</label><input id="p" name="phone" [(ngModel)]="phone" inputmode="tel" autocomplete="tel" dir="ltr" required></div>
      <div class="field"><label for="w">كلمة السر</label><input id="w" name="pw" type="password" [(ngModel)]="pw" autocomplete="current-password" required></div>
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      <button class="btn teal" [disabled]="busy()" style="width:100%">{{ busy() ? 'بندخلك…' : 'دخول' }}</button>
      <p class="small muted">لسه معندكش حساب؟ <a routerLink="/تسجيل">سجّل مجانًا</a></p>
    </form>
  </div>`,
})
export class LoginPage {
  private api = inject(Api); private router = inject(Router);
  phone = ''; pw = ''; busy = signal(false); err = signal('');
  async go() {
    this.busy.set(true); this.err.set('');
    try { await this.api.login({ phone: this.phone, password: this.pw }); this.router.navigate(['/']); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}

@Component({
  selector: 'signup-page',
  imports: [FormsModule, RouterLink, Logo],
  styles: [CSS],
  template: `
  <div class="wrap">
    <section class="hero">
      <nb-logo [size]="56" />
      <h1>ابدأ <em>3 أيام تجربة</em> من غير فلوس.</h1>
      <ol class="steps">
        <li><b style="background:var(--teal)">1</b><span>قولنا كليتك وفرقتك عشان الشرح يطلع على مستواك.</span></li>
        <li><b style="background:var(--coral)">2</b><span>ارفع تسجيل أو ملف، وكمّل مذاكرتك. المعالجة بتحصل في الخلفية.</span></li>
        <li><b style="background:var(--plum)">3</b><span>افتح الملخص والخريطة واسأل في اللي مش فاهمه.</span></li>
      </ol>
      <div class="note">الأصل بيتمسح بعد ما التحويل يتأكد. بنحتفظ بالنص المحوَّل والملخص بس، وبيتحسبوا من مساحتك.</div>
    </section>
    <form class="card" (ngSubmit)="go()">
      <h2>حساب جديد</h2>
      <div class="field"><label for="n">الاسم</label><input id="n" name="n" [(ngModel)]="f.name" autocomplete="name" required></div>
      <div class="field"><label for="p">رقم الموبايل</label><input id="p" name="p" [(ngModel)]="f.phone" inputmode="tel" autocomplete="tel" dir="ltr" placeholder="01XXXXXXXXX" required></div>
      <div class="field"><label for="w">كلمة السر (٨ حروف على الأقل)</label><input id="w" name="w" type="password" [(ngModel)]="f.password" autocomplete="new-password" required></div>
      <div class="field"><label for="c">الكلية</label>
        <select id="c" name="c" [(ngModel)]="f.faculty_id">@for (x of faculties(); track x.id) { <option [value]="x.id">{{ x.name }}</option> }</select></div>
      @if (isOther()) { <div class="field"><label for="o">اسم الكلية أو التخصص</label><input id="o" name="o" [(ngModel)]="f.faculty_other"></div> }
      <div class="two">
        <div class="field"><label for="l">الفرقة</label><select id="l" name="l" [(ngModel)]="f.level">@for (x of levels(); track x) { <option [ngValue]="x">{{ x }}</option> }</select></div>
        <div class="field"><label for="s">المرحلة</label><select id="s" name="s" [(ngModel)]="f.stage">@for (x of stages(); track x.id) { <option [value]="x.id">{{ x.name }}</option> }</select></div>
      </div>
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      <button class="btn coral" [disabled]="busy()" style="width:100%">{{ busy() ? 'بنجهّز حسابك…' : 'ابدأ التجربة' }}</button>
      <p class="small muted">عندك حساب؟ <a routerLink="/دخول">دخول</a></p>
    </form>
  </div>`,
})
export class SignupPage implements OnInit {
  private api = inject(Api); private router = inject(Router);
  f: any = { name: '', phone: '', password: '', faculty_id: 'human-medicine', faculty_other: '', level: 1, stage: 'basic' };
  faculties = signal<{ id: string; name: string; free_text: boolean }[]>([]);
  stages = signal<{ id: string; name: string }[]>([]);
  levels = signal<number[]>([]);
  busy = signal(false); err = signal('');
  isOther() { return !!this.faculties().find(x => x.id === this.f.faculty_id)?.free_text; }
  async ngOnInit() {
    const m = await this.api.meta();
    this.faculties.set(m.faculties); this.stages.set(m.stages); this.levels.set(m.levels);
    if (m.faculties.length) this.f.faculty_id = m.faculties[0].id;
  }
  async go() {
    this.busy.set(true); this.err.set('');
    try { await this.api.signup({ ...this.f, faculty_other: this.isOther() ? this.f.faculty_other : null }); this.router.navigate(['/']); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مفيش اتصال بالسيرفر.'); }
    this.busy.set(false);
  }
}
