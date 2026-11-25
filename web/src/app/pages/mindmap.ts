import { Component, computed, input } from '@angular/core';

interface N { id: string; label: string; parent: string }
const COLORS = ['#0e7c73', '#e2552d', '#7a4b94', '#3f8fd2', '#c98a00', '#1f8a4c'];

/** Content map drawn by our own code from validated labels. Labels are plain text nodes, never HTML. */
@Component({
  selector: 'nb-map',
  template: `
  <svg [attr.viewBox]="'0 0 ' + W + ' ' + H" role="img" aria-label="خريطة محتوى المحاضرة" style="width:100%;max-width:560px;height:auto;display:block;margin:0 auto">
    @for (e of laid().edges; track $index) { <path [attr.d]="e.d" [attr.stroke]="e.c" stroke-width="2.5" fill="none" opacity=".55" stroke-linecap="round"/> }
    @for (n of laid().nodes; track n.id) {
      <g [attr.transform]="'translate(' + n.x + ' ' + n.y + ')'">
        <rect [attr.x]="-n.w/2" [attr.y]="-19" [attr.width]="n.w" height="38" rx="19" [attr.fill]="n.root ? '#10202f' : '#fffdf8'" [attr.stroke]="n.c" stroke-width="2.5"/>
        <text text-anchor="middle" dy=".35em" font-size="17" font-weight="700" [attr.fill]="n.root ? '#fff' : '#10202f'">{{ n.label }}</text>
      </g>
    }
  </svg>`,
})
export class MindMap {
  data = input.required<{ root: string; nodes: N[] }>();
  W = 420; H = 500;
  laid = computed(() => {
    const d = this.data(); const cx = this.W / 2, cy = this.H / 2;
    const w = (s: string) => Math.min(140, 30 + s.length * 10);
    const kids = (p: string) => d.nodes.filter(n => n.parent === p);
    const nodes: any[] = [{ id: 'root', label: d.root, x: cx, y: cy, w: w(d.root), root: true, c: '#10202f' }];
    const edges: any[] = [];
    const place = (pid: string, px: number, py: number, a0: number, a1: number, r: number, color: string | null, depth: number) => {
      const ks = kids(pid);
      ks.forEach((k, i) => {
        const a = a0 + (a1 - a0) * ((i + 0.5) / ks.length);
        const x = cx + Math.cos(a) * r * 1.0, y = cy + Math.sin(a) * r;
        const c = color ?? COLORS[i % COLORS.length];
        nodes.push({ id: k.id, label: k.label, x, y, w: w(k.label), c });
        edges.push({ d: `M${px} ${py} Q${(px + x) / 2} ${py} ${x} ${y}`, c });
        if (depth < 3) { const span = (a1 - a0) / ks.length; place(k.id, x, y, a - span / 2, a + span / 2, r + 78, c, depth + 1); }
      });
    };
    place('root', cx, cy, -Math.PI / 2, Math.PI * 1.5, 105, null, 1);
    return { nodes, edges };
  });
}
