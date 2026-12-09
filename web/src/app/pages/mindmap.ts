import { Component, computed, input, signal } from '@angular/core';
import { T } from '../i18n';

export interface MapInput { root: string; nodes: { id: string; label: string; parent: string }[] }
export interface LaidNode { id: string; label: string; full: string; x: number; y: number; w: number; h: number; root: boolean; c: string }
export interface LaidEdge { d: string; c: string }
export interface Layout { nodes: LaidNode[]; edges: LaidEdge[]; W: number; H: number }

/** One box height, one font size and the gaps between boxes, so the layout and the drawing cannot drift apart. */
export const NODE_H = 38;
export const FONT = 17;
export const PAD_X = 14;
export const H_GAP = 16;
export const V_GAP = 26;
export const MARGIN = 12;
/** The widest a label may get before it is cut, so the map stays readable on a phone. */
export const MAX_TEXT = 168;
export const FONT_STACK = '"Cairo","Segoe UI","Noto Sans Arabic",Tahoma,Arial,system-ui,sans-serif';
const COLORS = ['#0e7c73', '#e2552d', '#7a4b94', '#3f8fd2', '#c98a00', '#1f8a4c'];
const ROOT = '\u0000root';

let measurerEl: HTMLElement | null | undefined;
/** A hidden span with the same font as the map text, so a label is measured in the font it will be drawn in. */
function measurer(): HTMLElement | null {
  if (measurerEl !== undefined) return measurerEl;
  try {
    // A 0x0 clipping box: it hides the measuring span without ever widening the page, which a -9999px offset does in RTL.
    const box = document.createElement('div');
    box.setAttribute('aria-hidden', 'true');
    box.style.cssText = 'position:absolute;top:0;left:0;width:0;height:0;overflow:hidden;pointer-events:none';
    const el = document.createElement('span');
    el.style.cssText = 'visibility:hidden;white-space:nowrap;font:700 ' + FONT + 'px ' + FONT_STACK;
    box.appendChild(el);
    document.body.appendChild(box);
    measurerEl = el;
  } catch { measurerEl = null; }
  return measurerEl;
}

/** Real label width when the browser can measure it; a deliberately generous estimate when it cannot (tests, no layout). */
export function textWidth(s: string): number {
  const el = measurer();
  if (el) { el.textContent = s; const w = el.getBoundingClientRect().width; if (w > 0) return w; }
  return s.length * 9.4;
}

/** Cut a label to fit maxPx with an ellipsis. The whole label is kept in the node's <title>, so nothing is lost. */
export function fitLabel(s: string, maxPx: number): string {
  const chars = Array.from(s);
  if (textWidth(s) <= maxPx) return s;
  let lo = 0, hi = chars.length;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (textWidth(chars.slice(0, mid).join('') + '…') <= maxPx) lo = mid; else hi = mid - 1;
  }
  return chars.slice(0, Math.max(1, lo)).join('') + '…';
}

/** Box width for a label that has already been fitted: the text plus its padding, never wider than MAX_TEXT + padding. */
export function boxWidth(fitted: string): number {
  return Math.max(56, Math.min(MAX_TEXT, textWidth(fitted)) + 2 * PAD_X);
}

const round = (n: number) => Math.round(n * 10) / 10;

/**
 * Horizontal mind map: the root on the right, one column per level going left, children stacked under their branch.
 * Columns are H_GAP apart and boxes in a column V_GAP apart, so nothing can overlap; edges run from a parent's left
 * edge to a child's right edge, so they live in the gap between two columns and can never cross a box. Because the
 * map grows sideways in a few narrow columns instead of one long row, the whole thing stays close to square and the
 * labels keep their real size when it is scaled to the card.
 */
