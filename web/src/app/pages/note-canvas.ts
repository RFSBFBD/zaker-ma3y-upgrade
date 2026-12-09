import { AfterViewInit, Component, ElementRef, OnDestroy, OnInit, ViewChild, inject, input, output, signal, computed } from '@angular/core';
import { Api, ApiError, LibItem, MySticker, NoteCard, NoteImg, SceneObj } from '../api';
import { HIGHLIGHTERS, MARKERS, MARKER_WIDTHS, PAPER, PENS, PEN_WIDTHS } from '../ds-tokens';
import { T } from '../i18n';
import { InlineModel } from './inline-model';
import { ModelViewer } from './model-viewer';
import { clamp01, dist, fitBox, moveObj, pathOf, resizeObj, addReply, membersOf, moveGroup, removeReply, scaleObj, thin, uid } from './scene-utils';

type Tool = 'select' | 'marker' | 'pen' | 'highlighter' | 'eraser' | 'text' | 'arrow' | 'rect' | 'ellipse' | 'frame' | 'comment' | 'sticker';
const MAX_LIVE = 3;

/** The note canvas: a Figma-style board on top of a note. Toolbar (select, marker, pen, highlighter, eraser, text, arrow, rectangle,
 *  ellipse, frame, comment) plus a dock of library 3D models, faculty stickers and the student's own stickers. Colours, thicknesses,
 *  the paper and the sticker sizes come from the design tokens (app/ds-tokens.ts), never from a value typed here.
 *  Drag a dock item onto the board (or tap it to drop it in the middle). Every object can be moved and resized; 3D models are live
 *  three.js views you can turn. Saved automatically (positions are fractions of the board, so it fits any screen). */
