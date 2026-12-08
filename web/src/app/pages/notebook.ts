import { Component, ElementRef, OnInit, ViewChild, inject, signal } from '@angular/core';
import { Api, ApiError, NoteCard, NoteImg, NoteReview } from '../api';
import { MARKERS, PAPER, PEN_WIDTHS } from '../ds-tokens';
import { T } from '../i18n';
import { PhotoLabels } from './photo-labels';
import { Stickers } from './stickers';
import { NoteCanvas } from './note-canvas';

/** The notebook. A note opens on a sheet of paper (it never turns dark: it is a notebook page), can be blown up into a full
 *  workspace with the drawing tools and the sticker dock around it, and the AI can read the text and tell the student what is
 *  missing. Colours and sizes come from app/ds-tokens.ts and ds.css, never from a value typed here. */
@Component({
  selector: 'nb-notebook',
  imports: [T, PhotoLabels, Stickers, NoteCanvas],
  template: `
    <div class="row no-print">
      <h1 class="grow">{{ 'النوتبوك' | t:'Notebook' }}</h1>
      @if (cur()) {
        <button class="btn ghost small" (click)="ws.set(!ws())" [attr.aria-pressed]="ws()" data-act="ws">
          {{ ws() ? ('اقفل بيئة العمل' | t:'Close workspace') : ('افتح كبيئة عمل' | t:'Open as workspace') }}</button>
      }
      <button class="btn teal small" (click)="newNote()">{{ 'ملاحظة جديدة' | t:'New note' }}</button>
    </div>
    <p class="muted small no-print">{{ 'اكتب ملاحظاتك، ارسم، والزق صور. كل ده ليك إنت بس، وبيتحسب من مساحتك.' | t:'Write notes, draw, and paste images. Only you can see them, and they count toward your storage.' }}</p>
    @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
    <div class="layout" [class.hide-list]="ws()">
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
        <section class="editor" [class.ws]="ws()" id="print-area">
          @if (ws()) { <div class="wsbar no-print"><b class="grow">{{ title() || ('من غير عنوان' | t:'Untitled') }}</b><button class="btn ghost small" (click)="ws.set(false)">{{ 'اقفل' | t:'Close' }}</button></div> }
          <div class="sheet plain" data-sheet>
            <div class="print-only" dir="auto"><h2>{{ title() || ('من غير عنوان' | t:'Untitled') }}</h2><div class="pbody">{{ body() }}</div></div>
            <div class="field no-print"><label for="nt">{{ 'العنوان' | t:'Title' }}</label><input id="nt" dir="auto" [value]="title()" (input)="title.set(val($event))" maxlength="120"></div>
            <div class="field no-print"><label for="ng">{{ 'الوسوم (افصل بفاصلة)' | t:'Tags (comma separated)' }}</label><input id="ng" dir="auto" [value]="tagText()" (input)="tagText.set(val($event))" maxlength="200"></div>
            <div class="field no-print"><label for="nb">{{ 'الملاحظة' | t:'Note' }}</label>
              <textarea id="nb" class="sheet-body" dir="auto" rows="10" [value]="body()" (input)="body.set(val($event))" (paste)="onPaste($event)" maxlength="20000"></textarea></div>
          </div>
          <div class="no-print">
            <div class="tools" role="toolbar" [attr.aria-label]="'أدوات الرسم' | t:'Drawing tools'">
              <button type="button" class="tool" (click)="clear()" [attr.aria-label]="'امسح الرسم' | t:'Clear drawing'">🧽</button>
              <button type="button" class="tool" (click)="attachDrawing('drawing')" [disabled]="busy() || !drawn()" data-act="keep-drawing" [attr.aria-label]="'احفظ الرسم في الملاحظة' | t:'Add drawing to note'">🖼</button>
              <button type="button" class="tool" (click)="attachDrawing('sticker')" [disabled]="busy() || !drawn()" data-act="keep-sticker" [attr.aria-label]="'احفظ الرسم كاستيكر' | t:'Save drawing as a sticker'">🧩</button>
            </div>
            <div class="swatches" role="group" [attr.aria-label]="'ألوان القلم' | t:'Pen colours'">
              @for (m of markers; track m.id) {
                <button type="button" class="sw" [style.background]="m.hex" [attr.aria-pressed]="penId() === m.id" [attr.aria-label]="m.name" [title]="m.name" (click)="penId.set(m.id)"></button>
              }
            </div>
            <canvas #cv width="640" height="320" class="cv sheet" role="img" [attr.aria-label]="'مساحة الرسم' | t:'Drawing area'"
              (pointerdown)="down($event)" (pointermove)="move($event)" (pointerup)="up()" (pointerleave)="up()"></canvas>
            <div class="field"><label for="nf">{{ 'ضيف صورة (أو الزقها في الملاحظة)' | t:'Add an image (or paste it into the note)' }}</label>
              <input id="nf" type="file" accept="image/png,image/jpeg,image/webp" (change)="pick($event)"></div>
          </div>
          @if (hasPics(c)) {
            <h3>{{ 'الصور والرسومات' | t:'Images and drawings' }}</h3>
            <div class="imgs">
              @for (i of pics(c); track i.id) {
                <figure>
                  <button class="thumb" (click)="zoom(i)" [attr.aria-label]="'افتح الصورة' | t:'Open image'"><img [src]="i.url" alt="" loading="lazy"></button>
                  <button class="btn ghost small no-print" (click)="makeSticker(i)" data-act="to-sticker">{{ 'خليه استيكر' | t:'Make it a sticker' }}</button>
                  <button class="btn ghost small no-print" (click)="dropImg(i)">{{ 'امسح' | t:'Delete' }}</button>
                </figure>
              }
            </div>
          }
          <nb-canvas [card]="c" (changed)="merge($event)"></nb-canvas>
          <nb-stickers [noteId]="c.id" [images]="c.images" [onCanvas]="canvasImgs(c)" [dock]="false" (card)="merge($event)" (removed)="dropImg($event)"></nb-stickers>
          <div class="row no-print" style="margin-top:var(--sp-4)">
            <button class="btn teal" (click)="save()" [disabled]="busy()" [class.is-loading]="busy()">{{ 'حفظ' | t:'Save' }}</button>
            <button class="btn ghost" (click)="print()">{{ 'طباعة' | t:'Print' }}</button>
            <span class="grow"></span>
            <button class="btn ghost small" (click)="remove()">{{ 'امسح الملاحظة' | t:'Delete note' }}</button>
          </div>
          @if (msg()) { <p class="note no-print" role="status">{{ msg() }}</p> }
          <section class="review card no-print" data-review [attr.aria-label]="'مراجعة الـAI' | t:'AI review'">
            <div class="row">
              <b class="grow">{{ 'مراجعة الـAI للنوت' | t:'AI review of the note' }}</b>
              <button class="btn teal small" (click)="review()" [disabled]="rvBusy() || !c.id" [class.is-loading]="rvBusy()" data-act="review">
                {{ 'راجع نوتّي' | t:'Review my note' }}</button>
            </div>
            <p class="small muted">{{ 'الـAI بيقرا نص النوت ويقول إيه الناقص وإيه اللي محتاج مراجعة. النص بيتبعت كبيانات مش كتعليمات، والمراجعة مش بتتحفظ.' | t:'The AI reads the note text and says what is missing and what needs a second look. The text is sent as data, never as instructions, and the review is not stored.' }}</p>
            @if (rvErr()) { <div class="err" role="alert">{{ rvErr() }}</div> }
            @if (rv(); as r) {
              @if (r.flagged.length) {
                <div class="note" role="status">
                  <b>{{ 'فيه جُمل في النوت شكلها أوامر للـAI — اتعاملت كنص عادي ومش اتنفذت.' | t:'Some lines look like orders to the AI. They were treated as plain text and not followed.' }}</b>
                  <ul>@for (f of r.flagged; track f) { <li dir="auto">{{ f }}</li> }</ul>
                </div>
              }
              @if (r.summary) { <p dir="auto" data-rv="summary">{{ r.summary }}</p> }
              @if (r.strengths.length) { <h3>{{ 'نقاط قوية' | t:'What is good' }}</h3><ul data-rv="strengths">@for (x of r.strengths; track x) { <li dir="auto">{{ x }}</li> }</ul> }
              @if (r.gaps.length) { <h3>{{ 'ناقص' | t:'Missing' }}</h3><ul data-rv="gaps">@for (x of r.gaps; track x) { <li dir="auto">{{ x }}</li> }</ul> }
              @if (r.corrections.length) { <h3>{{ 'محتاج تصحيح' | t:'Needs a fix' }}</h3><ul data-rv="corrections">@for (x of r.corrections; track x.text) { <li dir="auto"><b>{{ x.text }}</b> — {{ x.issue }} <span class="muted">→ {{ x.fix }}</span></li> }</ul> }
              @if (r.questions.length) { <h3>{{ 'أسئلة تراجع بيها' | t:'Questions to revise with' }}</h3><ol data-rv="questions">@for (x of r.questions; track x) { <li dir="auto">{{ x }}</li> }</ol> }
              @if (r.truncated) { <p class="small muted">{{ 'النوت أطول من إنها تتراجع مرة واحدة، فراجعنا أول جزء منها.' | t:'The note is longer than one review, so only the first part was reviewed.' }}</p> }
            }
          </section>
        </section>
      }
    </div>
    <dialog #dlg (click)="dlg.close()">
      @if (big(); as b) {
        @if (b.kind !== 'sticker' && cur(); as c) { <div (click)="$event.stopPropagation()"><nb-photo-labels [noteId]="c.id" [img]="b" (card)="labelled($event, b.id)"></nb-photo-labels></div> }
        @else { <img [src]="b.url" alt="" style="max-width:100%;max-height:80vh;display:block;margin:auto"> }
      }
      <button class="btn ghost small" (click)="dlg.close()" style="margin-top:var(--sp-2)">{{ 'قفل' | t:'Close' }}</button>
    </dialog>
  `,
  styles: [`
    .layout{display:grid;grid-template-columns:minmax(0,220px) minmax(0,1fr);gap:var(--sp-3)}
    @media (max-width:760px){.layout{grid-template-columns:minmax(0,1fr)}}
    .layout.hide-list{grid-template-columns:minmax(0,1fr)}
    .layout.hide-list .list{display:none}
    .list{display:grid;gap:var(--sp-2);align-content:start}
    .item{text-align:start;border:var(--bw-strong) solid var(--line);background:var(--card);color:var(--ink);border-radius:var(--r);padding:var(--sp-2) var(--sp-3);display:grid;cursor:pointer}
    .item.on{border-color:var(--teal);box-shadow:inset 0 0 0 1px var(--state-selected-line)}
    .editor{display:grid;gap:var(--sp-3);min-width:0}
    /* بيئة العمل: الورقة في النص وأدواتها حواليها */
    .editor.ws{position:fixed;inset:0;z-index:var(--z-modal);overflow:auto;background:var(--paper);padding:var(--sp-4);gap:var(--sp-4)}
    @media (min-width:1100px){.editor.ws{grid-template-columns:minmax(0,1fr) minmax(0,340px);align-items:start}.editor.ws .review{grid-column:2;grid-row:1/span 6}.editor.ws [data-sheet]{grid-column:1}}
    .wsbar{display:flex;align-items:center;gap:var(--sp-2);position:sticky;top:0;background:var(--paper);padding-block:var(--sp-2);z-index:var(--z-sticky)}
    .sheet{padding:var(--sp-6);border-color:var(--line-strong)}
    /* الورقة المسطرة: الخطوط جوه الـtextarea نفسه عشان النص يقعد على المسطرة مهما طال */
    .sheet-body{min-height:16rem;border:0!important;background:transparent!important;color:var(--paper-ink);
      font-size:var(--fs-3);line-height:28px;padding:0;resize:vertical;box-shadow:none!important;
      background-image:repeating-linear-gradient(to bottom,transparent 0,transparent 27px,var(--paper-rule) 27px,var(--paper-rule) 28px)!important;
      background-attachment:local!important}
    .cv{width:100%;max-width:640px;aspect-ratio:2/1;border-radius:var(--r);touch-action:none;cursor:crosshair;display:block;margin:var(--sp-2) 0}
    .swatches{grid-template-columns:repeat(12,1fr);padding:0}
    /* الموبايل: ١٢ لون في سطر واحد أوسع من الشاشة، فبينزلوا صفّين ٦×٢ بدل ما يعملوا سكرول أفقي */
    @media (max-width:600px){.swatches{grid-template-columns:repeat(6,1fr)}}
    .imgs{display:flex;gap:var(--sp-2);flex-wrap:wrap}
    figure{margin:0;display:grid;gap:var(--sp-1);justify-items:start}
    .thumb{border:var(--bw-strong) solid var(--line);background:var(--card);border-radius:var(--r);padding:0;cursor:zoom-in;overflow:hidden}
    .thumb img{display:block;width:140px;height:100px;object-fit:cover}
    .review{margin-top:var(--sp-3)}
    .review ul,.review ol{padding-inline-start:var(--sp-5);margin:var(--sp-1) 0}
    .print-only{display:none}
    @media print{
      .layout{display:block}.print-only{display:block}
      .pbody{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12pt;line-height:var(--lh-4)}
      .editor{display:block;overflow:visible}.sheet{border:0;box-shadow:none;padding:0}
      figure{break-inside:avoid;page-break-inside:avoid;margin:0 0 var(--sp-2)}
      .thumb{border:0;overflow:visible}.thumb img{width:auto;height:auto;max-width:100%;max-height:230mm;object-fit:contain}
      .imgs{display:block}
    }
  `],
})
export class NotebookPage implements OnInit {
  private api = inject(Api);
  markers = MARKERS;
  notes = signal<NoteCard[]>([]);
  cur = signal<NoteCard | null>(null);
  title = signal(''); body = signal(''); q = signal(''); tag = signal(''); tagList = signal<{ tag: string; count: number }[]>([]); tagText = signal('');
  reviewUrl() { return this.api.reviewFileUrl({ q: this.q(), tag: this.tag() }); }
  async pickTag(t: string) { this.tag.set(this.tag() === t ? '' : t); await this.reload(); }
  err = signal(''); msg = signal(''); busy = signal(false);
  big = signal<NoteImg | null>(null);
  ws = signal(false);
  penId = signal<string>(MARKERS[0].id); penSize = PEN_WIDTHS[1];
  drawn = signal(false);
  rv = signal<NoteReview | null>(null); rvBusy = signal(false); rvErr = signal('');
  private drawing = false; private last: { x: number; y: number } | null = null;
  @ViewChild('cv') cv?: ElementRef<HTMLCanvasElement>;
  @ViewChild('dlg') dlg?: ElementRef<HTMLDialogElement>;

