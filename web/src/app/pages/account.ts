import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { Api, ApiError } from '../api';

@Component({
  selector: 'account-page',
  imports: [FormsModule],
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
      <h2>بياناتي</h2>
      <div class="field"><label for="an">الاسم</label><input id="an" name="n" [(ngModel)]="f.name" required></div>
      <div class="field"><label>رقم الموبايل</label><div class="muted">مش بيتغيّر من هنا: هو هوية الحساب.</div></div>
      <div class="field"><label for="ac">الكلية</label>
        <select id="ac" name="c" [(ngModel)]="f.faculty_id">@for (x of faculties(); track x.id) { <option [value]="x.id">{{ x.name }}</option> }</select></div>
      @if (isOther()) { <div class="field"><label for="ao">اسم الكلية أو التخصص</label><input id="ao" name="o" [(ngModel)]="f.faculty_other"></div> }
      <div class="two">
        <div class="field"><label for="al">الفرقة</label><select id="al" name="l" [(ngModel)]="f.level">@for (x of levels(); track x) { <option [ngValue]="x">{{ x }}</option> }</select></div>
        <div class="field"><label for="as">المرحلة</label><select id="as" name="s" [(ngModel)]="f.stage">@for (x of stages(); track x.id) { <option [value]="x.id">{{ x.name }}</option> }</select></div>
      </div>
      @if (pErr()) { <div class="err" role="alert">{{ pErr() }}</div> }
      @if (pOk()) { <div class="ok" role="status">{{ pOk() }}</div> }
      <button class="btn teal">حفظ البيانات</button>
    </form>

    <form class="card" (ngSubmit)="changePw()">
      <h2>تغيير كلمة السر</h2>
      <div class="field"><label for="cp">كلمة السر الحالية</label><input id="cp" name="cp" type="password" [(ngModel)]="cur" autocomplete="current-password"></div>
      <div class="field"><label for="np">كلمة السر الجديدة (٨ حروف على الأقل)</label><input id="np" name="np" type="password" [(ngModel)]="nw" autocomplete="new-password"></div>
      @if (wErr()) { <div class="err" role="alert">{{ wErr() }}</div> }
      @if (wOk()) { <div class="ok" role="status">{{ wOk() }}</div> }
      <button class="btn teal">غيّر كلمة السر</button>
      <p class="small muted">بعد التغيير بتخرج من أي جهاز تاني.</p>
    </form>

    @if (m.user.role !== 'admin') {
    <form class="card danger" (ngSubmit)="del()">
      <h2>مسح الحساب</h2>
      <p>هيتمسح كل حاجة: المحاضرات والنصوص والملخصات والمحادثات والتقدم. مش هتقدر ترجّعها.</p>
      <p class="small muted">هنحتفظ بقيمة مشفّرة من رقم موبايلك مع تواريخ التجربة بس، عشان مسح الحساب والتسجيل من جديد ما يبدأش تجربة جديدة. مفيش اسم ولا محتوى بيتحفظ.</p>
      <div class="field"><label for="dp">كلمة السر</label><input id="dp" name="dp" type="password" [(ngModel)]="delPw" autocomplete="current-password"></div>
      <div class="field"><label for="dc">اكتب «احذف حسابي» للتأكيد</label><input id="dc" name="dc" [(ngModel)]="delConfirm"></div>
      @if (dErr()) { <div class="err" role="alert">{{ dErr() }}</div> }
      <button class="btn coral" [disabled]="busy()">مسح الحساب نهائيًا</button>
    </form>
    }
  </div>
  }`,
})
export class AccountPage implements OnInit {
  api = inject(Api); private router = inject(Router);
  faculties = signal<{ id: string; name: string; free_text: boolean }[]>([]); stages = signal<{ id: string; name: string }[]>([]); levels = signal<number[]>([]);
  f = { name: '', faculty_id: '', faculty_other: '', level: 1, stage: '' };
  cur = ''; nw = ''; delPw = ''; delConfirm = '';
  pErr = signal(''); pOk = signal(''); wErr = signal(''); wOk = signal(''); dErr = signal(''); busy = signal(false);
  isOther() { return !!this.faculties().find(x => x.id === this.f.faculty_id)?.free_text; }
  async ngOnInit() {
    const m = this.api.me()!; this.f = { name: m.user.name, faculty_id: m.user.faculty_id, faculty_other: '', level: m.user.level, stage: m.user.stage };
    try { const x = await this.api.meta(); this.faculties.set(x.faculties); this.stages.set(x.stages); this.levels.set(x.levels); } catch { this.pErr.set('مقدرناش نحمّل قايمة الكليات.'); }
  }
  async saveProfile() {
    this.pErr.set(''); this.pOk.set('');
    try { await this.api.updateProfile({ ...this.f, faculty_other: this.isOther() ? this.f.faculty_other : null }); this.pOk.set('اتحفظت بياناتك.'); }
    catch (e) { this.pErr.set(e instanceof ApiError ? e.message : 'حصل خطأ'); }
  }
  async changePw() {
    this.wErr.set(''); this.wOk.set('');
    try { await this.api.changePassword(this.cur, this.nw); this.cur = this.nw = ''; this.wOk.set('اتغيّرت كلمة السر.'); }
    catch (e) { this.wErr.set(e instanceof ApiError ? e.message : 'حصل خطأ'); }
  }
  async del() {
    this.dErr.set(''); this.busy.set(true);
    try { await this.api.deleteAccount(this.delPw, this.delConfirm); this.router.navigate(['/دخول']); }
    catch (e) { this.dErr.set(e instanceof ApiError ? e.message : 'حصل خطأ'); }
    this.busy.set(false);
  }
}
