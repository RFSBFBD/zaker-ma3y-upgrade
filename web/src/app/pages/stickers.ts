import { Component, ElementRef, OnInit, ViewChild, inject, input, output, signal } from '@angular/core';
import { Api, ApiError, Layout, LibItem, NoteCard, NoteImg } from '../api';
import { Prefs, T } from '../i18n';
import { ModelViewer } from './model-viewer';

/** Docked library bar plus the sticker board of one note. Tap or drag a library item to add it as a sticker; drag a sticker to move it,
 *  pinch (two fingers) or use the buttons to resize and rotate. Each library item is one stored file shared by faculty; adding it copies
 *  one preview into THIS student's note (counted in their quota) with its credit line. */
@Component({
  selector: 'nb-stickers',
  imports: [T, ModelViewer],
  styles: [`
    :host{display:block}
    .board{position:relative;width:100%;aspect-ratio:4/3;border:1.5px dashed var(--line);border-radius:12px;background:#fff8;overflow:hidden;margin:.4rem 0;touch-action:pan-y}
    .st{position:absolute;width:30%;transform-origin:center;touch-action:none;cursor:grab;user-select:none;-webkit-user-drag:none;border-radius:6px}
    .st.sel{outline:2px solid var(--ink,#133);outline-offset:2px}
    .hint{position:absolute;inset:0;display:grid;place-items:center;color:var(--mute);font-size:.85rem;pointer-events:none;padding:.5rem;text-align:center}
    .tools{display:flex;gap:.3rem;flex-wrap:wrap;margin:.3rem 0}
    .tools button{min-width:40px;min-height:40px}
    .dock{position:static;margin-top:.3rem;background:var(--card,#fff);border-top:1px solid var(--line);padding:.4rem 0;z-index:3}
    .chips{display:flex;gap:.3rem;flex-wrap:wrap;margin-bottom:.3rem}
    .chips button{border:1.5px solid var(--line);background:var(--card);color:var(--ink);border-radius:99px;padding:.15rem .6rem;cursor:pointer;font-size:.8rem}
    .chips button[aria-pressed=true]{background:var(--ink);color:var(--card)}
    .strip{display:flex;gap:.4rem;overflow-x:auto;padding-bottom:.2rem}
    .it{flex:0 0 auto;width:64px;border:1.5px solid var(--line);border-radius:10px;background:#fff;padding:2px;cursor:pointer;text-align:center;font-size:.65rem}
    .it img{width:100%;height:52px;object-fit:contain;display:block;-webkit-user-drag:auto}
    .it .t{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .itw{flex:0 0 auto;display:grid;gap:2px;justify-items:center}
    .v3{border:1.5px solid var(--line);background:var(--ink);color:#fff;border-radius:8px;min-width:44px;min-height:32px;cursor:pointer;font-size:.75rem}
    .cr{font-size:.7rem;color:var(--mute);margin:.2rem 0}
    @media print{.board{border:0;background:none;break-inside:avoid;page-break-inside:avoid;-webkit-print-color-adjust:exact;print-color-adjust:exact}.st{outline:0!important;cursor:default}.cr{color:#000;font-size:8pt}}
  `],
  template: `
    @if (stickers().length) {
      <div class="board" #board (dragover)="$event.preventDefault()" (drop)="drop($event)" role="group" [attr.aria-label]="'لوحة الاستيكرز' | t:'Sticker board'">
        @for (s of stickers(); track s.id) {
          <img class="st" [class.sel]="sel() === s.id" [src]="s.url" [alt]="''" draggable="false" tabindex="0"
               [style.left.%]="(s.layout?.x ?? .5) * 100" [style.top.%]="(s.layout?.y ?? .5) * 100"
               [style.transform]="'translate(-50%,-50%) rotate(' + (s.layout?.rot ?? 0) + 'deg) scale(' + (s.layout?.scale ?? 1) + ')'"
               (pointerdown)="down($event, s)" (pointermove)="move($event, s)" (pointerup)="up($event, s)" (pointercancel)="up($event, s)" (focus)="sel.set(s.id)" (keydown)="key($event, s)">
        }
      </div>
      @if (selected(); as s) {
        <div class="tools no-print" role="toolbar" [attr.aria-label]="'التحكم في الاستيكر' | t:'Sticker controls'">
          <button class="btn ghost small" (click)="nudge(s, 0, 0, 0.15, 0)" [attr.aria-label]="'كبّر' | t:'Larger'">＋</button>
          <button class="btn ghost small" (click)="nudge(s, 0, 0, -0.15, 0)" [attr.aria-label]="'صغّر' | t:'Smaller'">－</button>
          <button class="btn ghost small" (click)="nudge(s, 0, 0, 0, -15)" [attr.aria-label]="'لف يسار' | t:'Rotate left'">⟲</button>
          <button class="btn ghost small" (click)="nudge(s, 0, 0, 0, 15)" [attr.aria-label]="'لف يمين' | t:'Rotate right'">⟳</button>
          <button class="btn ghost small" (click)="removed.emit(s)">{{ 'شيل' | t:'Remove' }}</button>
        </div>
      }
      @if (credits().length) { <div class="cr">@for (c of credits(); track c) { <div dir="ltr">{{ c }}</div> }</div> }
    } @else if (dock()) {
      <div class="board" #board (dragover)="$event.preventDefault()" (drop)="drop($event)"><div class="hint">{{ 'اسحب أو دوس على صورة من المكتبة تحت عشان تضيفها هنا' | t:'Drag or tap a library item below to add it here' }}</div></div>
    }
    @if (view(); as v) { <nb-model-viewer [item]="v" [noteId]="noteId()" (card)="card.emit($event)" (close)="view.set(null)"></nb-model-viewer> }
    @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
    @if (dock()) { <div class="dock no-print" role="region" [attr.aria-label]="'مكتبة الصور والمجسمات' | t:'Image and 3D library'">
      @if (subjects().length) { <div class="chips">
        @if (mine().length) { <button [attr.aria-pressed]="!subject() && showMine()" (click)="filter('', true)">{{ 'موادي' | t:'My subjects' }}</button> }
        <button [attr.aria-pressed]="!subject() && !showMine()" (click)="filter('')">{{ 'الكل' | t:'All' }}</button>
        @for (x of subjects(); track x) { <button [attr.aria-pressed]="subject() === x" (click)="filter(x)">{{ x }}</button> }</div> }
      <div class="strip">
        @for (i of items(); track i.id) {
          <div class="itw">
            <button class="it" draggable="true" (dragstart)="drag($event, i)" (click)="add(i)" [attr.aria-label]="(prefs.lang() === 'en' && i.title_en ? i.title_en : i.title)">
              <img [src]="i.preview_url" alt="" loading="lazy" draggable="false"><span class="t" dir="auto">{{ prefs.lang() === 'en' && i.title_en ? i.title_en : i.title }}</span></button>
            @if (i.model_url) { <button class="v3" (click)="view.set(i)" [attr.aria-label]="'افتح المجسم 3D: ' + i.title">3D</button> }
          </div>
        }
        @if (!items().length) { <span class="small muted">{{ 'مفيش حاجة منشورة لكليتك لسه.' | t:'Nothing is published for your faculty yet.' }}</span> }
      </div>
    </div> }`,
})
export class Stickers implements OnInit {
  noteId = input.required<number>();
  images = input.required<NoteImg[]>();
  /** sticker ids already placed on the note canvas (shown there, not on this board) */
  onCanvas = input<number[]>([]);
  /** false when the note canvas already shows the library dock */
  dock = input(true);
  card = output<NoteCard>();
  removed = output<NoteImg>();
  private api = inject(Api);
  prefs = inject(Prefs);
  items = signal<LibItem[]>([]); subjects = signal<string[]>([]); subject = signal(''); mine = signal<string[]>([]); showMine = signal(false); sel = signal<number | null>(null); view = signal<LibItem | null>(null); err = signal('');
  @ViewChild('board') board?: ElementRef<HTMLElement>;
  private ptrs = new Map<number, { x: number; y: number }>();
  private gest: { s: NoteImg; l: Layout; d: number; a: number } | null = null;
  private cur: Layout | null = null;

