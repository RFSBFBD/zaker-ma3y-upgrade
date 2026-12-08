import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { MAX_TEXT, NODE_H, PAD_X, textWidth, layoutMap, MindMap } from './mindmap';

/** A map shaped like a real lecture: a root, a few branches, and the long Arabic labels that used to overflow. */
function bigMap() {
  const nodes: { id: string; label: string; parent: string }[] = [];
  const branches = ['الأساسيات', 'التشريح', 'الوظائف', 'الأمراض', 'التطبيق'];
  branches.forEach((b, i) => nodes.push({ id: 'b' + i, label: b, parent: 'root' }));
  const labels = [
    'الضلوع الحقيقية (١-١٢)', 'التنفس العميق (٤٨٤-٤٠٧)', 'عضلات ما بين الضلوع الخارجية',
    'الحجاب الحاجز وحركته', 'الغشاء البلوري والضغط السلبي', 'معدل التنفس الطبيعي في الراحة',
    'حجم المد والزفير', 'التحكم العصبي في التنفس', 'مركز التنفس في النخاع المستطيل',
    'المستقبلات الكيميائية المركزية', 'المستقبلات المحيطية في الأبهر', 'حالة نقص الأكسجين',
    'زيادة ثاني أكسيد الكربون', 'الاستجابة للتمارين', 'الفرق بين التنفس والتهوية',
  ];
  labels.forEach((l, i) => nodes.push({ id: 'n' + i, label: l, parent: 'b' + (i % branches.length) }));
  return { root: 'التنفس', nodes };
}

describe('layoutMap', () => {
  it('never overlaps two boxes, and keeps every label inside its own box', () => {
    const laid = layoutMap(bigMap());
    expect(laid.nodes.length).toBe(21);
    for (let i = 0; i < laid.nodes.length; i++) {
      for (let j = i + 1; j < laid.nodes.length; j++) {
        const a = laid.nodes[i], b = laid.nodes[j];
        const dx = Math.abs(a.x - b.x), dy = Math.abs(a.y - b.y);
        const overlap = dx < (a.w + b.w) / 2 && dy < NODE_H;
        expect(overlap, `«${a.label}» overlaps «${b.label}»`).toBe(false);
      }
    }
    for (const n of laid.nodes) {
      expect(textWidth(n.label)).toBeLessThanOrEqual(n.w - 2 * PAD_X + 0.6);
      expect(n.w).toBeLessThanOrEqual(MAX_TEXT + 2 * PAD_X);
    }
  });

  it('cuts a long label with an ellipsis and keeps the whole label for the tooltip', () => {
    const long = 'الضلوع الحقيقية والضلوع الكاذبة والغضاريف الضلعية بينهم في القفص الصدري كله';
    const laid = layoutMap({ root: 'التنفس', nodes: [{ id: 'a', label: long, parent: 'root' }] });
    const n = laid.nodes.find(x => x.id === 'a')!;
    expect(n.label.endsWith('…')).toBe(true);
    expect(n.label.length).toBeLessThan(long.length);
    expect(n.full).toBe(long);
    expect(textWidth(n.label)).toBeLessThanOrEqual(MAX_TEXT);
  });

  it('keeps every node even when the data has a loop or a missing parent', () => {
    const laid = layoutMap({
      root: 'الأساس',
      nodes: [
        { id: 'a', label: 'أ', parent: 'b' },
        { id: 'b', label: 'ب', parent: 'a' },
        { id: 'c', label: 'ج', parent: 'مش-موجود' },
        { id: 'd', label: 'د', parent: 'root' },
      ],
    });
    const ids = laid.nodes.map(n => n.id);
    for (const id of ['a', 'b', 'c', 'd']) expect(ids).toContain(id);
    for (let i = 0; i < laid.nodes.length; i++) for (let j = i + 1; j < laid.nodes.length; j++) {
      const a = laid.nodes[i], b = laid.nodes[j];
      expect(Math.abs(a.x - b.x) < (a.w + b.w) / 2 && Math.abs(a.y - b.y) < NODE_H).toBe(false);
    }
  });

  it('draws every edge from a parent left edge to a child right edge, in the gap between two columns', () => {
    const laid = layoutMap(bigMap());
    expect(laid.edges.length).toBe(laid.nodes.length - 1);
    for (const e of laid.edges) {
      const m = e.d.match(/^M([\d.-]+) ([\d.-]+) C/)!;
      const x1 = +m[1], y1 = +m[2];
      const end = e.d.match(/([\d.-]+) ([\d.-]+)$/)!;
      const x2 = +end[1], y2 = +end[2];
      // the root is on the right, so a parent's left edge sits to the right of its child's right edge
      expect(x1).toBeGreaterThan(x2);
      const from = laid.nodes.find(n => Math.abs(n.x - n.w / 2 - x1) < 0.2 && Math.abs(n.y - y1) < 0.2);
      const to = laid.nodes.find(n => Math.abs(n.x + n.w / 2 - x2) < 0.2 && Math.abs(n.y - y2) < 0.2);
      expect(from, 'edge starts on a box left edge').toBeTruthy();
      expect(to, 'edge ends on a box right edge').toBeTruthy();
    }
  });

  it('stays close to square, so the labels keep their size when the map is scaled into the card', () => {
    const laid = layoutMap(bigMap());
    // A long single row made the viewBox 2224x230 and the 17px labels rendered at about 7.6px.
    expect(laid.W).toBeLessThanOrEqual(900);
    expect(laid.H).toBeGreaterThan(300);
  });

  it('covers every box inside the viewBox', () => {
    const laid = layoutMap(bigMap());
    for (const n of laid.nodes) {
      expect(n.x - n.w / 2).toBeGreaterThanOrEqual(0);
      expect(n.x + n.w / 2).toBeLessThanOrEqual(laid.W);
      expect(n.y - n.h / 2).toBeGreaterThanOrEqual(0);
      expect(n.y + n.h / 2).toBeLessThanOrEqual(laid.H);
    }
  });
});

