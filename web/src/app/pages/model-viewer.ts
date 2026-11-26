import { Component, ElementRef, OnDestroy, ViewChild, AfterViewInit, inject, input, output, signal } from '@angular/core';
import { Api, ApiError, LibItem, NoteCard } from '../api';
import { T } from '../i18n';

/** One live 3D viewer at a time (the parent renders at most one). three.js is loaded only when this opens, so the app bundle stays small.
 *  Renders on demand (only while the student turns the model), disposes everything on close, and falls back to the preview picture when WebGL is missing.
 *  The model is the library item's own GLB (never the student's data). "Take picture" stores the current view as a credited sticker in the note. */
@Component({
  selector: 'nb-model-viewer',
  imports: [T],
  styles: [`
    .wrap{position:fixed;inset:0;z-index:40;background:#000a;display:grid;place-items:center;padding:.6rem}
    .box{background:var(--card,#fff);border-radius:16px;padding:.7rem;width:min(520px,100%);max-height:96vh;overflow:auto}
    canvas{width:100%;aspect-ratio:1;display:block;border-radius:12px;background:#eef2f1;touch-action:none}
    .fb{width:100%;aspect-ratio:1;object-fit:contain;background:#eef2f1;border-radius:12px}
  `],
  template: `
    <div class="wrap" role="dialog" aria-modal="true" [attr.aria-label]="'عارض المجسم' | t:'3D viewer'">
      <div class="box">
        <div class="row"><b class="grow" dir="auto">{{ item().title }}</b><button class="btn ghost small" (click)="close.emit()">{{ 'قفل' | t:'Close' }}</button></div>
        @if (state() === 'nogl') { <img class="fb" [src]="item().preview_url" alt=""><p class="small muted">{{ 'جهازك مش بيدعم عرض 3D، دي صورة المجسم.' | t:'This device cannot show 3D. Here is the picture of the model.' }}</p> }
        @else { <canvas #cv [attr.aria-label]="'المجسم، اسحب بصباعك عشان تلفه وقرّب بصباعين' | t:'The model. Drag to turn it, pinch to zoom.'" role="img"></canvas>
          @if (state() === 'loading') { <p class="small muted" role="status">{{ 'بيحمّل المجسم...' | t:'Loading the model...' }}</p> } }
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

  async ngAfterViewInit() {
    const c = this.cv?.nativeElement; if (!c) return;
    try {
      const THREE = await import('three');
      const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
      const { OrbitControls } = await import('three/examples/jsm/controls/OrbitControls.js');
      const { MeshoptDecoder } = await import('three/examples/jsm/libs/meshopt_decoder.module.js');
      let r: InstanceType<typeof THREE.WebGLRenderer>;
      try { r = new THREE.WebGLRenderer({ canvas: c, antialias: true, preserveDrawingBuffer: true }); } catch { this.state.set('nogl'); return; }
      r.setPixelRatio(Math.min(2, window.devicePixelRatio || 1)); r.setSize(c.clientWidth || 400, c.clientWidth || 400, false);
      const scene = new THREE.Scene(); scene.background = new THREE.Color(0xeef2f1);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.1)); const d = new THREE.DirectionalLight(0xffffff, 1.6); d.position.set(2, 3, 4); scene.add(d);
      const cam = new THREE.PerspectiveCamera(40, 1, 0.05, 50); cam.position.set(0, 0, 2.6);
      const ctl = new OrbitControls(cam, c); ctl.enableDamping = false; ctl.minDistance = 1.2; ctl.maxDistance = 6; ctl.enablePan = false;
      const draw = () => r.render(scene, cam); ctl.addEventListener('change', draw);
      const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);
      const gltf = await loader.loadAsync(this.item().model_url!);
      const box = new THREE.Box3().setFromObject(gltf.scene); const ctr = box.getCenter(new THREE.Vector3()); const sz = box.getSize(new THREE.Vector3()); const mx = Math.max(sz.x, sz.y, sz.z) || 1;
      gltf.scene.position.sub(ctr); const g = new THREE.Group(); g.add(gltf.scene); g.scale.setScalar(1.25 / mx); scene.add(g); draw(); this.state.set('ready');
      this.shot = async () => { draw(); return new Promise<Blob | null>(res => c.toBlob(res, 'image/png')); };
      this.stop = () => { ctl.dispose(); scene.traverse((o: any) => { o.geometry?.dispose?.(); const m = o.material; (Array.isArray(m) ? m : m ? [m] : []).forEach((x: any) => x.dispose?.()); }); r.dispose(); r.forceContextLoss(); };
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مقدرتش أحمّل المجسم.'); this.state.set('nogl'); }
  }
  async snap() {
    if (!this.shot) return; this.busy.set(true); this.err.set('');
    try { const b = await this.shot(); if (b) { this.card.emit(await this.api.addSnapshot(this.noteId(), this.item().id, b)); this.close.emit(); } }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'خطأ'); } finally { this.busy.set(false); }
  }
  ngOnDestroy() { this.stop?.(); }
}