@Component({
  selector: 'nb-canvas',
  imports: [T, InlineModel, ModelViewer],
  styles: [`
    :host{display:block;margin:var(--sp-3) 0}
    .bar{display:flex;gap:var(--sp-1);flex-wrap:wrap;align-items:center;margin-bottom:var(--sp-2)}
    .pal{margin:0 0 var(--sp-2)}
    .pal b{display:block;font-size:var(--fs-1);font-weight:var(--fw-sb);color:var(--ink2);margin-bottom:var(--sp-1)}
    .pal .row{display:flex;gap:var(--sp-1);align-items:center}
    .pal .sw.wide{width:var(--ctl);height:var(--ctl-sm);display:grid;place-items:center;border-radius:var(--r-sm);background:var(--card);border:var(--bw) solid var(--line)}
    .board{position:relative;width:100%;aspect-ratio:4/3;border:var(--bw-strong) solid var(--line);border-radius:var(--r);background:var(--paper-sheet);overflow:hidden;touch-action:none;user-select:none}
    .board.draw{cursor:crosshair}
    svg{position:absolute;inset:0;width:100%;height:100%}
    .ob{position:absolute;box-sizing:border-box}
    .ob.sel{outline:2px solid var(--teal);outline-offset:1px}
    .txt{font-size:clamp(.7rem,2.6vw,1.1rem);font-weight:var(--fw-sb);white-space:pre-wrap;overflow:hidden;line-height:var(--lh-1);color:var(--paper-ink)}
    .cm.done{background:var(--surface-3);border-color:var(--ok);opacity:.8}
    .thread{margin:var(--sp-2) 0;padding:var(--sp-2);border:1px solid var(--warn);border-radius:var(--r-ctl);background:var(--card)}
    .thread ul{list-style:none;margin:0 0 var(--sp-1);padding:0;max-height:7rem;overflow:auto}
    .thread li{font-size:var(--fs-1);padding:var(--sp-1) 0;border-bottom:1px dashed var(--line)}
    .thread .trow{display:flex;gap:var(--sp-1);flex-wrap:wrap}
    .thread .trow input{flex:1;min-width:8rem}
    .thread .x{border:0;background:none;cursor:pointer;color:var(--ink2)}
    .cm{background:var(--state-selected);border:1px solid var(--state-selected-line);border-radius:var(--r-ctl);padding:var(--sp-1) var(--sp-2);font-size:var(--fs-1);overflow:hidden}
    .fr{border:2px dashed var(--teal);border-radius:var(--r-xs)}
    .fr i.fc{position:absolute;top:2px;inset-inline-end:var(--sp-1);font-size:var(--fs-1);font-style:normal;opacity:.7}
    .fr b{position:absolute;top:-1px;inset-inline-start:var(--sp-1);font-size:var(--fs-1);background:var(--paper-sheet);padding:0 var(--sp-1);transform:translateY(-100%)}
    .m3{border:var(--bw-strong) solid var(--line);border-radius:var(--r-ctl);background:var(--card)}
    .grab{position:absolute;top:-22px;inset-inline:0;height:22px;background:var(--teal);color:var(--btn-fg);font-size:var(--fs-1);display:flex;align-items:center;padding:0 var(--sp-1);cursor:grab;border-radius:var(--r-xs) var(--r-xs) 0 0;touch-action:none;overflow:hidden;white-space:nowrap}
    .rz{position:absolute;inset-inline-end:-9px;bottom:-9px;width:22px;height:22px;background:var(--teal);border:2px solid var(--paper-sheet);border-radius:50%;touch-action:none;cursor:nwse-resize;z-index:2}
    .below{z-index:0}.mid{z-index:1}.above{z-index:2}
    .dock{margin-top:var(--sp-2);border-top:var(--bw) solid var(--line);padding-top:var(--sp-2)}
    .strip{display:flex;gap:var(--sp-2);overflow-x:auto;padding-bottom:var(--sp-1)}
    .itw{flex:0 0 auto;display:grid;gap:2px;justify-items:center}
    .v3{border:var(--bw) solid var(--line);background:var(--card);color:var(--ink);border-radius:var(--r-sm);min-width:var(--ctl-sm);min-height:var(--ctl-sm);cursor:pointer;font-size:var(--fs-1)}
    .it{flex:0 0 auto;width:var(--ctl-xl);border:var(--bw) solid var(--line);border-radius:var(--r-ctl);background:var(--card);padding:2px;cursor:grab;text-align:center;font-size:var(--fs-1);touch-action:none}
    .it img{width:100%;height:var(--ctl-lg);object-fit:contain;display:block;-webkit-user-drag:none}
    .it span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .it .k{color:var(--ink2);font-size:var(--fs-1)}
    .chips{display:flex;gap:var(--sp-1);flex-wrap:wrap;margin:var(--sp-1) 0}
    .ghost{position:fixed;width:56px;height:56px;pointer-events:none;opacity:.8;z-index:var(--z-toast);transform:translate(-50%,-50%)}
    .ghost img{width:100%;height:100%;object-fit:contain}
    .cr{font-size:var(--fs-1);color:var(--ink2);margin:var(--sp-1) 0}
    .mine{display:flex;gap:var(--sp-1);align-items:center;flex-wrap:wrap}
    @media print{.bar,.pal,.dock,.grab,.rz{display:none!important}.board{border:0;background:var(--paper-sheet);-webkit-print-color-adjust:exact;print-color-adjust:exact}.ob.sel{outline:0}}
  `],
  template: `
    <div class="bar no-print" role="toolbar" [attr.aria-label]="'أدوات اللوحة' | t:'Canvas tools'">
      @for (t of tools; track t.id) {
        <button type="button" class="tool" [attr.aria-pressed]="tool() === t.id" [attr.data-tool]="t.id" [title]="t.ar" [attr.aria-label]="t.ar | t:t.en" (click)="setTool(t.id)">{{ t.icon }}</button>
      }
      <button type="button" class="tool" (click)="del()" [disabled]="!sel()" data-act="del" [attr.aria-label]="'امسح المحدد' | t:'Delete selected'">🗑</button>
      <button type="button" class="tool" (click)="undo()" [disabled]="!hist.length" data-act="undo" [attr.aria-label]="'تراجع' | t:'Undo'">↩</button>
      <button type="button" class="tool" (click)="redo()" [disabled]="!future.length" data-act="redo" [attr.aria-label]="'إعادة' | t:'Redo'">↪</button>
      @if (selObj(); as m) { @if (m.type === 'model3d') { <button type="button" class="tool" data-act="z" (click)="toggleZ()" [attr.aria-label]="'ترتيب المجسم' | t:'Model layer'">{{ m.z === 'below' ? '⬇' : '⬆' }}</button> } }
      @if (selObj(); as s) { @if (s.type === 'text' || s.type === 'comment' || s.type === 'frame') {
        <input type="text" maxlength="300" dir="auto" [value]="s.text ?? ''" (input)="setText($event)" [attr.aria-label]="'النص' | t:'Text'" data-field="text"> } }
      <span class="small muted" role="status" data-status>{{ status() }}</span>
    </div>
    @if (palette().length) {
      <div class="pal no-print" data-palette>
        <b>{{ (tool() === 'pen' ? 'لون القلم' : tool() === 'highlighter' ? 'لون الهايلايتر' : 'لون الماركر') | t:'Colour' }}</b>
        <div class="swatches" role="group" [attr.aria-label]="'الألوان' | t:'Colours'">
          @for (c of palette(); track c.id) {
            <button type="button" class="sw" [style.background]="c.hex" [attr.aria-pressed]="pickedId() === c.id" [attr.aria-label]="c.name" [title]="c.name" [attr.data-sw]="c.id" (click)="pickColor(c.id)"></button>
          }
        </div>
        <div class="row">
          @for (w of widths(); track w; let i = $index) {
            <button type="button" class="sw wide" [attr.aria-pressed]="widthIdx() === i" [attr.data-width]="w" [attr.aria-label]="'سُمك ' + w" [title]="'سُمك ' + w" (click)="pickWidth(i)">
              <span style="display:block;width:100%;border-radius:var(--r-pill);background:var(--ink)" [style.height.px]="w"></span>
            </button>
          }
        </div>
      </div>
    }
      @if (selObj(); as th) { @if (th.type === 'comment') {
        <section class="thread" data-thread [attr.aria-label]="'نقاش التعليق' | t:'Comment thread'">
          <ul>@for (r of th.replies ?? []; track r.id) { <li data-reply dir="auto">{{ r.text }} <button type="button" class="x" (click)="delReply(r.id)" [attr.aria-label]="'احذف الرد' | t:'Delete reply'">×</button></li> }</ul>
          <div class="trow"><input type="text" maxlength="300" dir="auto" #ri (keydown.enter)="reply(ri)" [placeholder]="'اكتب ردًا' | t:'Write a reply'" data-field="reply" [disabled]="(th.replies?.length ?? 0) >= 20">
            <button type="button" class="btn ghost small" (click)="reply(ri)" data-act="reply">{{ 'رد' | t:'Reply' }}</button>
            <button type="button" class="btn ghost small" (click)="toggleResolved()" data-act="resolve" [attr.aria-pressed]="!!th.resolved">{{ th.resolved ? ('إعادة فتح' | t:'Reopen') : ('تم الحل ✓' | t:'Resolve ✓') }}</button></div>
        </section> } }
    <div class="board" #board [class.draw]="drawing()" (pointerdown)="boardDown($event)" (pointermove)="boardMove($event)" (pointerup)="boardUp($event)" (pointercancel)="boardUp($event)"
         role="group" [attr.aria-label]="'لوحة الملاحظة' | t:'Note canvas'" data-board>
      <svg viewBox="0 0 400 300" preserveAspectRatio="none" aria-hidden="true">
        @for (o of shapes(); track o.id) {
          @switch (o.type) {
            @case ('stroke') { <path [attr.d]="path(o)" fill="none" [attr.stroke]="o.color" [attr.stroke-width]="o.width ?? 2" [attr.stroke-opacity]="o.alpha ?? 1" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" /> }
            @case ('marker') { <path [attr.d]="path(o)" fill="none" [attr.stroke]="o.color" [attr.stroke-width]="o.width ?? 8" [attr.stroke-opacity]="o.alpha ?? 1" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" /> }
            @case ('arrow') { <g [attr.stroke]="o.color" fill="none" [attr.stroke-width]="o.width ?? 2.5" [attr.stroke-opacity]="o.alpha ?? 1" stroke-linecap="round" vector-effect="non-scaling-stroke"><path [attr.d]="path(o)" vector-effect="non-scaling-stroke"/><path [attr.d]="head(o)" vector-effect="non-scaling-stroke"/></g> }
            @case ('rect') { <rect [attr.x]="o.x*400" [attr.y]="o.y*300" [attr.width]="o.w*400" [attr.height]="o.h*300" fill="none" [attr.stroke]="o.color" stroke-width="2.5" vector-effect="non-scaling-stroke" rx="3"/> }
            @case ('ellipse') { <ellipse [attr.cx]="(o.x+o.w/2)*400" [attr.cy]="(o.y+o.h/2)*300" [attr.rx]="o.w*200" [attr.ry]="o.h*150" fill="none" [attr.stroke]="o.color" stroke-width="2.5" vector-effect="non-scaling-stroke"/> }
          }
        }
        @if (draft(); as d) { <path [attr.d]="path(d)" fill="none" [attr.stroke]="d.color" [attr.stroke-width]="d.width ?? 2" [attr.stroke-opacity]="d.alpha ?? 1" stroke-linecap="round" stroke-dasharray="4" vector-effect="non-scaling-stroke"/> }
      </svg>
      @for (o of ordered(); track o.id) {
        <div class="ob" [class.sel]="sel() === o.id" [class.below]="o.z === 'below'" [class.above]="o.type === 'model3d' && o.z !== 'below'" [class.mid]="!(o.type === 'model3d')"
             [attr.data-id]="o.id" [attr.data-type]="o.type"
             [style.left.%]="o.x*100" [style.top.%]="o.y*100" [style.width.%]="o.w*100" [style.height.%]="o.h*100"
             [style.pointer-events]="tool() === 'select' || o.type === 'model3d' ? 'auto' : 'none'"
             (pointerdown)="objDown($event, o)" (pointermove)="objMove($event, o)" (pointerup)="objUp($event, o)" (pointercancel)="objUp($event, o)">
          @switch (o.type) {
            @case ('text') { <div class="txt" [style.color]="o.color" dir="auto">{{ o.text }}</div> }
            @case ('comment') { <div class="cm" [class.done]="o.resolved" dir="auto">{{ o.resolved ? '✓' : '💬' }} {{ o.text }} @if (o.replies?.length) { <small data-rc>({{ o.replies?.length }})</small> }</div> }
            @case ('frame') { <div class="fr" style="width:100%;height:100%"><b dir="auto">{{ o.text }}</b><i class="fc" data-count>{{ count(o.id) }}</i></div> }
            @case ('image') { <img [src]="imgUrl(o)" alt="" draggable="false" style="width:100%;height:100%;object-fit:contain"> }
            @case ('model3d') {
              @if (lib(o); as it) {
                <div class="m3" style="width:100%;height:100%" (pointerdown)="$event.stopPropagation(); pick(o)">
                  <nb-inline-model [item]="it" [live]="liveIds().includes(o.id)"></nb-inline-model>
                </div>
                <div class="grab no-print" [attr.data-grab]="o.id" (pointerdown)="objDown($event, o); $event.stopPropagation()" (pointermove)="objMove($event, o)" (pointerup)="objUp($event, o)">⠿ {{ it.title }}</div>
              }
            }
          }
          @if (sel() === o.id) { <span class="rz no-print" [attr.data-rz]="o.id" (pointerdown)="rzDown($event, o)" (pointermove)="rzMove($event, o)" (pointerup)="rzUp($event)" (pointercancel)="rzUp($event)"></span> }
        </div>
      }
    </div>
    @if (credits().length) { <p class="cr" dir="ltr">{{ credits().join(' · ') }}</p> }
    <div class="dock no-print">
      <b class="small">{{ 'المجسمات والاستيكرز (اسحب على اللوحة)' | t:'3D models and stickers (drag onto the board)' }}</b>
      <div class="chips">
        <button type="button" class="chip" [attr.aria-pressed]="dockKind() === 'model3d'" (click)="dockKind.set('model3d')">{{ 'مجسمات 3D' | t:'3D models' }}</button>
        <button type="button" class="chip" [attr.aria-pressed]="dockKind() === 'image'" (click)="dockKind.set('image')">{{ 'استيكرز' | t:'Stickers' }}</button>
        <button type="button" class="chip" [attr.aria-pressed]="dockKind() === 'mine'" (click)="showMine()" data-dock="mine">{{ 'استيكراتي' | t:'My stickers' }}</button>
      </div>
      @if (dockKind() === 'mine') {
        <div class="mine">
          <label class="btn ghost small" style="cursor:pointer">
            {{ 'استيكر جديد من صورة' | t:'New sticker from a picture' }}
            <input type="file" accept="image/png,image/jpeg,image/webp" (change)="newSticker($event)" style="display:none" data-mk-sticker>
          </label>
          <span class="small muted">{{ 'أو حوّل أي صورة في النوت لاستيكر من تحت.' | t:'Or turn any picture in the note into a sticker below.' }}</span>
        </div>
        <div class="strip" data-my-dock>
          @for (s of mine(); track s.id) {
            <div class="itw"><button type="button" class="it" [attr.data-my]="s.id" [attr.aria-label]="'استيكر'" (click)="useMine(s)">
              <img [src]="s.url" alt=""><span>{{ 'استيكر' | t:'Sticker' }}</span></button></div>
          } @empty { <span class="small muted">{{ 'لسه مفيش استيكرات من عندك. اعمل واحد من صورة أو من رسمة.' | t:'No stickers of your own yet. Make one from a picture or a drawing.' }}</span> }
        </div>
      }
      @if (dockKind() !== 'mine') {
        @if (subjects().length > 1) { <div class="chips" data-subjects>
          <button type="button" class="chip" [attr.aria-pressed]="!subject()" (click)="subject.set('')">{{ 'الكل' | t:'All' }}</button>
          @for (x of subjects(); track x) { <button type="button" class="chip" [attr.aria-pressed]="subject() === x" (click)="subject.set(x)">{{ x }}</button> }</div> }
        <div class="strip" data-dock>
          @for (it of dockItems(); track it.id) {
            <div class="itw"><button type="button" class="it" [attr.data-lib]="it.id" [attr.aria-label]="it.title" (pointerdown)="dockDown($event, it)" (pointermove)="dockMove($event)" (pointerup)="dockUp($event)" (pointercancel)="dockCancel()" (click)="$event.preventDefault()">
              <img [src]="it.preview_url" alt="" draggable="false"><span dir="auto">{{ it.title }}</span><span class="k">{{ it.kind === 'model3d' ? '3D' : '' }}</span>
            </button>
            @if (it.kind === 'model3d') { <button type="button" class="v3" [attr.data-view]="it.id" (click)="view.set(it)" [attr.aria-label]="'افتح المجسم 3D: ' + it.title">🔍</button> }</div>
          } @empty { <span class="small muted">{{ 'مفيش عناصر في المكتبة لمواد دفعتك لسه.' | t:'No library items for your subjects yet.' }}</span> }
        </div>
      }
      @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
    </div>
    @if (view(); as v) { <nb-model-viewer [item]="v" [noteId]="card().id" (card)="changed.emit($event)" (close)="view.set(null)"></nb-model-viewer> }
    @if (ghost(); as g) { <div class="ghost" [style.left.px]="g.x" [style.top.px]="g.y"><img [src]="g.url" alt=""></div> }`,
})
export class NoteCanvas implements OnInit, AfterViewInit, OnDestroy {
  card = input.required<NoteCard>();
  changed = output<NoteCard>();
  private api = inject(Api);
  tools: { id: Tool; icon: string; ar: string; en: string }[] = [
    { id: 'select', icon: '↖', ar: 'تحديد', en: 'Select' }, { id: 'marker', icon: '🖊', ar: 'ماركر', en: 'Marker' },
    { id: 'pen', icon: '✏️', ar: 'قلم', en: 'Pen' }, { id: 'highlighter', icon: '▮', ar: 'هايلايتر', en: 'Highlighter' },
    { id: 'eraser', icon: '⌫', ar: 'ممحاة', en: 'Eraser' }, { id: 'text', icon: 'T', ar: 'نص', en: 'Text' },
    { id: 'arrow', icon: '➜', ar: 'سهم', en: 'Arrow' }, { id: 'rect', icon: '▭', ar: 'مستطيل', en: 'Rectangle' },
    { id: 'ellipse', icon: '◯', ar: 'دايرة', en: 'Ellipse' }, { id: 'frame', icon: '⛶', ar: 'إطار', en: 'Frame' },
    { id: 'comment', icon: '💬', ar: 'تعليق', en: 'Comment' }, { id: 'sticker', icon: '🧩', ar: 'استيكر', en: 'Sticker' }];
  tool = signal<Tool>('select');
  markerId = signal<string>('ink'); penId = signal<string>('ink'); hlId = signal<string>('yellow');
  mWidth = signal(1); pWidth = signal(1);          // index into MARKER_WIDTHS / PEN_WIDTHS
  objs = signal<SceneObj[]>([]); sel = signal(''); draft = signal<SceneObj | null>(null);
  status = signal(''); err = signal(''); items = signal<LibItem[]>([]); dockKind = signal<'model3d' | 'image' | 'mine'>('model3d'); live = signal<string[]>([]);
  mine = signal<MySticker[]>([]);
  view = signal<LibItem | null>(null); ghost = signal<{ x: number; y: number; url: string } | null>(null);
  hist: SceneObj[][] = []; future: SceneObj[][] = [];
  @ViewChild('board') board!: ElementRef<HTMLDivElement>;
  ordered = computed(() => { const l = this.objs(); return [...l.filter(o => o.type === 'frame'), ...l.filter(o => o.type !== 'frame')]; });   // frames sit underneath what they hold
  count = (id: string) => membersOf(this.objs(), id).length;
  shapes = computed(() => this.objs().filter(o => ['stroke', 'marker', 'arrow', 'rect', 'ellipse'].includes(o.type)));
  selObj = computed(() => this.objs().find(o => o.id === this.sel()) ?? null);
  subject = signal('');
  subjects = computed(() => [...new Set(this.items().filter(i => i.kind === this.dockKind()).flatMap(i => i.subjects))].sort());
  dockItems = computed(() => this.items().filter(i => i.kind === this.dockKind() && (!this.subject() || i.subjects.includes(this.subject()))));
  liveIds = computed(() => this.live().filter(id => this.objs().some(o => o.id === id)));
  credits = computed(() => { const ids = new Set(this.objs().filter(o => o.type === 'model3d').map(o => o.item_id)); const imgs = this.objs().filter(o => o.type === 'image').map(o => this.card().images.find(i => i.id === o.image_id)?.attribution);
    return [...new Set([...this.items().filter(i => ids.has(i.id)).map(i => i.attribution), ...imgs].filter((x): x is string => !!x))]; });
  path = (o: SceneObj) => pathOf(o.points ?? []);
  head = (o: SceneObj) => { const p = o.points ?? []; if (p.length < 2) return ''; const [a, b] = [p[0], p[1]]; const ang = Math.atan2((b[1] - a[1]) * 300, (b[0] - a[0]) * 400); const L = 12;
    const q = (t: number) => `${(b[0] * 400 - L * Math.cos(ang + t)).toFixed(1)} ${(b[1] * 300 - L * Math.sin(ang + t)).toFixed(1)}`; return `M${q(0.5)}L${(b[0] * 400).toFixed(1)} ${(b[1] * 300).toFixed(1)}L${q(-0.5)}`; };
  lib = (o: SceneObj) => this.items().find(i => i.id === o.item_id) ?? null;
  imgUrl = (o: SceneObj) => this.card().images.find(i => i.id === o.image_id)?.url ?? '';

