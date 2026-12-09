import { Component, ElementRef, OnDestroy, ViewChild, AfterViewInit, inject, input, output, signal } from '@angular/core';
import { Api, ApiError, LibItem, NoteCard } from '../api';
import { T } from '../i18n';

/** Smallest canvas edge we will render into. Below this the sheet is still opening and a 0-width canvas would
 *  divide by zero in the camera aspect, so we use a sane box until the ResizeObserver reports the real one. */
export const MIN_CANVAS_EDGE = 240;

/** The drawing box for a canvas element, never zero. Exported so it can be tested without WebGL. */
export function canvasSize(width: number | undefined, height: number | undefined): { w: number; h: number } {
  const w = Math.max(MIN_CANVAS_EDGE, Math.round(width || 0));
  const h = Math.max(MIN_CANVAS_EDGE, Math.round(height || 0));
  return { w, h };
}

/** Release every GPU resource under a loaded model.
 *  `material.dispose()` on its own does NOT free the textures a material points at (`map`, `normalMap`, ...), so a
 *  viewer that is opened and closed a few times keeps the pictures on the GPU until the page reloads. This walks
 *  geometry, materials and their texture slots once, tolerating anything three.js hands back. */
export function disposeTree(root: any): void {
  const seen = new Set<any>();
  root?.traverse?.((o: any) => {
    o.geometry?.dispose?.();
    const list = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
    for (const m of list) {
      if (seen.has(m)) continue;      // one material can be shared by many meshes
      seen.add(m);
      for (const key of Object.keys(m)) {
        const v = m[key];
        if (v && typeof v.dispose === 'function' && v.isTexture) v.dispose();
      }
      m.dispose?.();
    }
  });
}

/** One live 3D viewer at a time (the parent renders at most one). three.js is loaded only when this opens, so the app
 *  bundle stays small. Renders on demand (only while the student turns the model), disposes every GPU resource on
 *  close, follows the sheet when it is resized or the phone is turned, and falls back to the preview picture when
 *  WebGL is missing. The model is the library item's own GLB (never the student's data). "Take picture" stores the
 *  current view as a credited sticker in the note. */
@Component({
  selector: 'nb-model-viewer',
  imports: [T],
  styles: [`
    .wrap{position:fixed;inset:0;z-index:40;background:#000a;display:grid;place-items:center;padding:.6rem}
    .box{background:var(--card,#fff);border-radius:16px;padding:.7rem;width:min(520px,100%);max-height:96vh;overflow:auto}
    canvas{width:100%;aspect-ratio:1;display:block;border-radius:12px;background:#eef2f1;touch-action:none}
    .fb{width:100%;aspect-ratio:1;object-fit:contain;background:#eef2f1;border-radius:12px}
    .tools{display:flex;gap:.4rem;flex-wrap:wrap}
  `],
  template: `
    <div class="wrap" role="dialog" aria-modal="true" [attr.aria-label]="'عارض المجسم' | t:'3D viewer'">
      <div class="box">
        <div class="row"><b class="grow" dir="auto">{{ item().title }}</b><button class="btn ghost small" (click)="close.emit()">{{ 'قفل' | t:'Close' }}</button></div>
        @if (state() === 'nogl') { <img class="fb" [src]="item().preview_url" alt=""><p class="small muted">{{ 'جهازك مش بيدعم عرض 3D، دي صورة المجسم.' | t:'This device cannot show 3D. Here is the picture of the model.' }}</p> }
        @else { <canvas #cv [attr.aria-label]="'المجسم، اسحب بصباعك عشان تلفه وقرّب بصباعين' | t:'The model. Drag to turn it, pinch to zoom.'" role="img"></canvas>
          @if (state() === 'loading') { <p class="small muted" role="status">{{ 'بيحمّل المجسم...' | t:'Loading the model...' }}</p> }
          @if (state() === 'ready') { <div class="tools">
            <button class="btn ghost small" (click)="resetView()">{{ 'رجّع الزاوية الأصلية' | t:'Reset view' }}</button>
            <button class="btn ghost small" (click)="fitView()">{{ 'كبّر على المجسم' | t:'Fit model' }}</button>
          </div> }
        }
        @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
        <p class="small muted" dir="ltr">{{ item().attribution }}</p>
        <div class="row"><button class="btn teal small" (click)="snap()" [disabled]="state() !== 'ready' || busy()">{{ 'خد صورة للمجسم في الملاحظة' | t:'Put a picture of this view in my note' }}</button>
          <span class="small muted">{{ mbv(item().model_bytes) }}</span></div>
      </div>
    </div>`,
})
export class ModelViewer implements AfterViewInit, OnDestroy {
  item = input.required<LibItem>();
  noteId = input.required<number>();
  card = output<NoteCard>();
  close = output<void>();
  private api = inject(Api);
  state = signal<'loading' | 'ready' | 'nogl'>('loading'); err = signal(''); busy = signal(false);
  mbv = (n: number) => (n / 1024).toFixed(0) + ' KB';
  @ViewChild('cv') cv?: ElementRef<HTMLCanvasElement>;
  private stop: (() => void) | null = null; private shot: (() => Promise<Blob | null>) | null = null;
  /** Home camera framing, set once the model is loaded, so "reset view" has something exact to go back to. */
  private home: (() => void) | null = null;
  private refit: (() => void) | null = null;
  /** Set by ngOnDestroy. Every await in ngAfterViewInit checks it: a model that finishes downloading after the
   *  student closed the sheet must be disposed instead of attached to a viewer that no longer exists. */
  private dead = false;

