import { describe, expect, it } from 'vitest';
import { fitBox, moveObj, pathOf, resizeObj, scaleObj, thin } from './scene-utils';
import { SceneObj } from '../api';
const r = (o: Partial<SceneObj> = {}): SceneObj => ({ id: 'a', type: 'rect', x: .2, y: .2, w: .3, h: .3, color: '#000000', ...o });
describe('scene utils', () => {
  it('moves inside the board and never off it', () => {
    expect(moveObj(r(), .1, .1).x).toBeCloseTo(.3);
    expect(moveObj(r(), 5, 5).x).toBeCloseTo(.7); expect(moveObj(r(), -5, -5)).toMatchObject({ x: 0, y: 0 });
  });
  it('moves stroke points with the box', () => {
    const s = fitBox(r({ type: 'stroke', points: [[.1, .1], [.3, .2]] }));
    const m = moveObj(s, .1, 0); expect(m.points![0][0]).toBeCloseTo(.2); expect(m.x).toBeCloseTo(.2);
  });
  it('resizes with a minimum and the board edge', () => {
    expect(resizeObj(r(), -1, -1)).toMatchObject({ w: .04, h: .04 }); expect(resizeObj(r(), 5, 5).w).toBeCloseTo(.8);
    const a = r({ type: 'arrow', points: [[0, 0], [1, 1]] }); expect(resizeObj(a, -.1, -.1).w).toBeCloseTo(.2);
  });
  it('thins long strokes and keeps the ends', () => {
    const p = Array.from({ length: 500 }, (_, i) => [i / 499, 0]); const t = thin(p);
    expect(t.length).toBe(140); expect(t[0]).toEqual(p[0]); expect(t[139]).toEqual(p[499]);
  });
  it('builds an svg path', () => { expect(pathOf([[0, 0], [.5, 1]])).toBe('M0.0 0.0L200.0 300.0'); });
  it('pinch scales around the centre, keeps the shape, stays on the board and above 4%', () => {
    const o = scaleObj(r(), 1.5); expect(o.w).toBeCloseTo(.45); expect(o.h).toBeCloseTo(.45); expect(o.x + o.w / 2).toBeCloseTo(.35); expect(o.y + o.h / 2).toBeCloseTo(.35);
    const big = scaleObj(r({ x: .6, w: .3, h: .2 }), 50); expect(big.x + big.w).toBeLessThanOrEqual(1.0000001); expect(big.y + big.h).toBeLessThanOrEqual(1.0000001); expect(big.w / big.h).toBeCloseTo(1.5);
    const small = scaleObj(r(), 0.001); expect(Math.min(small.w, small.h)).toBeGreaterThanOrEqual(.0399);
    expect(scaleObj(r(), NaN)).toMatchObject({ w: .3, h: .3 }); expect(scaleObj(r(), -2)).toMatchObject({ w: .3 });
  });
  it('pinch and the corner handle scale pen strokes and arrows with their points', () => {
    const s = fitBox(r({ type: 'stroke', points: [[.2, .2], [.4, .3], [.3, .5]] }));
    const p = scaleObj(s, 2); expect(p.w).toBeCloseTo(s.w * 2); expect(p.points![0][0]).toBeCloseTo(p.x); expect(Math.max(...p.points!.map(q => q[0]))).toBeCloseTo(p.x + p.w);
    const z = resizeObj(s, .1, .1); expect(z.w).toBeCloseTo(s.w + .1); expect(z.points![0]).toEqual([s.x, s.y]); expect(z.points![1][0]).toBeGreaterThan(s.points![1][0]);
  });
});
