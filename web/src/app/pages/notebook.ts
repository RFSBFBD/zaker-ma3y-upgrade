import { Component, ElementRef, OnInit, ViewChild, inject, signal } from '@angular/core';
import { Api, ApiError, NoteCard, NoteImg } from '../api';
import { T } from '../i18n';
import { PhotoLabels } from './photo-labels';
import { Stickers } from './stickers';
import { NoteCanvas } from './note-canvas';

@Component({
  selector: 'nb-notebook',
  imports: [T, PhotoLabels, Stickers, NoteCanvas],
  template: `
    <div class="row no-print">
      <h1 class="grow">{{ 'النوتبوك' | t:'Notebook' }}</h1>
      <button class="btn teal small" (click)="newNote()">{{ 'ملاحظة جديدة' | t:'New note' }}</button>
    </div>
    <p class="muted small no-print">{{ 'اكتب ملاحظاتك، ارسم، والزق صور. كل ده ليك إنت بس، وبيتحسب من مساحتك.' | t:'Write notes, draw, and paste images. Only you can see them, and they count toward your storage.' }}</p>
    @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
    <div class="layout">
      <aside class="list no-print" [attr.aria-label]="'الملاحظات' | t:'Notes'">
        <input id="nq" type="search" dir="auto" maxlength="100" [placeholder]="'ابحث في ملاحظاتك'" [value]="q()" (input)="q.set(val($event)); reload()">
        @if (tagList().length) { <div class="row small" id="tagbar">@for (t of tagList(); track t.tag) { <button class="btn small" [class.teal]="tag() === t.tag" [class.ghost]="tag() !== t.tag" (click)="pickTag(t.tag)">#{{ t.tag }} ({{ t.count }})</button> }</div> }
        <a id="review" class="btn ghost small" [href]="reviewUrl()" download="review.md">{{ 'نزّل ملف المراجعة' | t:'Download review file' }}</a>
        @for (n of notes(); track n.id) {
          <button class="item" [class.on]="cur()?.id === n.id" (click)="open(n)">
            <b dir="auto">{{ n.title || ('من غير عنوان' | t:'Untitled') }}</b>
            <span class="muted small" dir="auto">{{ n.body.slice(0, 40) }}</span>
          </button>
        } @empty { <p class="muted">{{ 'لسه مفيش ملاحظات.' | t:'No notes yet.' }}</p> }
      </aside>
      @if (cur(); as c) {
        <section class="card editor" id="print-area">
          <div class="print-only" dir="auto"><h2>{{ title() || ('من غير عنوان' | t:'Untitled') }}</h2><div class="pbody">{{ body() }}</div></div>
          <div class="field no-print"><label for="nt">{{ 'العنوان' | t:'Title' }}</label><input id="nt" dir="auto" [value]="title()" (input)="title.set(val($event))" maxlength="120"></div>
          <div class="field no-print"><label for="ng">{{ 'الوسوم (افصل بفاصلة)' | t:'Tags (comma separated)' }}</label><input id="ng" dir="auto" [value]="tagText()" (input)="tagText.set(val($event))" maxlength="200"></div>
          <div class="field no-print"><label for="nb">{{ 'الملاحظة' | t:'Note' }}</label><textarea id="nb" dir="auto" rows="8" [value]="body()" (input)="body.set(val($event))" (paste)="onPaste($event)" maxlength="20000"></textarea></div>
          <div class="no-print">
            <h3>{{ 'رسم' | t:'Drawing' }}</h3>
            <canvas #cv width="640" height="320" class="cv" role="img" [attr.aria-label]="'مساحة الرسم' | t:'Drawing area'"
              (pointerdown)="down($event)" (pointermove)="move($event)" (pointerup)="up()" (pointerleave)="up()"></canvas>
            <div class="row">
              <label class="small">{{ 'اللون' | t:'Color' }} <input type="color" [value]="color()" (input)="color.set(val($event))" aria-label="color"></label>
              <label class="small">{{ 'السُمك' | t:'Size' }} <input type="range" min="1" max="12" [value]="size()" (input)="size.set(+val($event))" aria-label="size"></label>
              <button class="btn ghost small" (click)="clear()">{{ 'امسح الرسم' | t:'Clear drawing' }}</button>
              <button class="btn teal small" (click)="attachDrawing()" [disabled]="busy() || !drawn()">{{ 'احفظ الرسم في الملاحظة' | t:'Add drawing to note' }}</button>
            </div>
            <div class="field"><label for="nf">{{ 'ضيف صورة (أو الزقها في الملاحظة)' | t:'Add an image (or paste it into the note)' }}</label>
              <input id="nf" type="file" accept="image/png,image/jpeg,image/webp" (change)="pick($event)"></div>
          </div>
          @if (hasPics(c)) {
            <h3>{{ 'الصور والرسومات' | t:'Images and drawings' }}</h3>
            <div class="imgs">
              @for (i of pics(c); track i.id) {
                <figure>
                  <button class="thumb" (click)="zoom(i)" [attr.aria-label]="'افتح الصورة' | t:'Open image'"><img [src]="i.url" alt="" loading="lazy"></button>
                  <button class="btn ghost small no-print" (click)="dropImg(i)">{{ 'امسح' | t:'Delete' }}</button>
                </figure>
              }
            </div>
          }
          <nb-canvas [card]="c" (changed)="merge($event)"></nb-canvas>
          <nb-stickers [noteId]="c.id" [images]="c.images" [onCanvas]="canvasImgs(c)" [dock]="false" (card)="merge($event)" (removed)="dropImg($event)"></nb-stickers>
          <div class="row no-print" style="margin-top:1rem">
            <button class="btn teal" (click)="save()" [disabled]="busy()">{{ 'حفظ' | t:'Save' }}</button>
            <button class="btn ghost" (click)="print()">{{ 'طباعة' | t:'Print' }}</button>
            <span class="grow"></span>
            <button class="btn ghost small" (click)="remove()">{{ 'امسح الملاحظة' | t:'Delete note' }}</button>
          </div>
          @if (msg()) { <p class="note no-print" role="status">{{ msg() }}</p> }
        </section>
      }
    </div>
    <dialog #dlg (click)="dlg.close()">
      @if (big(); as b) {
        @if (b.kind !== 'sticker' && cur(); as c) { <div (click)="$event.stopPropagation()"><nb-photo-labels [noteId]="c.id" [img]="b" (card)="labelled($event, b.id)"></nb-photo-labels></div> }
        @else { <img [src]="b.url" alt="" style="max-width:100%;max-height:80vh;display:block;margin:auto"> }
      }
      <button class="btn ghost small" (click)="dlg.close()" style="margin-top:.6rem">{{ 'قفل' | t:'Close' }}</button>
    </dialog>
  `,
  styles: [`
    .layout{display:grid;grid-template-columns:minmax(0,220px) minmax(0,1fr);gap:1rem}
    @media (max-width:760px){.layout{grid-template-columns:minmax(0,1fr)}}
    .list{display:grid;gap:.5rem;align-content:start}
    .item{text-align:start;border:1.5px solid var(--line);background:var(--card);border-radius:14px;padding:.6rem .8rem;display:grid;cursor:pointer}
    .item.on{border-color:var(--teal2)}
    .cv{width:100%;max-width:640px;aspect-ratio:2/1;background:#fff;border:1.5px solid var(--line);border-radius:12px;touch-action:none;cursor:crosshair;display:block;margin-bottom:.6rem}
    .imgs{display:flex;gap:.7rem;flex-wrap:wrap}
    figure{margin:0;display:grid;gap:.3rem;justify-items:start}
    .thumb{border:1.5px solid var(--line);background:#fff;border-radius:12px;padding:0;cursor:zoom-in;overflow:hidden}
    .thumb img{display:block;width:140px;height:100px;object-fit:cover}
    textarea{min-height:10rem}
    .print-only{display:none}
    @media print{
      .layout{display:block}.print-only{display:block}
      .pbody{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12pt;line-height:1.7}
      .editor{display:block;overflow:visible}
      figure{break-inside:avoid;page-break-inside:avoid;margin:0 0 .6rem}
      .thumb{border:0;overflow:visible}.thumb img{width:auto;height:auto;max-width:100%;max-height:230mm;object-fit:contain}
      .imgs{display:block}
    }
  `],
})
export class NotebookPage implements OnInit {
  private api = inject(Api);
  notes = signal<NoteCard[]>([]);
  cur = signal<NoteCard | null>(null);
  title = signal(''); body = signal(''); q = signal(''); tag = signal(''); tagList = signal<{ tag: string; count: number }[]>([]); tagText = signal('');
  reviewUrl() { return this.api.reviewFileUrl({ q: this.q(), tag: this.tag() }); }
  async pickTag(t: string) { this.tag.set(this.tag() === t ? '' : t); await this.reload(); }
  err = signal(''); msg = signal(''); busy = signal(false);
  big = signal<NoteImg | null>(null);
  color = signal('#10202f'); size = signal(3); drawn = signal(false);
  private drawing = false; private last: { x: number; y: number } | null = null;
  @ViewChild('cv') cv?: ElementRef<HTMLCanvasElement>;
  @ViewChild('dlg') dlg?: ElementRef<HTMLDialogElement>;

