import { describe, expect, it } from 'vitest';
import { fitBox, moveObj, pathOf, resizeObj, thin } from './scene-utils';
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
    const a = r({ type: 'arrow', points: [[0, 0], [1, 1]] }); expect(resizeObj(a, .1, .1)).toBe(a);
  });
  it('thins long strokes and keeps the ends', () => {
    const p = Array.from({ length: 500 }, (_, i) => [i / 499, 0]); const t = thin(p);
    expect(t.length).toBe(140); expect(t[0]).toEqual(p[0]); expect(t[139]).toEqual(p[499]);
  });
  it('builds an svg path', () => { expect(pathOf([[0, 0], [.5, 1]])).toBe('M0.0 0.0L200.0 300.0'); });
});
