import { Component, OnInit, inject, signal } from '@angular/core';
import { Api, ApiError } from '../api';
import { T } from '../i18n';

/** Dashboard setting: which library subjects (tags such as anatomy) the student follows. The faculty still decides what exists for them;
 *  this only narrows the default library view. Up to 8. Nothing is chosen at signup. */
@Component({
  selector: 'my-subjects',
  imports: [T],
  styles: [`
    .chips{display:flex;gap:.35rem;flex-wrap:wrap;margin:.5rem 0}
    .chips button{border:1.5px solid var(--line);background:#fff;border-radius:99px;padding:.3rem .8rem;cursor:pointer;min-height:36px}
    .chips button[aria-pressed=true]{background:var(--ink);color:#fff}
  `],
  template: `
    <section class="card" aria-labelledby="ms-h">
      <h3 id="ms-h">{{ 'موادي' | t:'My subjects' }}</h3>
      @if (!loaded()) { <p class="small muted pulse">{{ 'بنحمّل…' | t:'Loading…' }}</p> }
      @else if (!available().length) { <p class="small muted">{{ 'مفيش مواد منشورة في مكتبة كليتك لسه.' | t:'No subjects are published in your faculty library yet.' }}</p> }
      @else {
        <p class="small muted" style="margin:.2rem 0">{{ 'اختار المواد اللي بتذاكرها. مكتبة الصور هتفتح عليها (وتقدر تشوف الكل).' | t:'Pick the subjects you study. The image library opens on them (you can still see all).' }}</p>
        <div class="chips" role="group" [attr.aria-label]="'موادي' | t:'My subjects'">
          @for (x of available(); track x) { <button type="button" [attr.aria-pressed]="chosen().includes(x)" (click)="toggle(x)" dir="ltr">{{ x }}</button> }
        </div>
        <div class="row"><button class="btn teal small" (click)="save()" [disabled]="!dirty() || busy()">{{ 'حفظ' | t:'Save' }}</button>
          @if (msg()) { <span class="small" role="status">{{ msg() }}</span> }</div>
        @if (chosen().length >= 8) { <p class="small muted">{{ 'الحد الأقصى ٨ مواد.' | t:'Maximum 8 subjects.' }}</p> }
        @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
      }
    </section>`,
})
export class MySubjects implements OnInit {
  private api = inject(Api);
  available = signal<string[]>([]); chosen = signal<string[]>([]); saved = signal<string[]>([]);
  loaded = signal(false); busy = signal(false); err = signal(''); msg = signal('');
  dirty() { return this.chosen().join() !== this.saved().join(); }
  async ngOnInit() {
    try { const r = await this.api.mySubjects(); this.available.set(r.available); this.chosen.set(r.chosen); this.saved.set(r.chosen); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
    this.loaded.set(true);
  }
  toggle(x: string) {
    this.msg.set('');
    this.chosen.update(c => c.includes(x) ? c.filter(y => y !== x) : c.length >= 8 ? c : [...c, x]);
  }
  async save() {
    this.busy.set(true); this.err.set('');
    try { const r = await this.api.setMySubjects(this.chosen()); this.chosen.set(r.chosen); this.saved.set(r.chosen); this.msg.set('اتحفظ ✓'); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
    this.busy.set(false);
  }
}