  async ngOnInit() { await this.reload(); }
  val(e: Event) { return (e.target as HTMLInputElement).value; }

  private async run<T>(f: () => Promise<T>): Promise<T | undefined> {
    this.busy.set(true); this.err.set(''); this.msg.set('');
    try { return await f(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); return undefined; } finally { this.busy.set(false); }
  }
  async reload() { const r = await this.run(() => this.api.notes({ q: this.q(), tag: this.tag() })); this.api.noteTags().then(t => this.tagList.set(t)).catch(() => { /* optional */ }); if (r) { this.notes.set(r); const c = this.cur(); if (c) this.cur.set(r.find(n => n.id === c.id) ?? null); } }
  open(n: NoteCard) { this.cur.set(n); this.title.set(n.title); this.body.set(n.body); this.tagText.set((n.tags ?? []).join('، ')); this.msg.set(''); this.err.set(''); this.drawn.set(false); queueMicrotask(() => this.clear()); }
  /** The editor opens on a draft. The record is created on the first save, so walking away no longer leaves an empty
   *  «من غير عنوان» note behind in the list. */
  newNote() {
    this.cur.set({ id: 0, title: '', body: '', tags: [], lecture_id: null, updated_at: '', images: [] });
    this.title.set(''); this.body.set(''); this.tagText.set(''); this.msg.set(''); this.err.set('');
    this.drawn.set(false); queueMicrotask(() => this.clear());
  }
  pics(c: NoteCard) { return c.images.filter(i => i.kind !== 'sticker'); }
  hasPics(c: NoteCard) { return this.pics(c).length > 0; }
  labelled(n: NoteCard, id: number) { this.merge(n); this.big.set(n.images.find(x => x.id === id) ?? null); }
  merge(n: NoteCard) { this.notes.update(l => l.map(x => x.id === n.id ? n : x)); this.cur.set(n); }
  async save() {
    const c = this.cur(); if (!c) return;
    const tags = this.tagText().split(/[,،]/).map(x => x.trim()).filter(Boolean);
    if (!c.id && !this.title().trim() && !this.body().trim() && !tags.length) { this.err.set('اكتب عنوان أو نص الأول، وبعدين احفظ.'); return; }
    if (!c.id) {
      const made = await this.run(() => this.api.createNote(this.title().trim(), this.body()));
      if (!made) return;
      const n = await this.run(() => this.api.saveNote(made.id, this.title(), this.body(), made.lecture_id, tags));
      if (n) { await this.reload(); this.merge(n); this.msg.set('اتحفظت. / Saved.'); }
      return;
    }
    const n = await this.run(() => this.api.saveNote(c.id, this.title(), this.body(), c.lecture_id, tags));
    if (n) { this.merge(n); this.msg.set('اتحفظت. / Saved.'); }
  }
  async remove() { const c = this.cur(); if (!c) return; if (await this.run(() => this.api.deleteNote(c.id)) === undefined && this.err()) return; this.cur.set(null); await this.reload(); }
  async dropImg(i: NoteImg) { const c = this.cur(); if (!c) return; await this.run(() => this.api.deleteNoteImage(c.id, i.id)); await this.reload(); }
  zoom(i: NoteImg) { this.big.set(i); queueMicrotask(() => this.dlg?.nativeElement.showModal()); }
  print() { window.print(); }