  // ----- content colours and thicknesses: straight from the design tokens, never typed here
  drawing = computed(() => !['select', 'sticker'].includes(this.tool()));
  palette = computed(() => { const t = this.tool(); return t === 'pen' ? PENS : t === 'highlighter' ? HIGHLIGHTERS : t === 'eraser' ? [] : ['marker', 'text', 'arrow', 'rect', 'ellipse', 'frame', 'comment'].includes(t) ? MARKERS : []; });
  pickedId = computed(() => this.tool() === 'pen' ? this.penId() : this.tool() === 'highlighter' ? this.hlId() : this.markerId());
  widths = computed(() => this.tool() === 'pen' ? PEN_WIDTHS : this.tool() === 'eraser' ? MARKER_WIDTHS : MARKER_WIDTHS);
  widthIdx = computed(() => this.tool() === 'pen' ? this.pWidth() : this.mWidth());
  color = computed(() => {
    const t = this.tool();
    if (t === 'eraser') return PAPER.base;                                    // the eraser paints the paper colour
    if (t === 'pen') return (PENS.find(p => p.id === this.penId()) ?? PENS[0]).hex;
    if (t === 'highlighter') return (HIGHLIGHTERS.find(h => h.id === this.hlId()) ?? HIGHLIGHTERS[0]).hex;
    return (MARKERS.find(m => m.id === this.markerId()) ?? MARKERS[0]).hex;
  });
  width = computed(() => this.tool() === 'pen' ? PEN_WIDTHS[this.pWidth()] : MARKER_WIDTHS[this.mWidth()]);
  alpha = computed(() => { const t = this.tool(); if (t !== 'highlighter') return 1; return (HIGHLIGHTERS.find(h => h.id === this.hlId()) ?? HIGHLIGHTERS[0]).alpha; });

