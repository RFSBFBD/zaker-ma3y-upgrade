import { SceneObj } from '../api';

export const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
export const uid = () => 'o' + Math.random().toString(36).slice(2, 10);

/** Bounding box of a pen stroke or arrow, so it can be selected, moved and saved like any other object. */
export function fitBox(o: SceneObj): SceneObj {
  const p = o.points ?? []; if (!p.length) return o;
  const xs = p.map(a => a[0]), ys = p.map(a => a[1]);
  const x = Math.min(...xs), y = Math.min(...ys);
  return { ...o, x, y, w: Math.max(0.03, Math.max(...xs) - x), h: Math.max(0.03, Math.max(...ys) - y) };
}

/** Move an object by a delta (fractions), keeping it fully inside the board. Strokes and arrows move their points. */
export function moveObj(o: SceneObj, dx: number, dy: number): SceneObj {
  const nx = Math.min(1 - o.w, Math.max(0, o.x + dx)), ny = Math.min(1 - o.h, Math.max(0, o.y + dy));
  const ax = nx - o.x, ay = ny - o.y;
  return { ...o, x: nx, y: ny, points: o.points?.map(p => [p[0] + ax, p[1] + ay]) };
}

/** Resize from the bottom-right handle; never smaller than 4% and never past the board edge. */
export function resizeObj(o: SceneObj, dw: number, dh: number): SceneObj {
  if (o.type === 'stroke' || o.type === 'arrow') {   // pen strokes and arrows scale their points from the top-left corner of their box
    const w = Math.min(1 - o.x, Math.max(0.04, o.w + dw)), h = Math.min(1 - o.y, Math.max(0.04, o.h + dh));
    const kx = w / (o.w || 1), ky = h / (o.h || 1);
    return { ...o, w, h, points: o.points?.map(p => [clamp01(o.x + (p[0] - o.x) * kx), clamp01(o.y + (p[1] - o.y) * ky)]) };
  }
  return { ...o, w: Math.min(1 - o.x, Math.max(0.04, o.w + dw)), h: Math.min(1 - o.y, Math.max(0.04, o.h + dh)) };
}

/** Thin a long pen stroke so it stays under the server limit while keeping its shape. */
export function thin(points: number[][], max = 140): number[][] {
  if (points.length <= max) return points;
  const step = (points.length - 1) / (max - 1);
  return Array.from({ length: max }, (_, i) => points[Math.round(i * step)]);
}

export function pathOf(points: number[][]): string { return points.map((p, i) => (i ? 'L' : 'M') + (p[0] * 400).toFixed(1) + ' ' + (p[1] * 300).toFixed(1)).join(''); }

/** Two-finger pinch: scale an object by `factor` around its centre, keeping its shape, at least 4% and never past the board edge.
 *  Pen strokes and arrows scale their points the same way. */
export function scaleObj(o: SceneObj, factor: number): SceneObj {
  const f0 = Number.isFinite(factor) && factor > 0 ? factor : 1;
  const lo = 0.04 / Math.min(o.w, o.h), hi = 1 / Math.max(o.w, o.h);
  const f = Math.min(Math.max(f0, Math.min(lo, hi)), Math.max(hi, 0.0001));
  const w = o.w * f, h = o.h * f, cx = o.x + o.w / 2, cy = o.y + o.h / 2;
  const x = Math.min(1 - w, Math.max(0, cx - w / 2)), y = Math.min(1 - h, Math.max(0, cy - h / 2));
  const k = (v: number, a: number, b: number) => b + (v - a) * f;
  const moved = o.points?.map(p => [clamp01(k(p[0], cx, x + w / 2)), clamp01(k(p[1], cy, y + h / 2))]);
  return { ...o, x, y, w, h, points: moved };
}

/** Distance between two pointer positions. */
export const dist = (a: { x: number; y: number }, b: { x: number; y: number }) => Math.hypot(a.x - b.x, a.y - b.y);