  async upload(kind: 'drawing' | 'image', blob: Blob, name: string) {
    const c = this.cur(); if (!c) return;
    const n = await this.run(() => this.api.addNoteImage(c.id, kind, blob, name)); if (n) this.merge(n);
  }
  async pick(e: Event) { const el = e.target as HTMLInputElement; const f = el.files?.[0]; if (f) await this.upload('image', f, f.name); el.value = ''; }
  async onPaste(e: ClipboardEvent) {
    const f = Array.from(e.clipboardData?.files ?? []).find(x => x.type.startsWith('image/'));
    if (f) { e.preventDefault(); await this.upload('image', f, f.name || 'pasted.png'); }
  }

  private pt(e: PointerEvent) { const c = this.cv!.nativeElement, r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) * c.width / r.width, y: (e.clientY - r.top) * c.height / r.height }; }
  down(e: PointerEvent) { this.drawing = true; this.last = this.pt(e); (e.target as HTMLElement).setPointerCapture?.(e.pointerId); this.stroke(this.last, this.last); }
  move(e: PointerEvent) { if (!this.drawing || !this.last) return; const p = this.pt(e); this.stroke(this.last, p); this.last = p; }
  up() { this.drawing = false; this.last = null; }
  private stroke(a: { x: number; y: number }, b: { x: number; y: number }) {
    const g = this.cv?.nativeElement.getContext('2d'); if (!g) return;
    g.strokeStyle = this.color(); g.lineWidth = this.size(); g.lineCap = 'round'; g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke(); this.drawn.set(true);
  }
  clear() { const c = this.cv?.nativeElement; const g = c?.getContext('2d'); if (c && g) { g.fillStyle = '#ffffff'; g.fillRect(0, 0, c.width, c.height); } this.drawn.set(false); }
  async attachDrawing() {
    const c = this.cv?.nativeElement; if (!c) return;
    const blob = await new Promise<Blob | null>(r => c.toBlob(r, 'image/png'));
    if (blob) { await this.upload('drawing', blob, 'drawing.png'); this.clear(); }
  }
  canvasImgs(c: NoteCard): number[] { return (c.scene ?? []).filter(o => o.type === 'image').map(o => o.image_id as number); }
}