  pickColor(id: string) { const t = this.tool(); if (t === 'pen') this.penId.set(id); else if (t === 'highlighter') this.hlId.set(id); else { this.markerId.set(id); const s = this.selObj(); if (s && (s.type === 'stroke' || s.type === 'marker')) this.update(s.id, { color: (MARKERS.find(m => m.id === id) ?? MARKERS[0]).hex }); } }
  pickWidth(i: number) {
    if (this.tool() === 'pen') this.pWidth.set(i); else this.mWidth.set(i);
    const s = this.selObj(); const w = this.tool() === 'pen' ? PEN_WIDTHS[i] : MARKER_WIDTHS[i];
    if (s && (s.type === 'stroke' || s.type === 'marker')) this.update(s.id, { width: w });
  }

  async ngOnInit() {
    const c = this.card(); const ids = new Set(c.images.map(i => i.id));
    this.objs.set((c.scene ?? []).filter(o => o.type !== 'image' || ids.has(o.image_id as number)));
    this.live.set(this.objs().filter(o => o.type === 'model3d').slice(-MAX_LIVE).map(o => o.id));
    try { this.items.set(await this.api.library()); } catch { /* the dock just stays empty */ }
    await this.loadMine();
  }
  private async loadMine() { try { this.mine.set(await this.api.myStickers()); } catch { /* the chip still works without it */ } }
  showMine() { this.dockKind.set('mine'); void this.loadMine(); }
  /** keep receiving moves outside the element; ignored for synthetic or already-ended pointers */
  private cap(e: PointerEvent) { try { (e.currentTarget as Element).setPointerCapture?.(e.pointerId); } catch { /* no active pointer */ } }
  setTool(t: Tool) { this.tool.set(t); if (t !== 'select') this.sel.set(''); if (t === 'sticker') { this.dockKind.set('image'); this.status.set('اسحب استيكر على اللوحة.'); } else if (this.status() === 'اسحب استيكر على اللوحة.') this.status.set(''); }
  private lastText = { id: '', at: 0 };
  private patchSel(f: (o: SceneObj) => SceneObj) { const s = this.selObj(); if (!s) return; this.push(); this.objs.update(l => l.map(o => o.id === s.id ? f(o) : o)); this.queueSave(); }
  reply(i: HTMLInputElement) { const t = i.value; const s = this.selObj(); if (!s || addReply(s, t) === s) return; this.patchSel(o => addReply(o, t)); i.value = ''; }
  delReply(id: string) { this.patchSel(o => removeReply(o, id)); }
  toggleResolved() { this.patchSel(o => ({ ...o, resolved: !o.resolved })); }
  setText(e: Event) { const s = this.selObj(); if (!s) return; const now = Date.now(); const fresh = this.lastText.id !== s.id || now - this.lastText.at > 1500; this.lastText = { id: s.id, at: now };
    this.update(s.id, { text: (e.target as HTMLInputElement).value }, fresh); }   // one undo step per burst of typing
  private pt(e: PointerEvent) { const r = this.board.nativeElement.getBoundingClientRect(); return [clamp01((e.clientX - r.left) / r.width), clamp01((e.clientY - r.top) / r.height)]; }
  private push() { this.hist.push(this.objs().map(o => ({ ...o, points: o.points?.map(p => [...p]) }))); if (this.hist.length > 30) this.hist.shift(); this.future = []; }
  private update(id: string, patch: Partial<SceneObj>, remember = true) { if (remember) this.push(); this.objs.update(l => l.map(o => o.id === id ? { ...o, ...patch } : o)); this.queueSave(); }
  undo() { const h = this.hist.pop(); if (h) { this.future.push(this.objs()); this.objs.set(h); this.sel.set(''); this.queueSave(); } }
  redo() { const f = this.future.pop(); if (f) { this.hist.push(this.objs()); this.objs.set(f); this.sel.set(''); this.queueSave(); } }
  toggleZ() { const s = this.selObj(); if (s?.type === 'model3d') this.update(s.id, { z: s.z === 'below' ? 'above' : 'below' }); }
  del() { const id = this.sel(); if (!id) return; this.push(); this.objs.update(l => l.filter(o => o.id !== id)); this.sel.set(''); this.queueSave(); }
  pick(o: SceneObj) { this.sel.set(o.id); this.live.update(l => [...l.filter(x => x !== o.id), o.id].slice(-MAX_LIVE)); }

