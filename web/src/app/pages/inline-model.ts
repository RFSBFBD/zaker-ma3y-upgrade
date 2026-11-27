import { Component, ElementRef, OnDestroy, ViewChild, effect, input, signal } from '@angular/core';
import { LibItem } from '../api';

/** A 3D model living inside the note canvas. Shows the credited preview picture until it is "live" (the parent allows at most 3 live
 *  WebGL views at once); live means a real three.js view the student can turn with a finger or the mouse (orbit) and zoom.
 *  The preview picture is what prints. three.js is imported only when the first model goes live. */
@Component({
  selector: 'nb-inline-model',
  styles: [`
    :host{display:block;width:100%;height:100%;position:relative}
    canvas,img{width:100%;height:100%;display:block;border-radius:8px;background:#eef2f1;touch-action:none}
    img{object-fit:contain}
    .st{position:absolute;inset:auto 4px 4px auto;font-size:.65rem;background:#fffd;border-radius:6px;padding:0 .3rem}
    img.pv{position:absolute;inset:0;visibility:hidden}
    @media print{canvas{display:none}img.pv{visibility:visible!important;position:static}}
  `],
  template: `
    @if (live() && state() !== 'nogl') { <canvas #cv role="img" [attr.aria-label]="item().title"></canvas>
      @if (state() === 'loading') { <span class="st" role="status">...</span> }
      <img class="pv" [src]="item().preview_url" alt="" draggable="false"> }
    @else { <img [src]="item().preview_url" [alt]="item().title" draggable="false"> }`,
})
export class InlineModel implements OnDestroy {
  item = input.required<LibItem>();
  live = input(false);
  state = signal<'idle' | 'loading' | 'ready' | 'nogl'>('idle');
  @ViewChild('cv') cv?: ElementRef<HTMLCanvasElement>;
  private stop: (() => void) | null = null; private token = 0;
  constructor() {
    effect(() => { const on = this.live(); const it = this.item(); queueMicrotask(() => on ? void this.start(it) : this.dispose()); });
  }
  private dispose() { this.token++; this.stop?.(); this.stop = null; if (this.state() !== 'nogl') this.state.set('idle'); }
  private async start(item: LibItem) {
    if (this.stop) return; const mine = ++this.token; this.state.set('loading');
    await new Promise(r => setTimeout(r, 0)); const c = this.cv?.nativeElement; if (!c || !item.model_url) { this.state.set('nogl'); return; }
    try {
      const THREE = await import('three');
      const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
      const { OrbitControls } = await import('three/examples/jsm/controls/OrbitControls.js');
      const { MeshoptDecoder } = await import('three/examples/jsm/libs/meshopt_decoder.module.js');
      if (mine !== this.token) return;
      let r: InstanceType<typeof THREE.WebGLRenderer>;
      try { r = new THREE.WebGLRenderer({ canvas: c, antialias: true, alpha: true }); } catch { this.state.set('nogl'); return; }
      const size = () => { const w = c.clientWidth || 200, h = c.clientHeight || 200; r.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); draw(); };
      r.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
      const scene = new THREE.Scene();
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.1)); const d = new THREE.DirectionalLight(0xffffff, 1.6); d.position.set(2, 3, 4); scene.add(d);
      const cam = new THREE.PerspectiveCamera(40, 1, 0.05, 50); cam.position.set(0, 0, 2.6);
      const draw = () => r.render(scene, cam);
      const ctl = new OrbitControls(cam, c); ctl.enablePan = false; ctl.minDistance = 1.2; ctl.maxDistance = 6; ctl.addEventListener('change', draw);
      const ro = new ResizeObserver(size); ro.observe(c);
      const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(item.model_url);
      const box = new THREE.Box3().setFromObject(gltf.scene); const ctr = box.getCenter(new THREE.Vector3()); const sz = box.getSize(new THREE.Vector3());
      gltf.scene.position.sub(ctr); const g = new THREE.Group(); g.add(gltf.scene); g.scale.setScalar(1.25 / (Math.max(sz.x, sz.y, sz.z) || 1)); scene.add(g);
      this.stop = () => { ro.disconnect(); ctl.dispose(); scene.traverse((o: any) => { o.geometry?.dispose?.(); const m = o.material; (Array.isArray(m) ? m : m ? [m] : []).forEach((x: any) => x.dispose?.()); }); r.dispose(); r.forceContextLoss(); };
      if (mine !== this.token) { this.dispose(); return; }
      size(); this.state.set('ready');
    } catch { if (mine === this.token) this.state.set('nogl'); }
  }
  ngOnDestroy() { this.token++; this.stop?.(); }
}
