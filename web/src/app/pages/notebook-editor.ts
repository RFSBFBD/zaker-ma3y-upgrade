import { Component, ElementRef, HostListener, OnDestroy, OnInit, ViewChild, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Api, ApiError, NbAsset, NbCard, NbDocument, NbElement, NbElementType, NbModelItem, NbPageBlock, NbStickerItem, NbStyle } from '../api';
import { PageShot, pagesToPdf, shootSvg } from './notebook-pdf';
import { HIGHLIGHTERS, MARKERS, PAPER, PEN_WIDTHS, PENS } from '../ds-tokens';
import { T } from '../i18n';
import { NotebookModel } from './notebook-model';

type Tool = 'select' | 'hand' | 'pen' | 'highlighter' | 'eraser' | 'text' | 'sticky' | 'arrow' | 'line' | 'rect' | 'ellipse';

interface View { x: number; y: number; w: number; h: number }
/** One undoable change, stored as the elements it touched: before and after. Not a copy of the document. */
interface Op {
  label: string;
  before: NbElement[];
  after: NbElement[];
  /** A page move is history too, but it changes no element: the snapshots stay empty and this carries the slots. */
  page?: { from: number; to: number };
}
interface TextLine { text: string; dir: 'rtl' | 'ltr'; x: number; y: number; anchor: string }
interface Draft { tool: Tool; points: number[][]; rect: { x: number; y: number; w: number; h: number } }
type DragKind = 'move' | 'resize' | 'rotate' | 'pan' | 'marquee' | 'erase';
interface Drag {
  kind: DragKind; start: { x: number; y: number }; view: View; before: NbElement[];
  handle?: string; center?: { x: number; y: number }; startAngle?: number; moved?: boolean;
}

const W = 1000;             // world width; every element coordinate is a fraction of the board
const BOARD_H = 750;        // 4:3 board
const PAGE_H = 1414;        // A4 page
const MIN_SIZE = 0.02;
const HISTORY = 200;
const STASH_MS = 900;

/**
 * The notebook workspace: a board you can zoom and pan, or a page that behaves like paper, with pen, highlighter,
 * text, sticky notes, arrows, lines, shapes and an eraser. Every change is an operation on the document (add / patch /
 * remove), so undo and redo replay operations rather than restoring whole snapshots. Saves are versioned: the editor
 * sends the revision it holds, and a conflict brings the server's copy back instead of overwriting it.
 */
@Component({
  selector: 'nb-editor',
  imports: [T, RouterLink, NotebookModel],
  templateUrl: './notebook-editor.html',
  styleUrl: './notebook-editor.css',
})
export class NotebookEditor implements OnInit, OnDestroy {
  private api = inject(Api);
  private route = inject(ActivatedRoute);

  @ViewChild('stage') stage?: ElementRef<SVGSVGElement>;
  @ViewChild('file') fileInput?: ElementRef<HTMLInputElement>;
  @ViewChild('wrap') wrap?: ElementRef<HTMLElement>;

  readonly id = signal(0);
  readonly title = signal('');
  readonly version = signal(0);
  readonly mode = signal<'canvas' | 'page'>('canvas');
  /** Page mode only: the pages other than the one being edited, plus the current one. */
  readonly pages = signal<NbPageBlock[]>([]);
  readonly pageIdx = signal(0);
  readonly pageCount = computed(() => (this.mode() === 'page' ? Math.max(1, this.pages().length) : 1));
  readonly pdfMode = signal<'raster' | 'off'>('raster');
  readonly pdfBusy = signal(false);
  readonly elements = signal<NbElement[]>([]);
  readonly view = signal<View>({ x: 0, y: 0, w: W, h: BOARD_H });
  readonly tool = signal<Tool>('pen');
  readonly color = signal<string>(PENS[0].hex);
  readonly alpha = signal(1);
  readonly width = signal<number>(PEN_WIDTHS[1]);
  readonly sel = signal<string[]>([]);
  readonly status = signal('');
  readonly error = signal('');
  readonly conflict = signal<{ version: number; document?: NbDocument } | null>(null);
  readonly loading = signal(true);
  readonly draft = signal<Draft | null>(null);
  readonly marquee = signal<{ x: number; y: number; w: number; h: number } | null>(null);
  readonly stash = signal<{ at: number } | null>(null);
  readonly histLen = signal(0);
  readonly assets = signal<NbAsset[]>([]);
  readonly pickerOpen = signal(false);
  readonly stickersOpen = signal(false);
  readonly stickers = signal<NbStickerItem[]>([]);
  readonly modelsOpen = signal(false);
  readonly models = signal<NbModelItem[]>([]);
  readonly modelCats = signal<{ key: string; count: number }[]>([]);
  readonly modelCat = signal('');
  /** What the atlas says about the selected model's meshes. `null` while nothing is selected. */
  readonly assetAtlas = signal<{ asset_id: number; mapped: boolean; structures: { key: string; name_ar: string }[] } | null>(null);
  readonly pdfScale = signal(2);
  readonly stickerCats = signal<{ key: string; count: number }[]>([]);
  readonly stickerCat = signal('');
  readonly stickerBusy = signal(false);
  readonly compositionOpen = signal(false);
  readonly atlasOpen = signal(false);
  readonly atlasOrgs = signal<{ key: string; name_ar: string; name_en: string; systems?: number; structures?: number }[]>([]);
  readonly atlasOrg = signal('human');
  readonly atlasSystems = signal<{ key: string; name_ar: string; name_en: string;
    structures: { key: string; name_ar: string; name_en: string; children: any[] }[] }[]>([]);
  readonly noteDraft = signal('');
  /** The spot on the model the next note will point at, in model space. */
  readonly pendingPoint = signal<number[] | null>(null);
  readonly anchors = signal<{ id: string; x: number; y: number; visible: boolean }[]>([]);
  /** Every 3D element on the page, selected or not: the unselected ones get buttons over their static card. */
  readonly modelled = computed(() => this.elements().filter(e => e.type === 'model3d' || e.type === 'sticker3d'));
  private dragStickerItem: NbStickerItem | null = null;
  readonly uploading = signal(false);
  readonly structures = signal<string[]>([]);
  readonly futureLen = signal(0);

  readonly pens = PENS;
  readonly markers = MARKERS;
  readonly highlighters = HIGHLIGHTERS;
  readonly penWidths = PEN_WIDTHS;

  private ops: Op[] = [];
  private future: Op[] = [];
  private drag: Drag | null = null;
  private saveTimer: ReturnType<typeof setTimeout> | null = null;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private saving = false;
  private queued = false;
  private space = false;
  private textBefore: NbElement | null = null;

  readonly H = computed(() => (this.mode() === 'page' ? PAGE_H : BOARD_H));
  readonly canUndo = computed(() => this.histLen() > 0);
  readonly canRedo = computed(() => this.futureLen() > 0);
  readonly ordered = computed(() => [...this.elements()].sort((a, b) => a.z - b.z));
  readonly selected = computed(() => {
    const ids = this.sel();
    return this.elements().filter(e => ids.includes(e.id));
  });
  readonly single = computed(() => (this.selected().length === 1 ? this.selected()[0] : null));
  readonly modelEl = computed(() => {
    const one = this.single();
    return one && (one.type === 'model3d' || one.type === 'sticker3d') ? one : null;
  });
  readonly bbox = computed(() => this.bboxOf(this.selected()));
  readonly zoomPct = computed(() => Math.round((W / this.view().w) * 100));

  ngOnInit() {
    const raw = this.route.snapshot.paramMap.get('id') ?? '';
    const n = Number(raw);
    if (Number.isFinite(n) && n > 0) void this.load(n);
    else void this.create();
  }

  ngOnDestroy() {
    if (this.saveTimer) clearTimeout(this.saveTimer);
    if (this.retryTimer) clearTimeout(this.retryTimer);
  }

  // ---------------------------------------------------------------- load / save

  private async load(id: number) {
    this.loading.set(true);
    try {
      const card = await this.api.notebook(id);
      this.adopt(card);
      void this.api.notebookExport().then(c => this.pdfMode.set(c.pdf)).catch(() => { /* keep the default */ });
      const draft = this.readStash();
      if (draft) this.stash.set({ at: draft.at });
    } catch (e) {
      this.error.set(this.msg(e));
    } finally {
      this.loading.set(false);
    }
  }