  // ----- drawing on the board (marker, pen, highlighter, eraser all use the same stroke path)
  private start: number[] | null = null;
  boardDown(e: PointerEvent) {
    const t = this.tool(); if (t === 'select' || t === 'sticker') { if (e.target === this.board.nativeElement || (e.target as Element).tagName === 'svg') this.sel.set(''); return; }
    const p = this.pt(e); this.start = p; this.cap(e);
    if (t === 'pen' || t === 'marker' || t === 'highlighter' || t === 'eraser' || t === 'arrow') {
      const marker = t !== 'pen' && t !== 'arrow';
      this.draft.set({ id: 'draft', type: t === 'arrow' ? 'arrow' : marker ? 'marker' : 'stroke', x: p[0], y: p[1], w: .03, h: .03,
                       color: t === 'arrow' ? (PENS[0].hex) : this.color(), width: t === 'arrow' ? 2.5 : this.width(), alpha: t === 'arrow' ? 1 : this.alpha(), points: [p, p] });
    }
    else if (t === 'rect' || t === 'ellipse' || t === 'frame') this.draft.set({ id: 'draft', type: t, x: p[0], y: p[1], w: .03, h: .03, color: this.color() });
  }
  boardMove(e: PointerEvent) {
    const d = this.draft(); if (!d || !this.start) return; const p = this.pt(e);
    if (d.type === 'stroke' || d.type === 'marker') this.draft.set({ ...d, points: [...(d.points ?? []), p] });
    else if (d.type === 'arrow') this.draft.set({ ...d, points: [this.start, p] });
    else this.draft.set({ ...d, x: Math.min(this.start[0], p[0]), y: Math.min(this.start[1], p[1]), w: Math.abs(p[0] - this.start[0]), h: Math.abs(p[1] - this.start[1]) });
  }
  boardUp(e: PointerEvent) {
    const t = this.tool(), s = this.start; this.start = null; if (!s) return; const d = this.draft(); this.draft.set(null); const p = this.pt(e);
    if (t === 'text' || t === 'comment') { const txt = t === 'text' ? 'نص' : 'تعليق'; this.add({ id: uid(), type: t, x: Math.min(.7, p[0]), y: Math.min(.85, p[1]), w: t === 'text' ? .3 : .34, h: t === 'text' ? .1 : .14, color: this.color(), text: txt }); this.tool.set('select'); return; }
    if (!d) return;
    if (d.type === 'stroke' || d.type === 'marker' || d.type === 'arrow') { const pts = d.type === 'arrow' ? (d.points ?? []) : thin(d.points ?? []); if (Math.hypot(pts[pts.length - 1][0] - pts[0][0], pts[pts.length - 1][1] - pts[0][1]) < .01 && pts.length < 3) return; this.add(fitBox({ ...d, id: uid(), points: pts }), false); return; }
    if (d.w < .03 || d.h < .03) { d.w = .2; d.h = d.type === 'frame' ? .3 : .15; d.x = Math.min(d.x, 1 - d.w); d.y = Math.min(d.y, 1 - d.h); }
    this.add({ ...d, id: uid() }); this.tool.set('select');
  }
  private add(o: SceneObj, switchSel = true) { this.push(); this.objs.update(l => [...l, o]); if (switchSel) this.sel.set(o.id); if (o.type === 'model3d') this.pick(o); this.queueSave(); }

