import { Component, inject, input, signal } from '@angular/core';
import { Api, ApiError, NoteCard } from '../api';
import { T } from '../i18n';

/** Small side icon on the lecture page. Opens a notes panel beside the lecture (no navigation away),
 *  for notes linked to this lecture: text, pasted/picked images. Same private notes as the Notebook page. */
@Component({
  selector: 'nb-notes-popup',
  imports: [T],
  styles: [`
    .fab{position:fixed;inset-inline-end:.8rem;bottom:5rem;z-index:20;width:52px;height:52px;border-radius:50%;border:0;background:var(--ink);color:#fff;font-size:1.4rem;cursor:pointer;box-shadow:0 4px 14px #0003}
    .panel{position:fixed;inset-inline-end:.8rem;bottom:8.2rem;z-index:21;width:min(360px,calc(100vw - 1.6rem));max-height:70vh;overflow:auto;background:var(--card,#fff);border:1.5px solid var(--line);border-radius:16px;padding:.8rem;box-shadow:0 8px 28px #0003}
    textarea{width:100%;min-height:7rem;border:1.5px solid var(--line);border-radius:10px;padding:.5rem;font:inherit;box-sizing:border-box}
    .imgs{display:flex;gap:.4rem;flex-wrap:wrap;margin:.4rem 0}
    .imgs img{width:84px;height:64px;object-fit:cover;border:1px solid var(--line);border-radius:8px;display:block}
    .tabs2{display:flex;gap:.3rem;flex-wrap:wrap;margin-bottom:.4rem}
    .tabs2 button{border:1.5px solid var(--line);background:#fff;border-radius:99px;padding:.2rem .7rem;cursor:pointer}
    .tabs2 button[aria-pressed=true]{background:var(--ink);color:#fff}
  `],
  template: `
    <button class="fab no-print" (click)="toggle()" [attr.aria-expanded]="open()" [attr.aria-label]="'ملاحظاتي على المحاضرة' | t:'My notes on this lecture'">✎</button>
    @if (open()) {
      <aside class="panel no-print" role="dialog" [attr.aria-label]="'ملاحظاتي على المحاضرة' | t:'My notes on this lecture'">
        <div class="row"><b class="grow">{{ 'ملاحظاتي' | t:'My notes' }}</b><button class="btn ghost small" (click)="open.set(false)">{{ 'قفل' | t:'Close' }}</button></div>
        <div class="tabs2">
          @for (n of notes(); track n.id) { <button [attr.aria-pressed]="cur()?.id === n.id" (click)="pick(n)" dir="auto">{{ n.title || ('ملاحظة' | t:'Note') }} #{{ n.id }}</button> }
          <button (click)="add()" [disabled]="busy()">+ {{ 'جديدة' | t:'New' }}</button>
        </div>
        @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
        @if (cur(); as c) {
          <label class="small" for="npt">{{ 'العنوان' | t:'Title' }}</label>
          <input id="npt" dir="auto" [value]="title()" (input)="title.set(val($event))" maxlength="120" style="width:100%;box-sizing:border-box;border:1.5px solid var(--line);border-radius:10px;padding:.4rem">
          <label class="small" for="npb">{{ 'الملاحظة (ممكن تلزق صورة هنا)' | t:'Note (you can paste an image here)' }}</label>
          <textarea id="npb" dir="auto" [value]="body()" (input)="body.set(val($event))" (paste)="onPaste($event)" maxlength="20000"></textarea>
          <div class="imgs">@for (i of c.images; track i.id) { <a [href]="i.url" target="_blank" rel="noopener" [attr.aria-label]="'افتح الصورة' | t:'Open image'"><img [src]="i.url" alt=""></a> }</div>
          <input type="file" accept="image/png,image/jpeg,image/webp" (change)="file($event)" [attr.aria-label]="'ضيف صورة' | t:'Add an image'">
          <div class="row" style="margin-top:.5rem"><button class="btn teal small" (click)="save()" [disabled]="busy()">{{ 'حفظ' | t:'Save' }}</button>
            @if (msg()) { <span class="small" role="status">{{ msg() }}</span> }</div>
          <p class="small muted">{{ 'التعليق على صورة بالرسم فوقها لسه مش موجود. اكتب تعليقك في الملاحظة، والرسم بيتعمل من صفحة النوتبوك.' | t:'Drawing on top of an image is not available yet. Write your comment in the note; drawing is done on the Notebook page.' }}</p>
        } @else if (!notes().length) { <p class="muted small">{{ 'لسه مفيش ملاحظات للمحاضرة دي.' | t:'No notes for this lecture yet.' }}</p> }
      </aside>
    }`,
})
export class NotesPopup {
  lecture = input.required<number>();
  private api = inject(Api);
  open = signal(false); notes = signal<NoteCard[]>([]); cur = signal<NoteCard | null>(null);
  title = signal(''); body = signal(''); err = signal(''); msg = signal(''); busy = signal(false);
  val(e: Event) { return (e.target as HTMLInputElement).value; }
  private async run<R>(f: () => Promise<R>): Promise<R | undefined> {
    this.busy.set(true); this.err.set(''); this.msg.set('');
    try { return await f(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصل خطأ. حاول تاني.'); return undefined; } finally { this.busy.set(false); }
  }
  async toggle() {
    this.open.update(v => !v);
    if (this.open()) { const r = await this.run(() => this.api.notes()); if (r) { const mine = r.filter(n => n.lecture_id === this.lecture()); this.notes.set(mine); if (!this.cur() && mine.length) this.pick(mine[0]); } }
  }
  pick(n: NoteCard) { this.cur.set(n); this.title.set(n.title); this.body.set(n.body); }
  private merge(n: NoteCard) { this.notes.update(l => l.some(x => x.id === n.id) ? l.map(x => x.id === n.id ? n : x) : [...l, n]); this.cur.set(n); }
  async add() { const n = await this.run(() => this.api.createNote('', '', this.lecture())); if (n) { this.merge(n); this.pick(n); } }
  async save() { const c = this.cur(); if (!c) return; const n = await this.run(() => this.api.saveNote(c.id, this.title(), this.body(), this.lecture())); if (n) { this.merge(n); this.msg.set('اتحفظت. / Saved.'); } }
  private async upload(f: Blob, name: string) { const c = this.cur(); if (!c) return; const n = await this.run(() => this.api.addNoteImage(c.id, 'image', f, name)); if (n) this.merge(n); }
  async file(e: Event) { const el = e.target as HTMLInputElement; const f = el.files?.[0]; if (f) await this.upload(f, f.name); el.value = ''; }
  async onPaste(e: ClipboardEvent) { const f = Array.from(e.clipboardData?.files ?? []).find(x => x.type.startsWith('image/')); if (f) { e.preventDefault(); await this.upload(f, f.name || 'pasted.png'); } }
}