export function layoutMap(data: MapInput): Layout {
  const rootLabel = String(data?.root ?? '');
  const labelOf = new Map<string, string>();
  const ids: string[] = [];
  for (const n of data?.nodes ?? []) {
    if (!n || typeof n.id !== 'string' || labelOf.has(n.id)) continue;
    labelOf.set(n.id, String(n.label ?? ''));
    ids.push(n.id);
  }
  const kids = new Map<string, string[]>();
  const addKid = (p: string, id: string) => { const a = kids.get(p); if (a) a.push(id); else kids.set(p, [id]); };
  for (const id of ids) {
    const p = String(data.nodes.find(n => n.id === id)?.parent ?? '');
    // A node whose parent is missing or is itself hangs under the root: better a visible box than a lost label.
    addKid(p && p !== id && labelOf.has(p) ? p : ROOT, id);
  }

  const box = (label: string) => { const fitted = fitLabel(label, MAX_TEXT); return { fitted, w: boxWidth(fitted) }; };
  const boxOf = new Map<string, { fitted: string; w: number }>();
  const boxFor = (id: string) => { let b = boxOf.get(id); if (!b) { b = box(labelOf.get(id) ?? ''); boxOf.set(id, b); } return b; };
  const rootBox = box(rootLabel);

  // Depth of every reachable node, level by level, with a visited guard so a loop in the data cannot hang the page.
  const depth = new Map<string, number>();
  const level: string[][] = [];
  const seen = new Set<string>();
  let frontier: string[] = [];
  for (const c of kids.get(ROOT) ?? []) { seen.add(c); frontier.push(c); }
  let d = 1;
  while (frontier.length) {
    level[d - 1] = frontier;
    for (const id of frontier) depth.set(id, d);
    const next: string[] = [];
    for (const id of frontier) for (const c of kids.get(id) ?? []) if (!seen.has(c)) { seen.add(c); next.push(c); }
    frontier = next; d++;
  }
  const orphans = ids.filter(id => !seen.has(id));   // only a loop in the data leaves a node unreached

  // Stack the leaves, then put every parent in the middle of its children.
  const yOf = new Map<string, number>();
  const placed = new Set<string>();
  let cursor = 0;
  const stackY = (id: string): number => {
    const cs = (kids.get(id) ?? []).filter(c => seen.has(c) && !placed.has(c));
    if (!cs.length) { const y = cursor + NODE_H / 2; cursor += NODE_H + V_GAP; yOf.set(id, y); return y; }
    const ys = cs.map(c => { placed.add(c); return stackY(c); });
    const y = (ys[0] + ys[ys.length - 1]) / 2;
    yOf.set(id, y);
    return y;
  };
  const rootKids = (kids.get(ROOT) ?? []).filter(c => seen.has(c));
  rootKids.forEach(c => placed.add(c));
  const kidY = rootKids.map(c => stackY(c));
  const rootY = kidY.length ? (kidY[0] + kidY[kidY.length - 1]) / 2 : NODE_H / 2;
  orphans.forEach((id, i) => { yOf.set(id, cursor + NODE_H / 2 + i * (NODE_H + V_GAP)); });
  const tallest = cursor + (orphans.length ? orphans.length * (NODE_H + V_GAP) : 0);

  // Column widths: the widest box on each level, plus the root's own column on the right.
  const colW = [rootBox.w, ...level.map((ids2, i) => Math.max(0, ...ids2.map(id => boxFor(id).w)))];
  const W = MARGIN * 2 + colW.reduce((a, b) => a + b, 0) + H_GAP * (colW.length - 1);
  const rightEdge: number[] = [];
  let x = W - MARGIN;
  for (let i = 0; i < colW.length; i++) { rightEdge[i] = x; x -= colW[i] + H_GAP; }

  const nodes: LaidNode[] = [];
  const edges: LaidEdge[] = [];
  const put = (id: string, b: { fitted: string; w: number }, full: string, cx: number, cy: number, isRoot: boolean, c: string) =>
    nodes.push({ id, label: b.fitted, full, x: round(cx), y: round(cy), w: round(b.w), h: NODE_H, root: isRoot, c });
  put(ROOT, rootBox, rootLabel, rightEdge[0] - rootBox.w / 2, rootY, true, '#10202f');

  const centerOf = new Map<string, { x: number; y: number }>();
  centerOf.set(ROOT, { x: rightEdge[0] - rootBox.w / 2, y: rootY });
  level.forEach((ids2, i) => {
    const col = i + 1;
    ids2.forEach((id, k) => {
      const b = boxFor(id);
      const cx = rightEdge[col] - b.w / 2;
      const cy = yOf.get(id) ?? NODE_H / 2;
      put(id, b, labelOf.get(id) ?? '', cx, cy, false, COLORS[k % COLORS.length]);
      centerOf.set(id, { x: cx, y: cy });
    });
  });
  orphans.forEach((id, k) => {
    const b = boxFor(id);
    const cx = rightEdge[colW.length - 1] - b.w / 2;
    const cy = yOf.get(id) ?? NODE_H / 2;
    put(id, b, labelOf.get(id) ?? '', cx, cy, false, COLORS[(k + 2) % COLORS.length]);
    centerOf.set(id, { x: cx, y: cy });
  });

  // One edge per parent→child, from the parent's left edge to the child's right edge.
  const owner = new Map<string, string>();
  for (const [p, list] of kids) for (const c of list) if (seen.has(c)) owner.set(c, p);
  for (const [child, parent] of owner) {
    const a = centerOf.get(parent), b = centerOf.get(child);
    if (!a || !b) continue;
    const bw = parent === ROOT ? rootBox.w : boxFor(parent).w;
    const cw = boxFor(child).w;
    const x1 = a.x - bw / 2, x2 = b.x + cw / 2, mid = (x1 + x2) / 2;
    const color = nodes.find(n => n.id === child)?.c ?? COLORS[0];
    edges.push({ d: `M${round(x1)} ${round(a.y)} C${round(mid)} ${round(a.y)} ${round(mid)} ${round(b.y)} ${round(x2)} ${round(b.y)}`, c: color });
  }

  const H = Math.ceil(Math.max(tallest, rootY + NODE_H / 2) + MARGIN);
  return { nodes, edges, W: Math.ceil(W), H };
}

