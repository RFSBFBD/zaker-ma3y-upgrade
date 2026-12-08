import { Component, computed, input } from '@angular/core';

export interface MapInput { root: string; nodes: { id: string; label: string; parent: string }[] }
export interface LaidNode { id: string; label: string; full: string; x: number; y: number; w: number; h: number; root: boolean; c: string }
export interface LaidEdge { d: string; c: string }
export interface Layout { nodes: LaidNode[]; edges: LaidEdge[]; W: number; H: number }

/** One box height, one font size and the gaps between boxes, so the layout and the drawing cannot drift apart. */
export const NODE_H = 38;
export const FONT = 17;
export const PAD_X = 14;
export const H_GAP = 16;
export const V_GAP = 46;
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
 * Tidy tree layout: the root on top, each level on its own row, every parent centred over its children.
 * Rows are V_GAP apart, siblings H_GAP apart, and a parent's slot is as wide as its whole subtree, so two boxes
 * cannot overlap and an edge cannot cross a box. Children are placed right to left, which reads naturally in Arabic.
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
  const rootBox = box(rootLabel);
  const slot = new Map<string, number>();      // width of the whole subtree under a key
  const depth = new Map<string, number>();
  const boxOf = new Map<string, { fitted: string; w: number }>();
  const visited = new Set<string>();

  const measure = (key: string, d: number): number => {
    const own = key === ROOT ? rootBox.w : (boxOf.get(key) ?? boxOf.set(key, box(labelOf.get(key) ?? '')).get(key)!).w;
    const children = (kids.get(key) ?? []).filter(c => !visited.has(c));
    let sum = 0;
    children.forEach((c, i) => { visited.add(c); sum += measure(c, d + 1) + (i ? H_GAP : 0); });
    if (key !== ROOT) depth.set(key, d);
    const w = Math.max(own, sum);
    slot.set(key, w);
    return w;
  };
  measure(ROOT, 0);

  const orphans = ids.filter(id => !visited.has(id));   // only a loop in the data can leave a node unreached
  const rows = Math.max(1, ...[...depth.values()].map(d => d + 1), orphans.length ? [...depth.values()].reduce((a, b) => Math.max(a, b), 0) + 2 : 0);
  const yOf = (d: number) => MARGIN + d * (NODE_H + V_GAP) + NODE_H / 2;

  const nodes: LaidNode[] = [];
  const edges: LaidEdge[] = [];
  const put = (id: string, label: string, full: string, x: number, y: number, w: number, isRoot: boolean, c: string) =>
    nodes.push({ id, label, full, x: round(x), y: round(y), w: round(w), h: NODE_H, root: isRoot, c });

  const place = (key: string, left: number, d: number, color: string | null, guard: Set<string>): { x: number; y: number } => {
    const width = slot.get(key) ?? 0;
    const isRoot = key === ROOT;
    const b = isRoot ? rootBox : boxOf.get(key)!;
    const x = left + width / 2, y = yOf(d);
    put(isRoot ? ROOT : key, b.fitted, isRoot ? rootLabel : (labelOf.get(key) ?? ''), x, y, b.w, isRoot, color ?? '#10202f');
    const children = (kids.get(key) ?? []).filter(c => !guard.has(c));
    let cursor = left + width;
    children.forEach((c, i) => {
      guard.add(c);
      const cw = slot.get(c) ?? 0;
      const cc = color ?? COLORS[i % COLORS.length];
      const child = place(c, cursor - cw, d + 1, cc, guard);
      // A cubic from the parent's bottom edge to the child's top edge: it lives in the empty band between two rows,
      // so it can never cut through a box or its text.
      const y1 = y + NODE_H / 2, y2 = child.y - NODE_H / 2, mid = (y1 + y2) / 2;
      edges.push({ d: `M${round(x)} ${round(y1)} C${round(x)} ${round(mid)} ${round(child.x)} ${round(mid)} ${round(child.x)} ${round(y2)}`, c: cc });
      cursor -= cw + H_GAP;
    });
    return { x, y };
  };
  place(ROOT, MARGIN, 0, null, new Set());

  // A loop in the data leaves nodes unreached; they still get one row of their own at the bottom instead of vanishing.
  let extraRight = MARGIN;
  orphans.forEach((id, i) => {
    const b = boxOf.get(id) ?? box(labelOf.get(id) ?? '');
    const w = b.w;
    if (i) extraRight += H_GAP;
    put(id, b.fitted, labelOf.get(id) ?? '', extraRight + w / 2, yOf(rows - 1), w, false, COLORS[i % COLORS.length]);
    extraRight += w;
  });

  const right = Math.max(MARGIN, ...nodes.map(n => n.x + n.w / 2)) + MARGIN;
  const W = Math.ceil(Math.max(right, rootBox.w + 2 * MARGIN));
  const H = Math.ceil(Math.max(...nodes.map(n => n.y + NODE_H / 2)) + MARGIN);
  return { nodes, edges, W, H };
}

/** Content map drawn by our own code from validated labels. Labels are plain text nodes, never HTML. */
@Component({
  selector: 'nb-map',
  template: `
  <svg [attr.viewBox]="'0 0 ' + laid().W + ' ' + laid().H" role="img" aria-label="خريطة محتوى المحاضرة"
       preserveAspectRatio="xMidYMid meet"
       style="width:100%;height:auto;display:block;margin:0 auto;max-width:100%">
    @for (e of laid().edges; track $index) { <path [attr.d]="e.d" [attr.stroke]="e.c" stroke-width="2" fill="none" opacity=".5" stroke-linecap="round"/> }
    @for (n of laid().nodes; track n.id) {
      <g [attr.transform]="'translate(' + n.x + ' ' + n.y + ')'">
        <title>{{ n.full }}</title>
        <rect [attr.x]="-n.w/2" [attr.y]="-n.h/2" [attr.width]="n.w" [attr.height]="n.h" rx="19"
              [attr.fill]="n.root ? '#10202f' : '#fffdf8'" [attr.stroke]="n.c" stroke-width="2.5"/>
        <text text-anchor="middle" dy=".35em" [attr.font-size]="font" font-weight="700" [attr.font-family]="stack"
              [attr.fill]="n.root ? '#fff' : '#10202f'">{{ n.label }}</text>
      </g>
    }
  </svg>`,
})
export class MindMap {
  data = input.required<MapInput>();
  font = FONT;
  stack = FONT_STACK;
  laid = computed(() => layoutMap(this.data()));
}