  async ngAfterViewInit() {
    const c = this.cv?.nativeElement; if (!c) return;
    try {
      const THREE = await import('three');
      const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
      const { OrbitControls } = await import('three/examples/jsm/controls/OrbitControls.js');
      const { MeshoptDecoder } = await import('three/examples/jsm/libs/meshopt_decoder.module.js');
      if (this.dead) return;   // the sheet was closed while three.js was loading
      let r: InstanceType<typeof THREE.WebGLRenderer>;
      try { r = new THREE.WebGLRenderer({ canvas: c, antialias: true, preserveDrawingBuffer: true }); } catch { this.state.set('nogl'); return; }
      const scene = new THREE.Scene(); scene.background = new THREE.Color(0xeef2f1);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.1)); const d = new THREE.DirectionalLight(0xffffff, 1.6); d.position.set(2, 3, 4); scene.add(d);
      const cam = new THREE.PerspectiveCamera(40, 1, 0.05, 50); cam.position.set(0, 0, 2.6);
      const ctl = new OrbitControls(cam, c); ctl.enableDamping = false; ctl.enablePan = true; ctl.minDistance = 1.2; ctl.maxDistance = 6;
      const draw = () => { if (!this.dead) r.render(scene, cam); };
      const onTurn = () => draw(); ctl.addEventListener('change', onTurn);
      r.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));

      // Follow the real drawing box. A phone turned sideways, or a sheet that animates open, changes it after the
      // first paint; without this the model is stretched (the camera aspect would stay at the value from load time).
      const resize = () => {
        const { w, h } = canvasSize(c.clientWidth, c.clientHeight);
        r.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); draw();
      };
      const ro = new ResizeObserver(() => resize()); ro.observe(c); resize();

      const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);
      const gltf = await loader.loadAsync(this.item().model_url!);
      if (this.dead) { disposeTree(gltf.scene); return; }   // closed while downloading: free it now
      const box = new THREE.Box3().setFromObject(gltf.scene); const ctr = box.getCenter(new THREE.Vector3()); const sz = box.getSize(new THREE.Vector3()); const mx = Math.max(sz.x, sz.y, sz.z) || 1;
      gltf.scene.position.sub(ctr); const g = new THREE.Group(); g.add(gltf.scene); g.scale.setScalar(1.25 / mx); scene.add(g); draw(); this.state.set('ready');
      this.home = () => { cam.position.set(0, 0, 2.6); ctl.target.set(0, 0, 0); ctl.update(); draw(); };
      this.refit = () => {
        const b = new THREE.Box3().setFromObject(g); const s = b.getSize(new THREE.Vector3());
        const far = Math.max(s.x, s.y, s.z) || 1;
        cam.position.set(0, 0, Math.min(6, Math.max(1.4, far * 2.2))); ctl.target.set(0, 0, 0); ctl.update(); resize();
      };
      this.shot = async () => { draw(); return new Promise<Blob | null>(res => c.toBlob(res, 'image/png')); };
      this.stop = () => {
        ro.disconnect(); ctl.removeEventListener('change', onTurn); ctl.dispose();
        disposeTree(scene); scene.clear(); r.dispose(); r.forceContextLoss();
      };
    } catch (e) { if (this.dead) return; this.err.set(e instanceof ApiError ? e.message : 'مقدرتش أحمّل المجسم.'); this.state.set('nogl'); }
  }

  /** Back to the framing the model was opened with. */
  resetView() { this.home?.(); }
  /** Re-frame from the model's own bounds, for when the drawing box changed shape. */
  fitView() { this.refit?.(); }

  async snap() {
    if (!this.shot || this.dead) return; this.busy.set(true); this.err.set('');
    try { const b = await this.shot(); if (b) { this.card.emit(await this.api.addSnapshot(this.noteId(), this.item().id, b)); this.close.emit(); } }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت كلّم الإدارة من صفحة «الحساب».'); } finally { this.busy.set(false); }
  }

  ngOnDestroy() {
    this.dead = true;
    this.shot = null; this.home = null; this.refit = null;
    const stop = this.stop; this.stop = null;
    try { stop?.(); } catch { /* a dispose that fails must not break the page that is closing the sheet */ }
  }
}