  // ----- select, move, resize
  private drag: { id: string; px: number; py: number; moved: boolean; group?: string[] } | null = null;
  objDown(e: PointerEvent, o: SceneObj) {
    if (this.tool() !== 'select' && o.type !== 'model3d') return; e.stopPropagation(); this.sel.set(o.id);
    if (o.type === 'model3d' && !(e.target as Element).closest('.grab')) return;       // inside a 3D model the finger orbits; its handle bar moves it
    const p = this.pt(e); this.drag = { id: o.id, px: p[0], py: p[1], moved: false, group: o.type === 'frame' ? [o.id, ...membersOf(this.objs(), o.id)] : undefined }; this.cap(e);
  }
  objMove(e: PointerEvent, o: SceneObj) {
    const d = this.drag; if (!d || d.id !== o.id) return; const p = this.pt(e); if (!d.moved) { this.push(); d.moved = true; }
    if (d.group) { this.objs.update(l => moveGroup(l, d.group!, p[0] - d.px, p[1] - d.py)); d.px = p[0]; d.py = p[1]; return; }
    const cur = this.objs().find(x => x.id === o.id)!; this.objs.update(l => l.map(x => x.id === o.id ? moveObj(cur, p[0] - d.px, p[1] - d.py) : x)); d.px = p[0]; d.py = p[1];
  }
  objUp(e: PointerEvent, o: SceneObj) { const d = this.drag; this.drag = null; if (d?.moved) this.queueSave(); }
  private rz: { px: number; py: number; moved: boolean } | null = null;
  rzDown(e: PointerEvent, o: SceneObj) { e.stopPropagation(); const p = this.pt(e); this.rz = { px: p[0], py: p[1], moved: false }; this.cap(e); }
  rzMove(e: PointerEvent, o: SceneObj) {
    const r = this.rz; if (!r) return; const p = this.pt(e); if (!r.moved) { this.push(); r.moved = true; }
    const cur = this.objs().find(x => x.id === o.id)!; this.objs.update(l => l.map(x => x.id === o.id ? resizeObj(cur, p[0] - r.px, p[1] - r.py) : x)); r.px = p[0]; r.py = p[1];
  }
  rzUp(e: PointerEvent) { const r = this.rz; this.rz = null; if (r?.moved) this.queueSave(); }