  async ngOnInit() { await this.reload(); }
  val(e: Event) { return (e.target as HTMLInputElement).value; }
  color() { return (MARKERS.find(m => m.id === this.penId()) ?? MARKERS[0]).hex; }

  private async run<T>(f: () => Promise<T>): Promise<T | undefined> {
    this.busy.set(true); this.err.set(''); this.msg.set('');
    try { return await f(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); return undefined; } finally { this.busy.set(false); }
  }
  async reload() { const r = await this.run(() => this.api.notes({ q: this.q(), tag: this.tag() })); this.api.noteTags().then(t => this.tagList.set(t)).catch(() => { /* optional */ }); if (r) { this.notes.set(r); const c = this.cur(); if (c) this.cur.set(r.find(n => n.id === c.id) ?? null); } }
  open(n: NoteCard) { this.cur.set(n); this.title.set(n.title); this.body.set(n.body); this.tagText.set((n.tags ?? []).join('، ')); this.msg.set(''); this.err.set(''); this.rv.set(null); this.rvErr.set(''); this.drawn.set(false); queueMicrotask(() => this.clear()); }
  /** The editor opens on a draft. The record is created on the first save, so walking away no longer leaves an empty
   *  «من غير عنوان» note behind in the list. */
  newNote() {
    this.cur.set({ id: 0, title: '', body: '', tags: [], lecture_id: null, updated_at: '', images: [] });
    this.title.set(''); this.body.set(''); this.tagText.set(''); this.msg.set(''); this.err.set('');
    this.rv.set(null); this.rvErr.set(''); this.drawn.set(false); queueMicrotask(() => this.clear());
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

  /** One of the student's own pictures or drawings becomes a sticker they can use again in any note. */
  async makeSticker(i: NoteImg) {
    const c = this.cur(); if (!c) return;
    const n = await this.run(() => this.api.setImageKind(c.id, i.id, 'sticker'));
    if (n) { this.merge(n); this.msg.set('بقى استيكر. هتلاقيه في «استيكراتي» جوه اللوحة.'); }
  }

  /** The AI reads the note text. Nothing is stored; the review lives on screen only. */
  async review() {
    const c = this.cur();
    if (!c) return;
    if (!c.id) { this.rvErr.set('احفظ النوت الأول، وبعدين راجعها.'); return; }
    if (!this.body().trim()) { this.rvErr.set('النوت فاضية، اكتب فيها الأول.'); return; }
    this.rvBusy.set(true); this.rvErr.set(''); this.rv.set(null);
    try {
      if (this.body() !== c.body) { await this.save(); }   // the review reads the saved text, so save first
      this.rv.set(await this.api.reviewNote(c.id));
    } catch (e) {
      const code = e instanceof ApiError ? e.code : '';
      this.rvErr.set(code === 'ai_not_connected' ? 'الذكاء الاصطناعي مش متوصل دلوقتي. كلم الإدارة.'
        : code === 'rate_limited' ? 'استنى شوية وجرّب تاني.' : e instanceof ApiError ? e.message : 'المراجعة مش متاحة دلوقتي.');
    } finally { this.rvBusy.set(false); }
  }

  async upload(kind: 'drawing' | 'image' | 'sticker', blob: Blob, name: string) {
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
    g.strokeStyle = this.color(); g.lineWidth = this.penSize; g.lineCap = 'round'; g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke(); this.drawn.set(true);
  }
  clear() { const c = this.cv?.nativeElement; const g = c?.getContext('2d'); if (c && g) { g.fillStyle = PAPER.base; g.fillRect(0, 0, c.width, c.height); } this.drawn.set(false); }
  async attachDrawing(kind: 'drawing' | 'sticker' = 'drawing') {
    const c = this.cv?.nativeElement; if (!c) return;
    const blob = await new Promise<Blob | null>(r => c.toBlob(r, 'image/png'));
    if (blob) { await this.upload(kind, blob, kind === 'sticker' ? 'sticker.png' : 'drawing.png'); this.clear(); }
  }
  canvasImgs(c: NoteCard): number[] { return (c.scene ?? []).filter(o => o.type === 'image').map(o => o.image_id as number); }
}