describe('MindMap', () => {
  it('draws one box and one label per node, with the full label in a title', () => {
    const f = TestBed.createComponent(MindMap);
    f.componentRef.setInput('data', bigMap());
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelectorAll('rect').length).toBe(21);
    expect(el.querySelectorAll('text').length).toBe(21);
    expect(el.querySelectorAll('title').length).toBe(21);
    expect(el.querySelector('svg')!.getAttribute('viewBox')).toMatch(/^0 0 \d+ \d+$/);
  });
});

describe('MindMap tap-to-reveal', () => {
  function mount() {
    const f = TestBed.createComponent(MindMap);
    f.componentRef.setInput('data', bigMap());
    f.detectChanges();
    return f;
  }
  const groupFor = (f: any, full: string) =>
    (Array.from((f.nativeElement as HTMLElement).querySelectorAll('g')) as SVGGElement[])
      .find(el => (el.querySelector('title')?.textContent ?? '').trim() === full.trim())!;

  it('shows the whole label under the map when a cut node is tapped, and hides it on a second tap', () => {
    const f = mount();
    const cut = f.componentInstance.laid().nodes.find(n => n.label !== n.full)!;
    expect(cut, 'the fixture must contain a label long enough to be cut').toBeTruthy();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('.full-label')).toBeNull();
    groupFor(f, cut.full).dispatchEvent(new MouseEvent('click', { bubbles: true }));
    f.detectChanges();
    expect(el.querySelector('.full-label')!.textContent!.trim()).toBe(cut.full);
    groupFor(f, cut.full).dispatchEvent(new MouseEvent('click', { bubbles: true }));
    f.detectChanges();
    expect(el.querySelector('.full-label')).toBeNull();
  });

  it('leaves a node whose label already fits alone', () => {
    const f = mount();
    const whole = f.componentInstance.laid().nodes.find(n => n.label === n.full)!;
    groupFor(f, whole.full).dispatchEvent(new MouseEvent('click', { bubbles: true }));
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('.full-label')).toBeNull();
  });
});