  stickers() { return this.images().filter(i => i.kind === 'sticker' && !this.onCanvas().includes(i.id)); }
  selected() { return this.stickers().find(s => s.id === this.sel()) ?? null; }
  credits() { return [...new Set(this.stickers().map(s => s.attribution).filter((x): x is string => !!x))]; }
  async ngOnInit() {
    try { const m = await this.api.mySubjects(); this.mine.set(m.chosen); this.subjects.set(m.available); } catch { /* the bar still works without it */ }
    await this.filter('', this.mine().length > 0);   // followed subjects first when the student chose some
  }
  async filter(sub: string, mine = false) {
    this.subject.set(sub); this.showMine.set(mine && !sub);
    try {
      const r = await this.api.library(sub, mine); this.items.set(r);
      if (!this.subjects().length) this.subjects.set([...new Set(r.flatMap(i => i.subjects))].sort());
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
  }
  drag(e: DragEvent, i: LibItem) { e.dataTransfer?.setData('text/x-nb-lib', String(i.id)); e.dataTransfer!.effectAllowed = 'copy'; }
  async drop(e: DragEvent) { e.preventDefault(); const id = +(e.dataTransfer?.getData('text/x-nb-lib') ?? 0); const it = this.items().find(x => x.id === id); if (it) await this.add(it); }
  async add(i: LibItem) {
    this.err.set('');
    try { const n = await this.api.addSticker(this.noteId(), i.id); this.card.emit(n); const st = n.images.filter(x => x.kind === 'sticker'); this.sel.set(st[st.length - 1]?.id ?? null); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
  }
  private rect() { return this.board!.nativeElement.getBoundingClientRect(); }
  private lay(s: NoteImg): Layout { return { ...(s.layout ?? { x: .5, y: .5, scale: 1, rot: 0 }) }; }
  down(e: PointerEvent, s: NoteImg) {
    this.sel.set(s.id); (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
    this.ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    this.begin(s);
  }
  private begin(s: NoteImg) {
    const p = [...this.ptrs.values()];
    this.cur = this.lay(s);
    this.gest = { s, l: { ...this.cur }, d: p.length > 1 ? Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) : 0, a: p.length > 1 ? Math.atan2(p[1].y - p[0].y, p[1].x - p[0].x) : 0 };
  }
  move(e: PointerEvent, s: NoteImg) {
    const prev = this.ptrs.get(e.pointerId); if (!prev || !this.gest || !this.cur) return;
    const now = { x: e.clientX, y: e.clientY }; this.ptrs.set(e.pointerId, now);
    const r = this.rect(); const p = [...this.ptrs.values()];
    if (p.length >= 2 && this.gest.d > 0) {
      const d = Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y), a = Math.atan2(p[1].y - p[0].y, p[1].x - p[0].x);
      this.cur.scale = this.gest.l.scale * d / this.gest.d; this.cur.rot = this.gest.l.rot + (a - this.gest.a) * 180 / Math.PI;
    } else if (p.length === 1) {
      this.cur.x = Math.min(1, Math.max(0, this.cur.x + (now.x - prev.x) / r.width)); this.cur.y = Math.min(1, Math.max(0, this.cur.y + (now.y - prev.y) / r.height));
    }
    this.preview(s, this.cur);
  }
  async up(e: PointerEvent, s: NoteImg) {
    if (!this.ptrs.delete(e.pointerId)) return;
    const l = this.cur; this.gest = null;
    if (this.ptrs.size) { this.begin(s); if (this.cur && l) this.cur = { ...l }; return; }
    this.cur = null; if (l) await this.save(s, l);
  }
  private preview(s: NoteImg, l: Layout) { s.layout = { ...l }; }
  async nudge(s: NoteImg, dx: number, dy: number, ds: number, dr: number) {
    const l = this.lay(s); l.x += dx; l.y += dy; l.scale = Math.min(3, Math.max(0.3, l.scale + ds)); l.rot += dr; await this.save(s, l);
  }
  key(e: KeyboardEvent, s: NoteImg) {
    const k: Record<string, [number, number]> = { ArrowLeft: [-.03, 0], ArrowRight: [.03, 0], ArrowUp: [0, -.03], ArrowDown: [0, .03] };
    if (k[e.key]) { e.preventDefault(); this.nudge(s, k[e.key][0], k[e.key][1], 0, 0); }
  }
  private async save(s: NoteImg, l: Layout) {
    this.err.set('');
    try { this.card.emit(await this.api.setLayout(this.noteId(), s.id, l)); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); }
  }
}
