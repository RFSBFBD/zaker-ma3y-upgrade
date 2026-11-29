import { Component, ElementRef, ViewChild, inject, input, signal } from '@angular/core';
import { Api, ApiError, NoteCard, NoteImg } from '../api';
import { T } from '../i18n';
import { Stickers } from './stickers';
import { NoteCanvas } from './note-canvas';

/** Small side icon on the lecture page. Opens a notes panel beside the lecture (no navigation away),
 *  for notes linked to this lecture: text, pasted/picked images. Same private notes as the Notebook page. */
@Component({
  selector: 'nb-notes-popup',
  imports: [T, Stickers, NoteCanvas],
  styles: [`
    .fab{position:fixed;inset-inline-start:.25rem;bottom:.9rem;z-index:20;width:40px;height:40px;border-radius:50%;border:0;background:var(--ink);color:#fff;font-size:1.2rem;cursor:pointer;box-shadow:0 4px 14px #0003}
    .panel{position:fixed;inset-inline-start:.8rem;bottom:.9rem;z-index:21;width:min(360px,calc(100vw - 1.6rem));max-height:82vh;overflow:auto;background:var(--card,#fff);border:1.5px solid var(--line);border-radius:16px;padding:.8rem;box-shadow:0 8px 28px #0003}
    textarea{width:100%;min-height:7rem;border:1.5px solid var(--line);border-radius:10px;padding:.5rem;font:inherit;box-sizing:border-box}
    .imgs{display:flex;gap:.4rem;flex-wrap:wrap;margin:.4rem 0}
    .imgs img{width:84px;height:64px;object-fit:cover;border:1px solid var(--line);border-radius:8px;display:block}
    .cv{width:auto;height:auto;max-width:100%;max-height:40vh;touch-action:none;cursor:crosshair;border:1.5px solid var(--line);border-radius:10px;display:block;background:#fff}
    .annbar{position:sticky;bottom:-.8rem;background:var(--card,#fff);padding:.4rem 0;border-top:1px solid var(--line);z-index:2}
    .tabs2{display:flex;gap:.3rem;flex-wrap:wrap;margin-bottom:.4rem}
    .tabs2 button{border:1.5px solid var(--line);background:#fff;border-radius:99px;padding:.2rem .7rem;cursor:pointer}
    .tabs2 button[aria-pressed=true]{background:var(--ink);color:#fff}
  `],
  template: `
    @if (!open()) { <button class="fab no-print" (click)="toggle()" [attr.aria-expanded]="open()" [attr.aria-label]="'ملاحظاتي على المحاضرة' | t:'My notes on this lecture'">✎</button> }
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
          <div class="imgs">@for (i of plain(c); track i.id) { <div><a [href]="i.url" target="_blank" rel="noopener" [attr.aria-label]="'افتح الصورة' | t:'Open image'"><img [src]="i.url" alt=""></a>
            <button class="btn ghost small" (click)="annotate(i)">{{ 'علّق' | t:'Annotate' }}</button></div> }</div>
          @if (ann()) {
            <div role="group" [attr.aria-label]="'التعليق على الصورة' | t:'Annotating the image'">
              <canvas #cv class="cv" role="img" [attr.aria-label]="'الصورة للتعليق عليها بالرسم' | t:'Image to draw comments on'" (pointerdown)="down($event)" (pointermove)="move($event)" (pointerup)="up()" (pointerleave)="up()"></canvas>
              <div class="annbar"><div class="row small"><label>{{ 'اللون' | t:'Color' }} <input type="color" [value]="color()" (input)="color.set(val($event))" aria-label="color"></label>
                <label>{{ 'السُمك' | t:'Size' }} <input type="range" min="1" max="14" [value]="size()" (input)="size.set(+val($event))" aria-label="size"></label></div>
              <div class="row"><button class="btn ghost small" (click)="annotate(ann()!)">{{ 'ابدأ من الأول' | t:'Start over' }}</button>
                <button class="btn teal small" (click)="saveAnn()" [disabled]="busy() || !inked()">{{ 'احفظ نسخة معلّقة' | t:'Save annotated copy' }}</button>
                <button class="btn ghost small" (click)="ann.set(null)">{{ 'إلغاء' | t:'Cancel' }}</button></div></div>
              <p class="small muted">{{ 'الصورة الأصلية بتفضل زي ما هي، والتعليق بيتحفظ كصورة جديدة.' | t:'The original image is kept as it is; the annotation is saved as a new image.' }}</p>
            </div>
          }
          <input type="file" accept="image/png,image/jpeg,image/webp" (change)="file($event)" [attr.aria-label]="'ضيف صورة' | t:'Add an image'">
          <div class="row" style="margin-top:.5rem"><button class="btn teal small" (click)="save()" [disabled]="busy()">{{ 'حفظ' | t:'Save' }}</button>
            @if (msg()) { <span class="small" role="status">{{ msg() }}</span> }</div>
          <nb-canvas [card]="c" (changed)="merge($event)"></nb-canvas>
          <nb-stickers [noteId]="c.id" [images]="c.images" [onCanvas]="canvasImgs(c)" [dock]="false" (card)="merge($event)" (removed)="dropImg($event)"></nb-stickers>
                  } @else if (!notes().length) { <p class="muted small">{{ 'لسه مفيش ملاحظات للمحاضرة دي.' | t:'No notes for this lecture yet.' }}</p> }
      </aside>
    }`,
})
export class NotesPopup {
  lecture = input.required<number>();
  private api = inject(Api);
  open = signal(false); notes = signal<NoteCard[]>([]); cur = signal<NoteCard | null>(null);
  title = signal(''); body = signal(''); err = signal(''); msg = signal(''); busy = signal(false);
  ann = signal<NoteImg | null>(null); color = signal('#d0221a'); size = signal(4); inked = signal(false);
  private drawing = false; private last: { x: number; y: number } | null = null;
  @ViewChild('cv') cv?: ElementRef<HTMLCanvasElement>;
  annotate(i: NoteImg) {
    this.ann.set(i); this.inked.set(false); this.err.set('');
    const img = new Image();
    img.onload = () => { const c = this.cv?.nativeElement; const g = c?.getContext('2d'); if (!c || !g) return; const k = Math.min(1, 900 / img.naturalWidth); c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k)); g.drawImage(img, 0, 0, c.width, c.height); };
    img.onerror = () => this.err.set('مقدرتش أحمّل الصورة.');
    queueMicrotask(() => { img.src = i.url; });
  }
  private pt(e: PointerEvent) { const c = this.cv!.nativeElement, r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) * c.width / r.width, y: (e.clientY - r.top) * c.height / r.height }; }
  down(e: PointerEvent) { this.drawing = true; this.last = this.pt(e); (e.target as HTMLElement).setPointerCapture?.(e.pointerId); this.stroke(this.last, this.last); }
  move(e: PointerEvent) { if (!this.drawing || !this.last) return; const p = this.pt(e); this.stroke(this.last, p); this.last = p; }
  up() { this.drawing = false; this.last = null; }
  private stroke(a: { x: number; y: number }, b: { x: number; y: number }) {
    const g = this.cv?.nativeElement.getContext('2d'); if (!g) return;
    g.strokeStyle = this.color(); g.lineWidth = this.size(); g.lineCap = 'round'; g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke(); this.inked.set(true);
  }
  async saveAnn() {
    const c = this.cv?.nativeElement; if (!c) return;
    const blob = await new Promise<Blob | null>(r => c.toBlob(r, 'image/png'));
    if (blob) { await this.upload(blob, 'annotated.png'); if (!this.err()) { this.ann.set(null); this.msg.set('اتحفظت نسخة معلّقة. / Annotated copy saved.'); } }
  }
  val(e: Event) { return (e.target as HTMLInputElement).value; }
  private async run<R>(f: () => Promise<R>): Promise<R | undefined> {
    this.busy.set(true); this.err.set(''); this.msg.set('');
    try { return await f(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); return undefined; } finally { this.busy.set(false); }
  }
  async toggle() {
    this.open.update(v => !v);
    if (this.open()) { const r = await this.run(() => this.api.notes()); if (r) { const mine = r.filter(n => n.lecture_id === this.lecture()); this.notes.set(mine); if (!this.cur() && mine.length) this.pick(mine[0]); } }
  }
  pick(n: NoteCard) { this.cur.set(n); this.title.set(n.title); this.body.set(n.body); }
  plain(c: NoteCard) { return c.images.filter(i => i.kind !== 'sticker'); }
  async dropImg(i: NoteImg) { const c = this.cur(); if (!c) return; if ((await this.run(() => this.api.deleteNoteImage(c.id, i.id))) === undefined && this.err()) return; const r = await this.run(() => this.api.notes()); const n = r?.find(x => x.id === c.id); if (n) this.merge(n); }
  merge(n: NoteCard) { this.notes.update(l => l.some(x => x.id === n.id) ? l.map(x => x.id === n.id ? n : x) : [...l, n]); this.cur.set(n); }
  async add() { const n = await this.run(() => this.api.createNote('', '', this.lecture())); if (n) { this.merge(n); this.pick(n); } }
  async save() { const c = this.cur(); if (!c) return; const n = await this.run(() => this.api.saveNote(c.id, this.title(), this.body(), this.lecture())); if (n) { this.merge(n); this.msg.set('اتحفظت. / Saved.'); } }
  private async upload(f: Blob, name: string) { const c = this.cur(); if (!c) return; const n = await this.run(() => this.api.addNoteImage(c.id, name === 'annotated.png' ? 'drawing' : 'image', f, name)); if (n) this.merge(n); }
  async file(e: Event) { const el = e.target as HTMLInputElement; const f = el.files?.[0]; if (f) await this.upload(f, f.name); el.value = ''; }
  async onPaste(e: ClipboardEvent) { const f = Array.from(e.clipboardData?.files ?? []).find(x => x.type.startsWith('image/')); if (f) { e.preventDefault(); await this.upload(f, f.name || 'pasted.png'); } }
  canvasImgs(c: NoteCard): number[] { return (c.scene ?? []).filter(o => o.type === 'image').map(o => o.image_id as number); }
}