  // ----- pinch: two fingers on the board scale the object under the first finger (3D models, stickers, shapes, pen strokes)
  private fingers = new Map<number, { x: number; y: number; id: string }>();
  private pinch: { id: string; d0: number; base: SceneObj; ids: number[] } | null = null;
  private pdown = (e: PointerEvent) => {
    if (e.isPrimary) { this.fingers.clear(); this.pinch = null; }   // a lost pointerup can never leave a ghost finger behind
    const el = (e.target as Element).closest?.('.ob') as HTMLElement | null;
    this.fingers.set(e.pointerId, { x: e.clientX, y: e.clientY, id: el?.dataset['id'] ?? '' });
    if (this.pinch || this.fingers.size !== 2 || this.tool() !== 'select') return;
    const [a, b] = [...this.fingers.entries()]; const id = a[1].id || b[1].id; const base = this.objs().find(o => o.id === id); if (!base) return;
    this.push(); this.drag = null; this.rz = null; this.sel.set(id);
    this.pinch = { id, d0: Math.max(10, dist(a[1], b[1])), base: { ...base, points: base.points?.map(p => [...p]) }, ids: [a[0], b[0]] };
    e.stopPropagation(); e.preventDefault();            // the second finger must not start an orbit or a drag
  };
  private pmove = (e: PointerEvent) => {
    const f = this.fingers.get(e.pointerId); if (f) { f.x = e.clientX; f.y = e.clientY; }
    const p = this.pinch; if (!p || !p.ids.includes(e.pointerId)) return;
    e.stopPropagation(); e.preventDefault();
    const [a, b] = p.ids.map(i => this.fingers.get(i)); if (!a || !b) return;
    const next = scaleObj(p.base, dist(a, b) / p.d0); this.objs.update(l => l.map(o => o.id === p.id ? next : o));
  };
  private pup = (e: PointerEvent) => {
    this.fingers.delete(e.pointerId); const p = this.pinch; if (!p || !p.ids.includes(e.pointerId)) return;
    e.stopPropagation(); if (this.fingers.size < 2 || !p.ids.every(i => this.fingers.has(i))) { this.pinch = null; this.queueSave(); }
  };
  ngAfterViewInit() { const b = this.board.nativeElement; b.addEventListener('pointerdown', this.pdown, true); b.addEventListener('pointermove', this.pmove, true);
    b.addEventListener('pointerup', this.pup, true); b.addEventListener('pointercancel', this.pup, true); }
  ngOnDestroy() { const b = this.board?.nativeElement; if (!b) return; b.removeEventListener('pointerdown', this.pdown, true); b.removeEventListener('pointermove', this.pmove, true);
    b.removeEventListener('pointerup', this.pup, true); b.removeEventListener('pointercancel', this.pup, true); }