/** Content map drawn by our own code from validated labels. Labels are plain text nodes, never HTML. */
@Component({
  selector: 'nb-map',
  imports: [T],
  template: `
  <svg [attr.viewBox]="'0 0 ' + laid().W + ' ' + laid().H" role="img" aria-label="خريطة محتوى المحاضرة"
       preserveAspectRatio="xMidYMid meet" (click)="closeOnBackdrop($event)"
       style="width:100%;height:auto;display:block;margin:0 auto;max-width:100%">
    @for (e of laid().edges; track $index) { <path [attr.d]="e.d" [attr.stroke]="e.c" stroke-width="2" fill="none" opacity=".5" stroke-linecap="round"/> }
    @for (n of laid().nodes; track n.id) {
      <g [attr.transform]="'translate(' + n.x + ' ' + n.y + ')'"
         [attr.tabindex]="isCut(n) ? 0 : null" [attr.role]="isCut(n) ? 'button' : null"
         [attr.aria-label]="isCut(n) ? n.full : null" [attr.aria-expanded]="isCut(n) ? (open() === n.id) : null"
         [style.cursor]="isCut(n) ? 'pointer' : null"
         (click)="tap(n, $event)" (keydown.enter)="tap(n, $event)" (keydown.space)="tap(n, $event)">
        <title>{{ n.full }}</title>
        <rect [attr.x]="-n.w/2" [attr.y]="-n.h/2" [attr.width]="n.w" [attr.height]="n.h" rx="19"
              [attr.fill]="n.root ? '#10202f' : '#fffdf8'" [attr.stroke]="n.c"
              [attr.stroke-width]="open() === n.id ? 4 : 2.5"/>
        <text text-anchor="middle" dy=".35em" [attr.font-size]="font" font-weight="700" [attr.font-family]="stack"
              style="unicode-bidi:plaintext"
              [attr.fill]="n.root ? '#fff' : '#10202f'">{{ n.label }}</text>
      </g>
    }
  </svg>
  @if (openText(); as t) {
    <p class="full-label" dir="auto" role="status" aria-live="polite">{{ t }}</p>
  } @else {
    <p class="full-hint">{{ 'اضغط على أي اسم مقصوص يظهر كامل' | t:'Tap a shortened label to see it in full' }}</p>
  }`,
  styles: [`
    :host{display:block}
    .full-label,.full-hint{margin:.55rem 0 0;padding:.55rem .9rem;border-radius:12px;text-align:center;
      font-size:.95rem;line-height:1.5;font-weight:700}
    /* The full name belongs right under the map, not pinned to the bottom of the card. Tapping a cut label scrolls it into view. */
    .full-label{display:block;margin:.55rem auto 0;max-width:100%;
      background:#10202f;color:#fff;box-shadow:0 6px 18px rgba(0,0,0,.22)}
    .full-hint{margin:0;padding:.35rem 0 0;background:none;color:var(--ink2);font-weight:500;font-size:.82rem}
  `],
})
export class MindMap {
  data = input.required<MapInput>();
  font = FONT;
  stack = FONT_STACK;
  laid = computed(() => layoutMap(this.data()));

  /** The node whose whole label is showing right now, if any. Hover tooltips do not exist on a phone, so a tap does it. */
  readonly open = signal<string | null>(null);

  isCut(n: LaidNode): boolean { return n.label !== n.full; }

  tap(n: LaidNode, ev: Event): void {
    if (!this.isCut(n)) return;
    ev.stopPropagation();
    ev.preventDefault();
    this.open.set(this.open() === n.id ? null : n.id);
    // The label now sits under the map, which on a phone can be below the fold: bring it into view when it opens.
    const map = (ev.target as Element | null)?.closest('nb-map');
    if (this.open() && map) setTimeout(() => map.querySelector('.full-label')?.scrollIntoView({block: 'nearest', behavior: 'smooth'}), 0);
  }

  closeOnBackdrop(ev: Event): void {
    if (ev.target instanceof SVGElement && ev.target.tagName.toLowerCase() === 'svg') this.open.set(null);
  }

  /** The whole label of the node that was tapped, shown under the map so it never covers another box. */
  openText = computed(() => {
    const id = this.open();
    if (!id) return null;
    const n = this.laid().nodes.find(x => x.id === id);
    return n && this.isCut(n) ? n.full : null;
  });
}