  private async create() {
    try {
      const card = await this.api.createNotebook({ title: 'نوتبوك جديد', mode: 'canvas' });
      this.adopt(card);
      history.replaceState(null, '', `/notebook/${card.id}`);
    } catch (e) {
      this.error.set(this.msg(e));
    } finally {
      this.loading.set(false);
    }
  }

  private adopt(card: NbCard) {
    this.id.set(card.id);
    this.title.set(card.title);
    this.version.set(card.version);
    const doc = card.document;
    this.mode.set(doc?.mode === 'page' ? 'page' : 'canvas');
    this.applyDoc(doc);
    this.sel.set([]);
    this.ops = [];
    this.future = [];
    this.histLen.set(0);
    this.futureLen.set(0);
    this.view.set(this.mode() === 'page'
      ? { x: 0, y: 0, w: W, h: PAGE_H }
      : { x: 0, y: 0, w: W, h: BOARD_H });
    this.status.set(`نسخة ${card.version}`);
  }

  private doc(): NbDocument {
    if (this.mode() === 'page') {
      // version 2: one block per page, so adding or deleting a page never rewrites the others
      return {
        schema: 'nibras.notebook/v1',
        schema_version: 2,
        mode: 'page',
        page: { size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36 },
        pages: this.pagesWithBuffer(),
        elements: [],
        assets: [],
        meta: {},
      };
    }
    return {
      schema: 'nibras.notebook/v1',
      schema_version: 1,
      mode: 'canvas',
      page: null,
      elements: this.elements(),
      assets: [],
      meta: {},
    };
  }

  /** One place that turns a stored document into editor state, whichever version wrote it. */
  private applyDoc(doc: NbDocument | undefined) {
    const pages = (doc?.pages ?? []).map(p => ({ ...p, elements: (p.elements ?? []).map(e => ({ ...e })) }));
    if (pages.length) {
      this.pages.set(pages);
      this.pageIdx.set(0);
      this.elements.set(pages[0].elements.map(e => ({ ...e })));
      return;
    }
    this.pages.set([]);
    this.pageIdx.set(0);
    this.elements.set((doc?.elements ?? []).map(e => ({ ...e })));
    if (this.mode() === 'page') this.seedPages();
  }

  // ---------------------------------------------------------------- pages

  private pagesWithBuffer(): NbPageBlock[] {
    const list = this.pages();
    if (!list.length) return [];
    return list.map((p, i) => (i === this.pageIdx() ? { ...p, elements: this.elements() } : p));
  }

  private blankPage(): NbPageBlock {
    const first = this.pages()[0];
    return {
      id: this.newPageId(),
      size: 'a4', width_pt: 595, height_pt: 842,
      background: first?.background ?? 'ruled', margin_pt: first?.margin_pt ?? 36,
      elements: [],
    };
  }

  private seedPages() {
    if (this.pages().length) return;
    this.pages.set([{
      id: 'p1', size: 'a4', width_pt: 595, height_pt: 842, background: 'ruled', margin_pt: 36,
      elements: this.elements().map(e => ({ ...e })),
    }]);
    this.pageIdx.set(0);
  }

  private newPageId(): string {
    const used = new Set(this.pages().map(p => p.id));
    let n = this.pages().length + 1;
    while (used.has('p' + n)) n++;
    return 'p' + n;
  }

  private loadPage(i: number) {
    this.pageIdx.set(i);
    this.elements.set(this.pages()[i].elements.map(e => ({ ...e })));
    this.sel.set([]);
    this.ops = [];
    this.future = [];
    this.histLen.set(0);
    this.futureLen.set(0);
    this.queueSave();
  }

  switchPage(i: number) {
    if (this.mode() !== 'page') return;
    if (i < 0 || i >= this.pageCount() || i === this.pageIdx()) return;
    this.pages.set(this.pagesWithBuffer());
    this.loadPage(i);
  }

  addPage() {
    if (this.mode() !== 'page') return;
    this.pages.set(this.pagesWithBuffer());
    const p = this.blankPage();
    this.pages.update(l => [...l, p]);
    this.loadPage(this.pages().length - 1);
    this.status.set(`صفحة ${this.pageIdx() + 1} من ${this.pageCount()}`);
  }

  dupPage() {
    if (this.mode() !== 'page') return;
    this.pages.set(this.pagesWithBuffer());
    const src = this.pages()[this.pageIdx()];
    const copy: NbPageBlock = {
      ...src, id: this.newPageId(),
      elements: src.elements.map(e => ({ ...e, id: this.uid(), geometry: { ...e.geometry }, content: { ...e.content }, style: { ...(e.style ?? {}) } })),
    };
    const at = this.pageIdx() + 1;
    this.pages.update(l => [...l.slice(0, at), copy, ...l.slice(at)]);
    this.loadPage(at);
  }

  /** Move the current page one slot earlier or later. The same page stays selected, and nothing on it is touched:
   *  element ids, annotations and each 3D element's camera travel with the page. Undoable through the normal stack. */
  movePage(dir: -1 | 1) {
    if (this.mode() !== 'page') return;
    const from = this.pageIdx();
    const to = from + dir;
    if (to < 0 || to >= this.pageCount()) return;
    this.pages.set(this.pagesWithBuffer());
    this.pages.update(l => {
      const copy = [...l];
      const [moved] = copy.splice(from, 1);
      copy.splice(to, 0, moved);
      return copy;
    });
    this.pageIdx.set(to);
    this.ops.push({ label: 'page', before: [], after: [], page: { from, to } });
    if (this.ops.length > HISTORY) this.ops.shift();
    this.future = [];
    this.histLen.set(this.ops.length);
    this.futureLen.set(0);
    this.queueSave();
    this.status.set(`صفحة ${to + 1} من ${this.pageCount()}`);
  }

  delPage() {
    if (this.mode() !== 'page' || this.pageCount() <= 1) return;
    this.pages.set(this.pagesWithBuffer());
    const i = this.pageIdx();
    this.pages.update(l => l.filter((_, k) => k !== i));
    this.loadPage(Math.min(i, this.pages().length - 1));
  }