  // ----- dock: drag an item onto the board, or tap it to drop it in the middle
  private dk: { it: LibItem; x: number; y: number; moved: boolean } | null = null;
  dockDown(e: PointerEvent, it: LibItem) { this.dk = { it, x: e.clientX, y: e.clientY, moved: false }; this.cap(e); }
  dockMove(e: PointerEvent) { const d = this.dk; if (!d) return; if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 8) { d.moved = true; this.ghost.set({ x: e.clientX, y: e.clientY, url: d.it.preview_url }); } }
  dockCancel() { this.dk = null; this.ghost.set(null); }
  async dockUp(e: PointerEvent) {
    const d = this.dk; this.dk = null; this.ghost.set(null); if (!d) return;
    const r = this.board.nativeElement.getBoundingClientRect();
    const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    const at = d.moved ? (inside ? [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height] : null) : [.5, .5];
    if (!at) return; await this.drop(d.it, at[0], at[1]);
  }
  async drop(it: LibItem, cx: number, cy: number) {
    this.err.set('');
    if (it.kind === 'model3d') {
      if (this.objs().filter(o => o.type === 'model3d').length >= 6) { this.err.set('أقصى حد ٦ مجسمات في الملاحظة.'); return; }
      const w = .34, h = .45; this.add({ id: uid(), type: 'model3d', item_id: it.id, x: Math.min(1 - w, Math.max(0, cx - w / 2)), y: Math.min(1 - h, Math.max(0.08, cy - h / 2)), w, h, color: MARKERS[0].hex, z: 'above' }); return;
    }
    try {
      const nc = await this.api.addSticker(this.card().id, it.id); const img = nc.images[nc.images.length - 1] as NoteImg; this.changed.emit(nc);
      const w = .22, h = .22; this.add({ id: uid(), type: 'image', image_id: img.id, x: Math.min(1 - w, Math.max(0, cx - w / 2)), y: Math.min(1 - h, Math.max(0, cy - h / 2)), w, h, color: MARKERS[0].hex });
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مقدرتش أضيف الاستيكر.'); }
  }

  /** The student's own sticker: uploaded here, stored in the note (counts in their quota), then placed on the board. */
  async newSticker(e: Event) {
    const el = e.target as HTMLInputElement; const f = el.files?.[0]; el.value = '';
    if (!f) return;
    this.err.set('');
    try {
      const nc = await this.api.addNoteImage(this.card().id, 'sticker', f, f.name || 'sticker.png');
      this.changed.emit(nc); const img = nc.images[nc.images.length - 1] as NoteImg;
      const w = .22, h = .22; this.add({ id: uid(), type: 'image', image_id: img.id, x: .39, y: .39, w, h, color: MARKERS[0].hex });
      await this.loadMine();
    } catch (err) { this.err.set(err instanceof ApiError ? err.message : 'مقدرتش أحفظ الاستيكر.'); }
  }
  /** Reuse one of the student's own stickers: a real copy inside this note, then placed on the board. */
  async useMine(s: MySticker) {
    this.err.set('');
    try {
      const nc = await this.api.reuseSticker(this.card().id, s.id); this.changed.emit(nc);
      const img = nc.images[nc.images.length - 1] as NoteImg;
      const w = .22, h = .22; this.add({ id: uid(), type: 'image', image_id: img.id, x: .39, y: .39, w, h, color: MARKERS[0].hex });
      await this.loadMine();
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مقدرتش أستخدم الاستيكر.'); }
  }

  // ----- saving (debounced, last write wins)
  private timer: ReturnType<typeof setTimeout> | null = null;
  queueSave() { this.status.set('...'); if (this.timer) clearTimeout(this.timer); this.timer = setTimeout(() => void this.save(), 600); }
  async save() {
    this.timer = null;
    try { const r = await this.api.saveScene(this.card().id, this.objs()); this.status.set('تم الحفظ ✓'); this.card().scene = r.scene; }
    catch (e) { this.status.set(''); this.err.set(e instanceof ApiError ? e.message : 'مقدرتش أحفظ اللوحة.'); }
  }
}