  private queueSave() {
    this.status.set('لسه بنحفظ…');
    if (this.saveTimer) clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => void this.flush(), STASH_MS);
    this.writeStash();
  }

  private async flush(retry = 0) {
    if (!this.id()) return;
    if (this.saving) { this.queued = true; return; }
    this.saving = true;
    try {
      const card = await this.api.saveNotebook(this.id(), this.version(), crypto.randomUUID(), this.doc());
      this.version.set(card.version);
      this.status.set(`محفوظ · نسخة ${card.version}`);
      this.error.set('');
      this.conflict.set(null);
      this.clearStash();
    } catch (e) {
      const err = e as ApiError;
      if (err instanceof ApiError && err.status === 409) {
        const d = err.detail as { current_version?: number; document?: NbDocument } | undefined;
        this.conflict.set({ version: d?.current_version ?? this.version(), document: d?.document });
        this.status.set('فيه نسخة أحدث على السيرفر');
      } else if (retry < 3) {
        this.status.set('الحفظ وقع، بنحاول تاني…');
        this.retryTimer = setTimeout(() => void this.flush(retry + 1), 1500 * (retry + 1));
      } else {
        this.error.set('الحفظ فشل. شغلك محفوظ في المتصفح، وهنحاول تاني لما تشبك.');
        this.status.set('مش محفوظ على السيرفر');
      }
    } finally {
      this.saving = false;
      if (this.queued) { this.queued = false; void this.flush(); }
    }
  }

  /** Conflict: keep what is on screen and save it on top of the newer revision. */
  keepMine() {
    const c = this.conflict();
    if (!c) return;
    this.version.set(c.version);
    this.conflict.set(null);
    void this.flush();
  }

  /** Conflict: drop the local edits and open the server's copy. */
  takeTheirs() {
    const c = this.conflict();
    if (!c?.document) return;
    this.applyDoc(c.document);
    this.version.set(c.version);
    this.ops = [];
    this.future = [];
    this.histLen.set(0);
    this.futureLen.set(0);
    this.sel.set([]);
    this.conflict.set(null);
    this.status.set(`نسخة ${c.version}`);
  }

  private stashKey() { return `nb.editor.${this.id()}`; }

  private writeStash() {
    try {
      localStorage.setItem(this.stashKey(), JSON.stringify({ at: Date.now(), version: this.version(), document: this.doc() }));
    } catch { /* storage full or blocked: the server copy is still the source of truth */ }
  }

  private readStash(): { at: number; version: number; document: NbDocument } | null {
    try {
      const raw = localStorage.getItem(this.stashKey());
      return raw ? JSON.parse(raw) : null;
    } catch { return null; }
  }

  private clearStash() {
    try { localStorage.removeItem(this.stashKey()); } catch { /* nothing to clear */ }
    this.stash.set(null);
  }

  restoreStash() {
    const s = this.readStash();
    if (!s) { this.stash.set(null); return; }
    this.mode.set(s.document.mode === 'page' ? 'page' : 'canvas');
    this.applyDoc(s.document);
    this.status.set('رجّعنا الشغل اللي ما اتحفظش');
    this.stash.set(null);
    this.ops = [];
    this.future = [];
    this.histLen.set(0);
    this.futureLen.set(0);
  }

  dropStash() { this.clearStash(); }

  private msg(e: unknown) {
    if (e instanceof ApiError) return e.message;
    return 'حصلت مشكلة في الاتصال. جرّب تاني.';
  }

  // ---------------------------------------------------------------- geometry

  rectOf(el: NbElement) {
    const h = this.H();
    return { x: el.geometry.x * W, y: el.geometry.y * h, w: el.geometry.w * W, h: el.geometry.h * h };
  }

  private bboxOf(els: NbElement[]) {
    if (!els.length) return null;
    const rs = els.map(e => this.rectOf(e));
    const x = Math.min(...rs.map(r => r.x));
    const y = Math.min(...rs.map(r => r.y));
    const x2 = Math.max(...rs.map(r => r.x + r.w));
    const y2 = Math.max(...rs.map(r => r.y + r.h));
    return { x, y, w: x2 - x, h: y2 - y };
  }

  private toWorld(e: PointerEvent) {
    const svg = this.stage?.nativeElement;
    if (!svg) return { x: 0, y: 0 };
    const m = svg.getScreenCTM();
    if (!m) return { x: 0, y: 0 };
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    return { x: p.x, y: p.y };
  }

  private clamp01(v: number) { return Math.max(0, Math.min(1, v)); }

  private round(v: number) { return Math.round(v * 10000) / 10000; }

  // ---------------------------------------------------------------- history

  private pushOp(label: string, before: NbElement[], after: NbElement[]) {
    if (!before.length && !after.length) return;
    this.ops.push({ label, before: before.map(e => ({ ...e })), after: after.map(e => ({ ...e })) });
    if (this.ops.length > HISTORY) this.ops.shift();
    this.future = [];
    this.histLen.set(this.ops.length);
    this.futureLen.set(0);
    this.queueSave();
  }

  private applyOp(op: Op, inverse: boolean) {
    const put = inverse ? op.before : op.after;
    const drop = inverse ? op.after : op.before;
    const dropIds = new Set(drop.map(e => e.id));
    const putIds = new Set(put.map(e => e.id));
    this.elements.update(list => {
      const kept = list.filter(e => !dropIds.has(e.id) || putIds.has(e.id));
      const byId = new Map(kept.map(e => [e.id, e]));
      for (const e of put) byId.set(e.id, { ...e });
      return [...byId.values()];
    });
  }

  /** Puts a moved page back in its slot and keeps it selected. */
  private applyPageMove(op: Op, inverse: boolean) {
    const move = op.page;
    if (!move) return;
    const from = inverse ? move.to : move.from;
    const to = inverse ? move.from : move.to;
    this.pages.set(this.pagesWithBuffer());
    this.pages.update(l => {
      if (from < 0 || from >= l.length || to < 0 || to >= l.length) return l;
      const copy = [...l];
      const [moved] = copy.splice(from, 1);
      copy.splice(to, 0, moved);
      return copy;
    });
    this.pageIdx.set(to);
    this.elements.set((this.pages()[to]?.elements ?? []).map(e => ({ ...e })));
  }

  undo() {
    const op = this.ops.pop();
    if (!op) return;
    if (op.page) this.applyPageMove(op, true); else this.applyOp(op, true);
    this.future.push(op);
    this.histLen.set(this.ops.length);
    this.futureLen.set(this.future.length);
    this.pruneSel();
    this.queueSave();
  }

  redo() {
    const op = this.future.pop();
    if (!op) return;
    if (op.page) this.applyPageMove(op, false); else this.applyOp(op, false);
    this.ops.push(op);
    this.histLen.set(this.ops.length);
    this.futureLen.set(this.future.length);
    this.pruneSel();
    this.queueSave();
  }

  private pruneSel() {
    const live = new Set(this.elements().map(e => e.id));
    this.sel.update(ids => ids.filter(i => live.has(i)));
  }

  private nextZ() {
    const zs = this.elements().map(e => e.z);
    return zs.length ? Math.max(...zs) + 1 : 1;
  }

  private uid() { return 'e' + crypto.randomUUID().replace(/-/g, '').slice(0, 12); }

  // ---------------------------------------------------------------- editing

  private addEl(type: NbElementType, geometry: NbElement['geometry'], content: NbElement['content'], style?: NbElement['style']) {
    const el: NbElement = { id: this.uid(), type, geometry, content, style, z: this.nextZ(), locked: false, refs: [] };
    this.elements.update(list => [...list, el]);
    this.pushOp('add', [], [el]);
    return el;
  }

  private patchEl(before: NbElement, after: NbElement, label = 'patch') {
    if (JSON.stringify(before) === JSON.stringify(after)) return;
    this.elements.update(list => list.map(e => (e.id === after.id ? after : e)));
    this.pushOp(label, [before], [after]);
  }

  private removeSel() {
    const gone = this.selected().filter(e => !e.locked);
    if (!gone.length) return;
    const ids = new Set(gone.map(e => e.id));
    this.elements.update(list => list.filter(e => !ids.has(e.id)));
    this.sel.set([]);
    this.pushOp('delete', gone, []);
  }

  duplicate() {
    const src = this.selected();
    if (!src.length) return;
    const copies = src.map(e => ({
      ...e,
      id: this.uid(),
      z: this.nextZ(),
      geometry: { ...e.geometry, x: this.clamp01(e.geometry.x + 0.02), y: this.clamp01(e.geometry.y + 0.02) },
    }));
    this.elements.update(list => [...list, ...copies]);
    this.sel.set(copies.map(c => c.id));
    this.pushOp('duplicate', [], copies);
  }

  bringFront() {
    const one = this.single();
    if (!one) return;
    this.patchEl(one, { ...one, z: this.nextZ() }, 'front');
  }

  sendBack() {
    const one = this.single();
    if (!one) return;
    const zs = this.elements().map(e => e.z);
    this.patchEl(one, { ...one, z: (zs.length ? Math.min(...zs) : 1) - 1 }, 'back');
  }

  toggleLock() {
    const one = this.single();
    if (!one) return;
    this.patchEl(one, { ...one, locked: !one.locked }, 'lock');
  }

  snapshotText() { this.textBefore = this.single() ? { ...this.single()! } : null; }

  liveText(value: string) {
    const one = this.single();
    if (!one) return;
    this.elements.update(list => list.map(e => (e.id === one.id ? { ...e, content: { ...e.content, text: value } } : e)));
  }

  commitText() {
    const one = this.single();
    const before = this.textBefore;
    if (!one || !before) return;
    this.textBefore = null;
    this.patchEl(before, { ...one }, 'text');
  }

  setRotation(deg: number) {
    const one = this.single();
    if (!one) return;
    const before = { ...one };
    const r = Math.round(deg) % 360;
    this.elements.update(list => list.map(e => (e.id === one.id ? { ...e, geometry: { ...e.geometry, rotation: r } } : e)));
    this.patchEl(before, { ...one, geometry: { ...one.geometry, rotation: r } }, 'rotate');
  }

  // ---------------------------------------------------------------- pointer

  down(e: PointerEvent) {
    const target = e.target as Element | null;
    const w = this.toWorld(e);
    try { (e.currentTarget as SVGSVGElement | null)?.setPointerCapture?.(e.pointerId); } catch { /* stale or synthetic pointer: the drag still works */ }

    if (e.button === 1 || this.space || this.tool() === 'hand') {
      this.drag = { kind: 'pan', start: { x: e.clientX, y: e.clientY }, view: { ...this.view() }, before: [] };
      return;
    }

    const t = this.tool();

    if (t === 'select') {
      const handle = target?.closest?.('[data-handle]')?.getAttribute('data-handle');
      const box = this.bbox();
      if (handle && box) {
        const center = { x: box.x + box.w / 2, y: box.y + box.h / 2 };
        if (handle === 'rot') {
          this.drag = {
            kind: 'rotate', start: w, view: { ...this.view() }, before: this.selected().map(x => ({ ...x })), center,
            startAngle: (Math.atan2(w.y - center.y, w.x - center.x) * 180) / Math.PI,
          };
        } else {
          this.drag = { kind: 'resize', start: w, view: { ...this.view() }, before: this.selected().map(x => ({ ...x })), handle };
        }
        return;
      }
      const hitId = target?.closest?.('[data-id]')?.getAttribute('data-id');
      if (hitId) {
        const el = this.elements().find(x => x.id === hitId);
        if (el?.locked) { this.sel.set([hitId]); return; }
        this.sel.update(ids => (ids.includes(hitId) ? ids : [hitId]));
        this.drag = { kind: 'move', start: w, view: { ...this.view() }, before: this.selected().map(x => ({ ...x })) };
        return;
      }
      this.sel.set([]);
      this.drag = { kind: 'marquee', start: w, view: { ...this.view() }, before: [] };
      this.marquee.set({ x: w.x, y: w.y, w: 0, h: 0 });
      return;
    }

    if (t === 'eraser') {
      this.drag = { kind: 'erase', start: w, view: { ...this.view() }, before: [] };
      this.eraseAt(w);
      return;
    }

    if (t === 'text' || t === 'sticky') {
      const el = t === 'text'
        ? this.addEl('text', { x: this.clamp01(w.x / W), y: this.clamp01(w.y / this.H()), w: 0.3, h: 0.08 },
          { text: '' }, { font_size: 18, color: this.color() })
        : this.addEl('sticky', { x: this.clamp01(w.x / W - 0.06), y: this.clamp01(w.y / this.H() - 0.04), w: 0.14, h: 0.11 },
          { text: '' }, { background: '#FBF0B2' });
      this.tool.set('select');
      this.sel.set([el.id]);
      return;
    }

    this.draft.set({ tool: t, points: [[this.clamp01(w.x / W), this.clamp01(w.y / this.H()), e.pressure || 0.5]], rect: { x: w.x, y: w.y, w: 0, h: 0 } });
  }

  move(e: PointerEvent) {
    const d = this.drag;
    const w = this.toWorld(e);
    const H = this.H();

    if (!d) {
      const dr = this.draft();
      if (!dr) return;
      if (dr.tool === 'pen' || dr.tool === 'highlighter') {
        const pts = dr.points;
        const last = pts[pts.length - 1];
        const nx = this.clamp01(w.x / W);
        const ny = this.clamp01(w.y / H);
        if (Math.abs(nx - last[0]) * W + Math.abs(ny - last[1]) * H < 1.5) return;
        this.draft.set({ ...dr, points: [...pts, [this.round(nx), this.round(ny), e.pressure || 0.5]] });
      } else {
        this.draft.set({ ...dr, rect: { x: Math.min(dr.rect.x, w.x), y: Math.min(dr.rect.y, w.y), w: Math.abs(w.x - dr.rect.x), h: Math.abs(w.y - dr.rect.y) } });
      }
      return;
    }

    if (d.kind === 'pan') {
      const rect = this.stage?.nativeElement.getBoundingClientRect();
      const scale = rect ? this.view().w / rect.width : 1;
      const v = d.view;
      this.view.set({ ...v, x: v.x - (e.clientX - d.start.x) * scale, y: v.y - (e.clientY - d.start.y) * scale });
      return;
    }

    if (d.kind === 'marquee') {
      this.marquee.set({ x: Math.min(d.start.x, w.x), y: Math.min(d.start.y, w.y), w: Math.abs(w.x - d.start.x), h: Math.abs(w.y - d.start.y) });
      return;
    }

    if (d.kind === 'erase') { this.eraseAt(w); return; }

    const dx = (w.x - d.start.x) / W;
    const dy = (w.y - d.start.y) / H;
    d.moved = true;

    if (d.kind === 'move') {
      const ids = new Set(d.before.map(b => b.id));
      this.elements.update(list => list.map(el => {
        if (!ids.has(el.id) || el.locked) return el;
        const b = d.before.find(x => x.id === el.id)!;
        return { ...el, geometry: { ...el.geometry, x: this.clamp01(b.geometry.x + dx), y: this.clamp01(b.geometry.y + dy) } };
      }));
      return;
    }

    if (d.kind === 'resize' && d.handle && d.before.length === 1) {
      const b = d.before[0];
      const r = { x: b.geometry.x, y: b.geometry.y, w: b.geometry.w, h: b.geometry.h };
      const h = d.handle;
      if (h.includes('e')) r.w = Math.max(MIN_SIZE, b.geometry.w + dx);
      if (h.includes('s')) r.h = Math.max(MIN_SIZE, b.geometry.h + dy);
      if (h.includes('w')) { const nw = Math.max(MIN_SIZE, b.geometry.w - dx); r.x = b.geometry.x + (b.geometry.w - nw); r.w = nw; }
      if (h.includes('n')) { const nh = Math.max(MIN_SIZE, b.geometry.h - dy); r.y = b.geometry.y + (b.geometry.h - nh); r.h = nh; }
      this.elements.update(list => list.map(el => (el.id === b.id
        ? { ...el, geometry: { ...el.geometry, x: this.clamp01(r.x), y: this.clamp01(r.y), w: Math.min(r.w, 1 - this.clamp01(r.x)), h: Math.min(r.h, 1 - this.clamp01(r.y)) } }
        : el)));
      return;
    }

    if (d.kind === 'rotate' && d.center && d.startAngle !== undefined && d.before.length === 1) {
      const b = d.before[0];
      const angle = (Math.atan2(w.y - d.center.y, w.x - d.center.x) * 180) / Math.PI;
      const rot = Math.round(((b.geometry.rotation ?? 0) + (angle - d.startAngle)) % 360);
      this.elements.update(list => list.map(el => (el.id === b.id ? { ...el, geometry: { ...el.geometry, rotation: rot } } : el)));
    }
  }

  up() {
    const d = this.drag;
    const dr = this.draft();
    this.drag = null;

    if (dr) {
      this.draft.set(null);
      this.commitDraft(dr);
      return;
    }
    if (!d) return;

    if (d.kind === 'marquee') {
      const box = this.marquee();
      this.marquee.set(null);
      if (box && box.w > 2 && box.h > 2) {
        const hits = this.elements()
          .filter(el => {
            const r = this.rectOf(el);
            return r.x < box.x + box.w && r.x + r.w > box.x && r.y < box.y + box.h && r.y + r.h > box.y;
          })
          .map(el => el.id);
        this.sel.set(hits);
      }
      return;
    }

    if ((d.kind === 'move' || d.kind === 'resize' || d.kind === 'rotate') && d.moved) {
      const after = this.elements().filter(e => d.before.some(b => b.id === e.id));
      this.pushOp(d.kind, d.before, after);
    }
  }

  dbl(e: MouseEvent) {
    const target = e.target as Element | null;
    const hitId = target?.closest?.('[data-id]')?.getAttribute('data-id');
    if (!hitId) return;
    const el = this.elements().find(x => x.id === hitId);
    if (!el || el.locked) return;
    if (el.type === 'text' || el.type === 'sticky' || el.type === 'annotation') {
      this.sel.set([hitId]);
      this.tool.set('select');
      setTimeout(() => (document.getElementById('nb-text') as HTMLTextAreaElement | null)?.focus(), 0);
    }
  }

  private commitDraft(dr: Draft) {
    const H = this.H();
    if (dr.tool === 'pen' || dr.tool === 'highlighter') {
      if (dr.points.length < 2) return;
      const xs = dr.points.map(p => p[0]);
      const ys = dr.points.map(p => p[1]);
      const x = Math.min(...xs);
      const y = Math.min(...ys);
      const w = Math.max(0.004, Math.max(...xs) - x);
      const h = Math.max(0.004, Math.max(...ys) - y);
      const high = dr.tool === 'highlighter';
      this.addEl(high ? 'highlighter' : 'stroke', { x, y, w, h }, {
        points: dr.points,
        color: high ? this.highlighterHex() : this.color(),
        width: high ? this.width() * 3 : this.width(),
        alpha: high ? 0.35 : this.alpha(),
      });
      return;
    }
    const r = dr.rect;
    if (r.w < 4 || r.h < 4) return;
    const g = { x: this.clamp01(r.x / W), y: this.clamp01(r.y / H), w: Math.min(r.w / W, 1 - this.clamp01(r.x / W)), h: Math.min(r.h / H, 1 - this.clamp01(r.y / H)) };
    if (dr.tool === 'arrow' || dr.tool === 'line') {
      this.addEl(dr.tool === 'arrow' ? 'arrow' : 'line', g, {
        points: [[r.x / W, r.y / H], [(r.x + r.w) / W, (r.y + r.h) / H]],
        color: this.color(), width: this.width(),
      });
      return;
    }
    this.addEl('shape', g, { color: this.color(), width: this.width(), meta: { shape: dr.tool } });
  }

  private highlighterHex() {
    const c = this.color();
    const found = HIGHLIGHTERS.find(h => h.hex === c);
    return found ? found.hex : HIGHLIGHTERS[0].hex;
  }

  private eraseAt(w: { x: number; y: number }) {
    const R = 14;
    const gone = this.elements().filter(el => {
      if (el.locked) return false;
      if (el.type === 'stroke' || el.type === 'highlighter') {
        const H = this.H();
        return (el.content.points ?? []).some(p => Math.abs(p[0] * W - w.x) < R && Math.abs(p[1] * H - w.y) < R);
      }
      const r = this.rectOf(el);
      return w.x > r.x && w.x < r.x + r.w && w.y > r.y && w.y < r.y + r.h;
    });
    if (!gone.length) return;
    const ids = new Set(gone.map(g => g.id));
    this.elements.update(list => list.filter(e => !ids.has(e.id)));
    this.sel.update(s => s.filter(i => !ids.has(i)));
    this.pushOp('erase', gone, []);
  }

  // ---------------------------------------------------------------- view

  zoom(factor: number, anchor?: { x: number; y: number }) {
    const v = this.view();
    const nw = Math.max(W * 0.12, Math.min(W * 1.6, v.w / factor));
    const nh = (nw / v.w) * v.h;
    const a = anchor ?? { x: v.x + v.w / 2, y: v.y + v.h / 2 };
    const fx = (a.x - v.x) / v.w;
    const fy = (a.y - v.y) / v.h;
    this.view.set({ x: a.x - fx * nw, y: a.y - fy * nh, w: nw, h: nh });
  }

  wheel(e: WheelEvent) {
    e.preventDefault();
    const w = this.toWorld(e as unknown as PointerEvent);
    this.zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, w);
  }

  zoomIn() { this.zoom(1.2); }
  zoomOut() { this.zoom(1 / 1.2); }

  resetView() {
    this.view.set(this.mode() === 'page' ? { x: 0, y: 0, w: W, h: PAGE_H } : { x: 0, y: 0, w: W, h: BOARD_H });
  }

  setMode(m: 'canvas' | 'page') {
    if (m === this.mode()) return;
    if (m === 'canvas') {
      if (this.pages().length > 1) {
        this.error.set('الوضع الحر صفحة واحدة. امسح الصفحات الزيادة الأول أو افتح صفحة جديدة بعدين.');
        return;
      }
      const only = this.pagesWithBuffer()[0];
      this.pages.set([]);
      this.pageIdx.set(0);
      if (only) this.elements.set(only.elements.map(e => ({ ...e })));
    } else {
      this.seedPages();
      this.pages.set(this.pagesWithBuffer());
      this.pageIdx.set(0);
    }
    this.mode.set(m);
    this.resetView();
    this.queueSave();
  }

  // ---------------------------------------------------------------- export

  private nextFrame(): Promise<void> {
    return new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r())));
  }

  /**
   * Download the notebook as a PDF. Raster: each page is captured exactly as the browser shaped it, so Arabic is
   * correct, but the text is pixels and cannot be selected or searched. The switch lives on the server
   * (`MSP_NOTEBOOK_PDF_EXPORT`), and the vector path is a documented follow-up with a font-licence decision.
   */
  async exportPdf() {
    if (this.pdfBusy() || this.pdfMode() === 'off') return;
    this.pdfBusy.set(true);
    const keep = this.pageIdx();
    try {
      const shots: PageShot[] = [];
      if (this.mode() === 'page') this.pages.set(this.pagesWithBuffer());
      const count = this.mode() === 'page' ? this.pageCount() : 1;
      for (let i = 0; i < count; i++) {
        if (this.mode() === 'page') this.elements.set(this.pages()[i].elements.map(e => ({ ...e })));
        this.sel.set([]);
        await this.nextFrame();
        const svg = document.querySelector<SVGSVGElement>('svg.nbx-stage');
        if (!svg) throw new Error('no_stage');
        shots.push(await shootSvg(svg, this.pdfScale()));
      }
      if (this.mode() === 'page') {
        this.pageIdx.set(keep);
        this.elements.set(this.pages()[keep].elements.map(e => ({ ...e })));
      }
      const blob = pagesToPdf(shots);
      const name = `${(this.title() || 'notebook').replace(/[\\/:*?"<>|]+/g, '-')}.pdf`;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      this.status.set(`PDF جاهز · ${shots.length} صفحة · النص صور مش قابل للتحديد`);
    } catch (e) {
      this.error.set(this.msg(e));
    } finally {
      this.pdfBusy.set(false);
    }
  }

  setTool(t: Tool) { this.tool.set(t); }

  pick(hex: string) { this.color.set(hex); }

  setWidth(w: number) { this.width.set(w); }

  // ---------------------------------------------------------------- keys

  @HostListener('window:keydown', ['$event'])
  key(e: KeyboardEvent) {
    const t = e.target as HTMLElement | null;
    const typing = !!t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
    if (e.code === 'Space' && !typing) { this.space = true; return; }
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) this.redo(); else this.undo(); return; }
    if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); this.redo(); return; }
    if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); void this.flush(); return; }
    if (mod && e.key.toLowerCase() === 'd') { e.preventDefault(); this.duplicate(); return; }
    if (typing) return;
    if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); this.removeSel(); return; }
    if (e.key === 'Escape') { this.tool.set('select'); this.sel.set([]); return; }
    const map: Record<string, Tool> = { v: 'select', h: 'hand', p: 'pen', m: 'highlighter', e: 'eraser', t: 'text', s: 'sticky', a: 'arrow', l: 'line', r: 'rect', o: 'ellipse' };
    const tool = map[e.key.toLowerCase()];
    if (tool) this.tool.set(tool);
  }

  @HostListener('window:keyup', ['$event'])
  keyUp(e: KeyboardEvent) { if (e.code === 'Space') this.space = false; }

  @HostListener('window:beforeunload')
  leaving() { if (this.stash()) this.writeStash(); }

  // ---------------------------------------------------------------- template helpers

  /** A freehand stroke split into three pressure bands, so the line thins and thickens like a pen on paper. */
  strokePaths(el: NbElement) {
    const pts = el.content.points ?? [];
    if (pts.length < 2) return [] as { d: string; w: number; color: string; alpha: number }[];
    const H = this.H();
    const base = el.content.width ?? 2;
    const color = el.content.color ?? PAPER.ink;
    const alpha = el.content.alpha ?? 1;
    const bands = new Map<number, string[]>();
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1];
      const b = pts[i];
      const p = a.length > 2 ? a[2] : 0.5;
      const k = p < 0.34 ? 0 : p < 0.67 ? 1 : 2;
      const seg = `M${(a[0] * W).toFixed(1)} ${(a[1] * H).toFixed(1)}L${(b[0] * W).toFixed(1)} ${(b[1] * H).toFixed(1)}`;
      const arr = bands.get(k) ?? [];
      arr.push(seg);
      bands.set(k, arr);
    }
    const widths = [base * 0.65, base, base * 1.45];
    return [...bands.entries()].map(([k, segs]) => ({ d: segs.join(''), w: widths[k], color, alpha }));
  }

  linePath(el: NbElement) {
    const pts = el.content.points ?? [];
    if (pts.length < 2) return '';
    const H = this.H();
    return `M${(pts[0][0] * W).toFixed(1)} ${(pts[0][1] * H).toFixed(1)}L${(pts[1][0] * W).toFixed(1)} ${(pts[1][1] * H).toFixed(1)}`;
  }

  dashArray(el: NbElement) {
    return el.style?.stroke_dash === 'dashed' ? '8 6' : el.style?.stroke_dash === 'dotted' ? '2 5' : '';
  }

  draftPath() {
    const dr = this.draft();
    if (!dr || dr.points.length < 2) return '';
    const H = this.H();
    return dr.points.map((p, i) => `${i ? 'L' : 'M'}${(p[0] * W).toFixed(1)} ${(p[1] * H).toFixed(1)}`).join('');
  }

  draftColor() {
    const dr = this.draft();
    return dr?.tool === 'highlighter' ? HIGHLIGHTERS[0].hex : this.color();
  }

  draftWidth() {
    const dr = this.draft();
    if (!dr) return 1;
    return dr.tool === 'highlighter' ? this.width() * 3 : this.width();
  }

  fontSize(el: NbElement) { return el.style?.font_size ?? (el.type === 'sticky' ? 15 : 18); }

  clipBox(el: NbElement) {
    const r = this.rectOf(el);
    return { x: r.x + 5, y: r.y + 5, w: Math.max(4, r.w - 10), h: Math.max(4, r.h - 10) };
  }

  /** Text has no fill area of its own: this invisible box is what the pointer actually hits. */
  hitRect(el: NbElement) {
    const r = this.rectOf(el);
    return { x: r.x, y: r.y, w: Math.max(r.w, 48), h: Math.max(r.h, this.fontSize(el) * 1.6) };
  }

  rot(el: NbElement) {
    const g = el.geometry;
    if (!g.rotation) return '';
    const r = this.rectOf(el);
    return `rotate(${g.rotation} ${(r.x + r.w / 2).toFixed(1)} ${(r.y + r.h / 2).toFixed(1)})`;
  }

  handles() {
    const b = this.bbox();
    if (!b || this.sel().length === 0) return [] as { id: string; x: number; y: number }[];
    return [
      { id: 'nw', x: b.x, y: b.y }, { id: 'n', x: b.x + b.w / 2, y: b.y }, { id: 'ne', x: b.x + b.w, y: b.y },
      { id: 'e', x: b.x + b.w, y: b.y + b.h / 2 }, { id: 'se', x: b.x + b.w, y: b.y + b.h },
      { id: 's', x: b.x + b.w / 2, y: b.y + b.h }, { id: 'sw', x: b.x, y: b.y + b.h }, { id: 'w', x: b.x, y: b.y + b.h / 2 },
    ];
  }

  rotHandle() {
    const b = this.bbox();
    return b ? { x: b.x + b.w / 2, y: b.y - 26 } : null;
  }

  guideLines() {
    const H = this.H();
    const out: number[] = [];
    for (let y = 56; y < H; y += 32) out.push(y);
    return out;
  }

  lines(el: NbElement) {
    const t = el.content.text ?? '';
    return t.length ? t.split('\n') : [''];
  }

  setTitle(v: string) { this.title.set(v); }

  saveNow() {
    if (this.saveTimer) { clearTimeout(this.saveTimer); this.saveTimer = null; }
    void this.flush();
  }

  // ---------------------------------------------------------------- text: wrapping, base direction, marks

  readonly textFont = '"Cairo","Segoe UI","Noto Sans Arabic",Tahoma,Arial,system-ui,sans-serif';
  private layoutCache = new Map<string, { lines: TextLine[] }>();
  private mctx: CanvasRenderingContext2D | null = null;

  private measureCtx() {
    if (!this.mctx) this.mctx = document.createElement('canvas').getContext('2d');
    return this.mctx!;
  }

  private fontOf(el: NbElement) {
    const s = el.style;
    return `${s?.font_style === 'italic' ? 'italic ' : ''}${s?.font_weight ?? 400} ${this.fontSize(el)}px ${this.textFont}`;
  }

  /** Base direction of one paragraph, from its first strong character, so an Arabic line and a Latin term in the
   *  same paragraph each keep their own order. `style.dir` overrides it when the student wants to force it. */
  private dirOf(text: string, el: NbElement): 'rtl' | 'ltr' {
    const forced = el.style?.dir;
    if (forced === 'rtl' || forced === 'ltr') return forced;
    const m = text.match(/[A-Za-z\u00C0-\u024F\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/);
    if (!m) return 'rtl';
    return /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/.test(m[0]) ? 'rtl' : 'ltr';
  }

  /** Wrapped lines inside the element's own box, each anchored on the side its direction starts from. */
  textLayout(el: NbElement) {
    const key = [el.id, el.content.text, el.geometry.w, el.geometry.h, JSON.stringify(el.style ?? {}), this.mode()].join('|');
    const hit = this.layoutCache.get(key);
    if (hit) return hit;

    const box = this.rectOf(el);
    const pad = el.type === 'sticky' ? 10 : 4;
    const size = this.fontSize(el);
    const lh = size * (el.style?.line_height ?? 1.45);
    const maxW = Math.max(12, box.w - pad * 2);
    const ctx = this.measureCtx();
    ctx.font = this.fontOf(el);
    const align = el.style?.align ?? 'start';
    const lines: TextLine[] = [];
    let y = box.y + pad + size * 0.92;

    for (const para of (el.content.text ?? '').split('\n')) {
      const dir = this.dirOf(para, el);
      const words = para.split(/\s+/).filter(Boolean);
      if (!words.length) { y += lh; continue; }
      let line = '';
      for (const word of words) {
        const next = line ? line + ' ' + word : word;
        if (ctx.measureText(next).width > maxW && line) {
          lines.push({ text: line, dir, x: 0, y, anchor: 'start' });
          y += lh;
          line = word;
        } else {
          line = next;
        }
      }
      if (line) { lines.push({ text: line, dir, x: 0, y, anchor: 'start' }); y += lh; }
    }

    for (const ln of lines) {
      if (align === 'center') { ln.x = box.x + box.w / 2; ln.anchor = 'middle'; }
      else if (align === 'end') { ln.x = ln.dir === 'rtl' ? box.x + pad : box.x + box.w - pad; ln.anchor = 'end'; }
      else { ln.x = ln.dir === 'rtl' ? box.x + box.w - pad : box.x + pad; ln.anchor = 'start'; }
    }

    const result = { lines };
    if (this.layoutCache.size > 600) this.layoutCache.clear();
    this.layoutCache.set(key, result);
    return result;
  }

  decoration(el: NbElement) {
    const parts = [el.style?.underline ? 'underline' : '', el.style?.strike ? 'line-through' : ''].filter(Boolean);
    return parts.length ? parts.join(' ') : null;
  }

  private stylePatch(patch: Partial<NbStyle>) {
    const one = this.single();
    if (!one) return;
    const before: NbElement = { ...one, style: { ...(one.style ?? {}) } };
    this.patchEl(before, { ...one, style: { ...(one.style ?? {}), ...patch } }, 'style');
  }

  toggleBold() { this.stylePatch({ font_weight: this.single()?.style?.font_weight === 700 ? 400 : 700 }); }
  toggleItalic() { this.stylePatch({ font_style: this.single()?.style?.font_style === 'italic' ? 'normal' : 'italic' }); }
  toggleUnderline() { this.stylePatch({ underline: !this.single()?.style?.underline }); }
  toggleStrike() { this.stylePatch({ strike: !this.single()?.style?.strike }); }
  setAlign(a: 'start' | 'center' | 'end') { this.stylePatch({ align: a }); }
  setFontSize(n: number) { if (Number.isFinite(n) && n >= 8 && n <= 200) this.stylePatch({ font_size: n }); }

  // ---------------------------------------------------------------- assets

  openPicker() {
    const next = !this.pickerOpen();
    this.pickerOpen.set(next);
    if (next) void this.refreshAssets();
  }

  private async refreshAssets() {
    try {
      const r = await this.api.assets();
      this.assets.set(r.items);
    } catch (e) {
      this.error.set(this.msg(e));
    }
  }

  assetUrl(id: number) { return this.api.assetUrl(id); }

  pickFile() { this.fileInput?.nativeElement.click(); }

  async onFile(ev: Event) {
    const input = ev.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.uploading.set(true);
    this.error.set('');
    try {
      const a = await this.api.uploadAsset(file);
      this.insertAsset(a);
      await this.refreshAssets();
      this.pickerOpen.set(false);
    } catch (e) {
      this.error.set(e instanceof ApiError && e.status === 413
        ? 'الصورة كبيرة. الحد ٨ ميجا للصورة.'
        : this.msg(e));
    } finally {
      this.uploading.set(false);
    }
  }

  /** An image is placed at its real aspect ratio; a model gets a 3D element with a saved camera. */
  insertAsset(a: NbAsset) {
    if (a.kind === 'model3d') return this.insertModel(a);
    const H = this.H();
    const w = 0.34;
    const aspect = a.width && a.height ? a.height / a.width : 0.75;
    const h = Math.min(0.9, (w * W * aspect) / H);
    const x = this.clamp01((this.view().x + this.view().w / 2) / W - w / 2);
    const y = this.clamp01((this.view().y + this.view().h / 2) / H - h / 2);
    const el: NbElement = {
      id: this.uid(), type: 'image', geometry: { x, y, w, h },
      content: { asset_id: a.id, asset_version: a.version },
      style: {}, z: this.nextZ(), locked: false,
      refs: [{ kind: 'upload', id: a.id, version: a.version }],
    };
    this.elements.update(list => [...list, el]);
    this.pushOp('add', [], [el]);
    this.tool.set('select');
    this.sel.set([el.id]);
  }

  // ---------------------------------------------------------------- sticker library

  toggleStickers() {
    const next = !this.stickersOpen();
    this.stickersOpen.set(next);
    if (next) void this.loadStickers(this.stickerCat());
  }

  async loadStickers(cat: string) {
    this.stickerCat.set(cat);
    try {
      const r = await this.api.stickerLibrary(cat);
      this.stickers.set(r.items);
      this.stickerCats.set(r.categories);
    } catch (e) {
      this.error.set(this.msg(e));
    }
  }

  // ---------------------------------------------------------------- model library (the default way in)

  toggleModels() {
    const next = !this.modelsOpen();
    this.modelsOpen.set(next);
    if (next) void this.loadModels(this.modelCat());
  }

  async loadModels(cat: string) {
    this.modelCat.set(cat);
    try {
      const r = await this.api.modelLibrary(cat);
      this.models.set(r.items);
      this.modelCats.set(r.categories);
    } catch (e) {
      this.error.set(this.msg(e));
    }
  }

  /** Ask the atlas about the selected model, so the panel can say "not mapped yet" instead of showing nothing. */
  async loadAssetAtlas() {
    const one = this.single();
    const assetId = one && (one.type === 'model3d' || one.type === 'sticker3d') ? one.content.asset_id : null;
    if (!assetId) { this.assetAtlas.set(null); return; }
    try {
      const r = await this.api.atlasAsset(assetId);
      if (this.single()?.content.asset_id === assetId) {
        this.assetAtlas.set({ asset_id: r.asset_id, mapped: r.mapped, structures: r.structures });
      }
    } catch { this.assetAtlas.set(null); }
  }

  /** Drag from the sheet, drop on the page: the drop point decides where the sticker lands. */
  dragSticker(ev: DragEvent, item: NbStickerItem) {
    this.dragStickerItem = item;
    ev.dataTransfer?.setData('text/plain', String(item.library_id));
    if (ev.dataTransfer) ev.dataTransfer.effectAllowed = 'copy';
  }

  onDragOver(ev: DragEvent) {
    if (this.dragStickerItem) { ev.preventDefault(); if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'copy'; }
  }

  async onDropSticker(ev: DragEvent) {
    const item = this.dragStickerItem;
    if (!item) return;
    ev.preventDefault();
    const svg = this.stage?.nativeElement;
    const m = svg?.getScreenCTM();
    let at: { x: number; y: number } | null = null;
    if (m) {
      const p = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m.inverse());
      at = { x: this.clamp01(p.x / W), y: this.clamp01(p.y / this.H()) };
    }
    this.dragStickerItem = null;
    await this.insertSticker(item, at);
  }

  /** A sticker becomes an element like any other: the bytes are copied into my assets once, the element stores the id. */
  async insertSticker(item: NbStickerItem, at: { x: number; y: number } | null) {
    if (this.stickerBusy()) return;
    this.stickerBusy.set(true);
    this.error.set('');
    try {
      const used = await this.api.useSticker(item.library_id);
      const H = this.H();
      const w = used.interactive ? 0.28 : 0.22;
      const h = Math.min(0.9, (w * W) / H);
      const x = this.clamp01((at?.x ?? (this.view().x + this.view().w / 2) / W) - w / 2);
      const y = this.clamp01((at?.y ?? (this.view().y + this.view().h / 2) / H) - h / 2);
      const el: NbElement = used.interactive
        ? {
            id: this.uid(), type: 'sticker3d', geometry: { x, y, w, h },
            content: { asset_id: used.asset_id, asset_version: used.asset_version,
                       camera: { position: [0, 0, 2.6], target: [0, 0, 0], zoom: 1 },
                       meta: { attribution: used.attribution, library_id: used.library_id } },
            style: {}, z: this.nextZ(), locked: false,
            refs: [{ kind: 'upload', id: used.asset_id, version: used.asset_version }],
          }
        : {
            id: this.uid(), type: 'sticker', geometry: { x, y, w, h },
            content: { asset_id: used.asset_id, asset_version: used.asset_version,
                       meta: { attribution: used.attribution, library_id: used.library_id } },
            style: {}, z: this.nextZ(), locked: false,
            refs: [{ kind: 'upload', id: used.asset_id, version: used.asset_version }],
          };
      this.elements.update(list => [...list, el]);
      this.pushOp('add', [], [el]);
      this.tool.set('select');
      this.sel.set([el.id]);
      this.stickersOpen.set(false);
      this.modelsOpen.set(false);
      if (used.interactive) void this.loadAssetAtlas();
    } catch (e) {
      this.error.set(this.msg(e));
    } finally {
      this.stickerBusy.set(false);
    }
  }

  // ---------------------------------------------------------------- annotations

  /** A note pinned to a region of the page: a document element, so it saves and reloads with the page. */
  addAnnotation() {
    const H = this.H();
    const w = 0.26;
    const h = Math.min(0.4, (w * W * 0.45) / H);
    const x = this.clamp01((this.view().x + this.view().w / 2) / W - w / 2);
    const y = this.clamp01((this.view().y + this.view().h / 2) / H - h / 2);
    this.addEl('annotation', { x, y, w, h }, { text: 'تعليق جديد' });
    const list = this.elements();
    const el = list[list.length - 1];
    this.tool.set('select');
    if (el) this.sel.set([el.id]);
    setTimeout(() => (document.getElementById('nb-text') as HTMLTextAreaElement | null)?.focus(), 60);
  }

  /** A click on the mesh: keep the spot (in the model's own space), and keep the mesh and its atlas key in step with
   *  it. The key is what reattaches a note when the model is replaced. */
  onPointPick(el: NbElement, ev: { mesh: string | null; point: number[] }) {
    this.pendingPoint.set(ev.point);
    if (!ev.mesh || ev.mesh === el.content.structure) return;
    const before: NbElement = { ...el, content: { ...el.content } };
    this.patchEl(before, { ...el, content: { ...el.content, structure: ev.mesh } }, 'structure');
    const assetId = el.content.asset_id;
    if (!assetId) return;
    void this.api.atlasLookup(assetId, ev.mesh).then(r => {
      if (!r.structure_id) return;
      this.elements.update(list => list.map(e => (e.id === el.id ? { ...e, content: { ...e.content, structure_id: r.structure_id! } } : e)));
      this.queueSave();
    }).catch(() => { /* an unmapped mesh is fine: the mesh name stands on its own */ });
  }

  /** Whether the model still reports this mesh. A note whose mesh is gone keeps its point and its text: the point is
   *  in the model's own space, so it stays on the same physical spot. The panel says the mesh is gone instead of
   *  dropping the note. */
  meshPresent(name: string | null | undefined) {
    if (!name) return true;
    const list = this.structures();
    return !list.length || list.includes(name);
  }

  noteFor(el: NbElement, id: string) {
    return (el.content.annotations ?? []).find(n => n.id === id) ?? null;
  }

  addStructureNote() {
    const one = this.single();
    const text = this.noteDraft().trim();
    if (!one || !text) return;
    const target = one.content.structure_id || one.content.structure;
    if (!target) { this.error.set('اختار التركيب الأول، بعدين اكتب التعليق.'); return; }
    const before: NbElement = { ...one, content: { ...one.content, annotations: [...(one.content.annotations ?? [])] } };
    const note = {
      id: this.uid(), text, structure_id: one.content.structure_id, mesh: one.content.structure,
      point: this.pendingPoint() ?? undefined, at: new Date().toISOString(),
    };
    const notes = [...(one.content.annotations ?? []), note];
    this.patchEl(before, { ...one, content: { ...one.content, annotations: notes } }, 'annotate');
    this.noteDraft.set('');
    this.pendingPoint.set(null);
  }

  removeStructureNote(id: string) {
    const one = this.single();
    if (!one) return;
    const before: NbElement = { ...one, content: { ...one.content, annotations: [...(one.content.annotations ?? [])] } };
    const notes = (one.content.annotations ?? []).filter(n => n.id !== id);
    this.patchEl(before, { ...one, content: { ...one.content, annotations: notes } }, 'annotate');
  }

  isSelected(el: NbElement): boolean { return this.sel().includes(el.id); }

  /** From the static card: open the live view, or open the composition picker for this model. */
  openLive(id: string) { this.sel.set([id]); this.tool.set('select'); }

  openComposition(id: string) {
    this.sel.set([id]);
    this.tool.set('select');
    this.compositionOpen.set(true);
  }

  noteCount(el: NbElement): number { return (el.content.annotations ?? []).length; }

  /** The first line of a page note, short enough for the card. */
  noteLine(el: NbElement): string {
    const t = String(el.content.text ?? '').split('\n')[0];
    return t.length > 34 ? t.slice(0, 32) + '…' : t;
  }

  // ---------------------------------------------------------------- atlas browser

  toggleAtlas() {
    const next = !this.atlasOpen();
    this.atlasOpen.set(next);
    if (next) void this.loadAtlas();
  }

  async loadAtlas(organism = this.atlasOrg()) {
    this.atlasOrg.set(organism);
    try {
      const [orgs, tree] = await Promise.all([this.api.atlasOrganisms(), this.api.atlasTree(organism)]);
      this.atlasOrgs.set(orgs.items);
      this.atlasSystems.set(tree.systems ?? []);
    } catch (e) {
      this.error.set(this.msg(e));
    }
  }

  /** Flatten the structure tree for the picker, keeping the depth so a child reads under its parent. */
  atlasRows(): { key: string; name_ar: string; depth: number }[] {
    const out: { key: string; name_ar: string; depth: number }[] = [];
    const walk = (rows: any[], depth: number) => {
      for (const r of rows) {
        out.push({ key: r.key, name_ar: r.name_ar, depth });
        walk(r.children ?? [], depth + 1);
      }
    };
    for (const s of this.atlasSystems()) walk(s.structures, 0);
    return out;
  }

  /** Picking a structure from the atlas sets the key on the selected model, and the mesh when this model maps it. */
  async pickAtlasStructure(key: string) {
    const one = this.single();
    if (!one) { this.error.set('اختار مجسم على البورد الأول.'); return; }
    const before: NbElement = { ...one, content: { ...one.content } };
    let mesh = one.content.structure;
    const assetId = one.content.asset_id;
    if (assetId) {
      try {
        const a = await this.api.atlasAnchor(key, assetId);
        if (a.meshes.length) mesh = a.meshes[0];
      } catch { /* not mapped in this model: the key still applies */ }
    }
    this.patchEl(before, { ...one, content: { ...one.content, structure_id: key, structure: mesh } }, 'structure');
    this.compositionOpen.set(false);
  }

  // ---------------------------------------------------------------- 3D models

  private insertModel(a: NbAsset) {
    const H = this.H();
    const w = 0.36;
    const h = Math.min(0.9, (w * W * 0.75) / H);
    const x = this.clamp01((this.view().x + this.view().w / 2) / W - w / 2);
    const y = this.clamp01((this.view().y + this.view().h / 2) / H - h / 2);
    const el: NbElement = {
      id: this.uid(), type: 'model3d', geometry: { x, y, w, h },
      content: { asset_id: a.id, asset_version: a.version, camera: { position: [0, 0, 2.6], target: [0, 0, 0], zoom: 1 } },
      style: {}, z: this.nextZ(), locked: false,
      refs: [{ kind: 'upload', id: a.id, version: a.version }],
    };
    this.elements.update(list => [...list, el]);
    this.pushOp('add', [], [el]);
    this.tool.set('select');
    this.sel.set([el.id]);
  }

  /** Where the live 3D canvas sits over the board: the element's box in screen pixels inside the stage. */
  overlayRect(el: NbElement) {
    const svg = this.stage?.nativeElement;
    const wrap = this.wrap?.nativeElement;
    if (!svg || !wrap) return null;
    const m = svg.getScreenCTM();
    if (!m) return null;
    const r = this.rectOf(el);
    const a = new DOMPoint(r.x, r.y).matrixTransform(m);
    const b = new DOMPoint(r.x + r.w, r.y + r.h).matrixTransform(m);
    const wr = wrap.getBoundingClientRect();
    return {
      left: Math.round(a.x - wr.left), top: Math.round(a.y - wr.top),
      width: Math.max(40, Math.round(b.x - a.x)), height: Math.max(40, Math.round(b.y - a.y)),
    };
  }

  /** The live canvas eats pointer events, so moving a selected model needs its own grip. */
  gripDown(e: PointerEvent, el: NbElement) {
    e.preventDefault();
    e.stopPropagation();
    (e.currentTarget as HTMLElement | null)?.setPointerCapture?.(e.pointerId);
    this.sel.set([el.id]);
    const w = this.toWorld(e);
    this.drag = { kind: 'move', start: w, view: { ...this.view() }, before: this.elements().filter(x => x.id === el.id).map(x => ({ ...x })) };
  }

  gripMove(e: PointerEvent) { if (this.drag) this.move(e); }

  gripUp() { if (this.drag) this.up(); }

  /** Which model on the page this is: two models of the same file must not both read "model #1". */
  modelNo(el: NbElement): number {
    return this.elements().filter(x => x.type === 'model3d' || x.type === 'sticker3d').findIndex(x => x.id === el.id) + 1;
  }

  onStructures(list: string[]) { this.structures.set(list); void this.loadAssetAtlas(); }

  /** The credit line that must travel with a sticker, shortened to fit under the element. */
  shortCredit(el: NbElement): string {
    const a = String(el.content.meta?.['attribution'] ?? '');
    return a.length > 46 ? a.slice(0, 44) + '…' : a;
  }

  /** The camera is part of the document, but turning the model is not an undoable edit: it saves without a step. */
  onCamera(id: string, cam: { position?: number[]; target?: number[]; zoom?: number }) {
    this.elements.update(list => list.map(e => (e.id === id ? { ...e, content: { ...e.content, camera: cam } } : e)));
    this.queueSave();
  }

  /**
   * Picking a mesh stores the raw mesh name and, when the atlas knows this mesh in this asset, the structure key
   * beside it. The key is what an annotation anchors to later; the mesh name stays as the fallback for models that
   * are not in the atlas yet.
   */
  pickStructure(name: string) {
    const one = this.single();
    if (!one) return;
    const before: NbElement = { ...one, content: { ...one.content } };
    const next = one.content.structure === name ? null : name;
    const content = { ...one.content, structure: next ?? undefined, structure_id: next ? one.content.structure_id : undefined };
    this.patchEl(before, { ...one, content }, 'structure');
    if (!next) return;
    const assetId = one.content.asset_id;
    if (!assetId) return;
    void this.api.atlasLookup(assetId, next).then(r => {
      if (!r.structure_id) return;
      const cur = this.elements().find(e => e.id === one.id);
      if (!cur || cur.content.structure !== next) return;
      this.elements.update(list => list.map(e => (e.id === one.id ? { ...e, content: { ...e.content, structure_id: r.structure_id! } } : e)));
      this.queueSave();
    }).catch(() => { /* no atlas mapping is not an error: the mesh name stands on its own */ });
  }

  toggleHiddenMesh(name: string) {
    const one = this.single();
    if (!one) return;
    const before: NbElement = { ...one, content: { ...one.content, hidden: [...(one.content.hidden ?? [])] } };
    const hidden = new Set(one.content.hidden ?? []);
    if (hidden.has(name)) hidden.delete(name); else hidden.add(name);
    this.patchEl(before, { ...one, content: { ...one.content, hidden: [...hidden] } }, 'hidden');
  }

  toggleFreeze() {
    const one = this.single();
    if (!one) return;
    const before: NbElement = { ...one, content: { ...one.content, meta: { ...(one.content.meta ?? {}) } } };
    const frozen = !one.content.meta?.['frozen'];
    this.patchEl(before, { ...one, content: { ...one.content, meta: { ...(one.content.meta ?? {}), frozen } } }, 'freeze');
  }

  isFrozen(el: NbElement) { return !!el.content.meta?.['frozen']; }

  isHidden(el: NbElement, name: string) { return (el.content.hidden ?? []).includes(name); }

  cameraLabel(el: NbElement) {
    const c = el.content.camera;
    if (!c?.position?.length) return '—';
    return c.position.map(n => n.toFixed(1)).join(', ');
  }
}
