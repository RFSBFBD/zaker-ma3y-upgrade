import { AfterViewInit, Component, ElementRef, OnDestroy, ViewChild, effect, input, output, signal } from '@angular/core';

interface Cam { position?: number[]; target?: number[]; zoom?: number }

/**
 * The live 3D viewport of a notebook model element. three.js is imported only when a model is actually shown,
 * so the editor bundle stays small. It reports the camera back so the view is saved with the document, lists the
 * model's own mesh names as the structures an annotation can anchor to, and stops responding to the pointer when
 * the view is frozen.
 */
@Component({
  selector: 'nb-model',
  template: `
    <canvas #cv class="cv"></canvas>
    @if (state() === 'loading') { <p class="msg">{{ 'بيحمّل المجسم…' }}</p> }
    @if (state() === 'nogl') { <p class="msg">{{ 'الجهاز ده مش بيعرض 3D.' }}</p> }
    @if (err()) { <p class="msg err">{{ err() }}</p> }
  `,
  styles: [`
    :host { display: block; width: 100%; height: 100%; position: relative; }
    .cv { width: 100%; height: 100%; display: block; border-radius: 10px; background: #eef2f1; touch-action: none; }
    .msg { position: absolute; inset-inline-start: 8px; bottom: 6px; margin: 0; font-size: 11px; color: #6B6560; }
    .msg.err { color: #8C2B1E; }
  `],
})
export class NotebookModel implements AfterViewInit, OnDestroy {
  src = input.required<string>();
  camera = input<Cam | null>(null);
  frozen = input(false);
  structure = input<string | null>(null);
  hidden = input<string[]>([]);
  /** Notes to draw anchors for: each one may carry a point in the model's own space. */
  notes = input<{ id: string; point?: number[] }[]>([]);
  cameraChange = output<Cam>();
  structures = output<string[]>();
  /** A click on the mesh: the mesh name and the hit point in model space, camera-independent. */
  pointPick = output<{ mesh: string | null; point: number[] }>();
  /** Where each note's point lands on screen right now, so a leader line can follow the camera and the drag. */
  anchors = output<{ id: string; x: number; y: number; visible: boolean }[]>();

  readonly state = signal<'loading' | 'ready' | 'nogl'>('loading');
  readonly err = signal('');

  @ViewChild('cv') cv?: ElementRef<HTMLCanvasElement>;

  private stop: (() => void) | null = null;
  private applyCam: ((c: Cam) => void) | null = null;
  private highlight: ((name: string | null) => void) | null = null;
  private setHidden: ((names: string[]) => void) | null = null;
  private lastEmit = 0;
  private redraw: (() => void) | null = null;

  constructor() {
    effect(() => {
      const c = this.camera();
      if (c && this.applyCam) this.applyCam(c);
    });
    effect(() => {
      const s = this.structure();
      if (this.highlight) this.highlight(s);
    });
    effect(() => {
      const h = this.hidden();
      if (this.setHidden) this.setHidden(h ?? []);
    });
    effect(() => {
      // a note added, removed or edited changes the anchors; the next draw re-projects them
      this.notes();
      this.redraw?.();
    });
    effect(() => {
      const f = this.frozen();
      if (this.applyCam) this.lock(f);
    });
  }

  private lock(frozen: boolean) {
    if (this.ctl) this.ctl.enabled = !frozen;
  }

  private ctl: any = null;

  async ngAfterViewInit() {
    const canvas = this.cv?.nativeElement;
    if (!canvas) return;
    try {
      const THREE = await import('three');
      const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
      const { OrbitControls } = await import('three/examples/jsm/controls/OrbitControls.js');

      let renderer: InstanceType<typeof THREE.WebGLRenderer>;
      try {
        renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
      } catch {
        this.state.set('nogl');
        return;
      }
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
      const resize = () => renderer.setSize(canvas.clientWidth || 320, canvas.clientHeight || 240, false);
      resize();

      const scene = new THREE.Scene();
      scene.background = new THREE.Color(0xeef2f1);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.15));
      const dir = new THREE.DirectionalLight(0xffffff, 1.6);
      dir.position.set(2, 3, 4);
      scene.add(dir);

      const cam = new THREE.PerspectiveCamera(40, (canvas.clientWidth || 320) / (canvas.clientHeight || 240), 0.05, 50);
      cam.position.set(0, 0, 2.6);
      const ctl = new OrbitControls(cam, canvas);
      ctl.enableDamping = false;
      ctl.minDistance = 1.1;
      ctl.maxDistance = 8;
      this.ctl = ctl;

      let project: () => void = () => {};
      const draw = () => { renderer.render(scene, cam); project(); };
      this.redraw = draw;
      const emitCam = () => {
        const now = Date.now();
        if (now - this.lastEmit < 250) return;
        this.lastEmit = now;
        this.cameraChange.emit({ position: cam.position.toArray().map(n => +n.toFixed(4)), target: ctl.target.toArray().map(n => +n.toFixed(4)), zoom: +cam.zoom.toFixed(3) });
      };
      ctl.addEventListener('change', draw);
      ctl.addEventListener('end', emitCam);

      const meshes: { name: string; obj: any; base: any }[] = [];
      const loader = new GLTFLoader();
      const gltf = await loader.loadAsync(this.src());

      const box = new THREE.Box3().setFromObject(gltf.scene);
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3());
      const max = Math.max(size.x, size.y, size.z) || 1;
      gltf.scene.position.sub(center);
      const group = new THREE.Group();
      group.add(gltf.scene);
      group.scale.setScalar(1.25 / max);
      scene.add(group);

      gltf.scene.traverse((o: any) => {
        if (o.isMesh) {
          const name = (o.name || 'mesh').trim();
          const mat = Array.isArray(o.material) ? o.material[0] : o.material;
          meshes.push({ name, obj: o, base: mat ? mat.color?.clone?.() ?? null : null });
        }
      });

      const raycaster = new THREE.Raycaster();
      const ndc = new THREE.Vector2();
      project = () => {
        const w = canvas.clientWidth || 320;
        const h = canvas.clientHeight || 240;
        const list = (this.notes() ?? []).map(n => {
          if (!n.point || n.point.length !== 3) return { id: n.id, x: 0, y: 0, visible: false };
          const p = new THREE.Vector3().fromArray(n.point as number[]);
          gltf.scene.localToWorld(p);
          p.project(cam);
          return { id: n.id, x: (p.x * 0.5 + 0.5) * w, y: (-p.y * 0.5 + 0.5) * h, visible: p.z > -1 && p.z < 1 };
        });
        this.anchors.emit(list);
      };

      // A click, not a drag: orbiting must never drop a note. The hit point is converted into the model's own
      // space, so it does not move when the camera does.
      let down: { x: number; y: number; t: number } | null = null;
      const onDown = (e: PointerEvent) => { down = { x: e.clientX, y: e.clientY, t: Date.now() }; };
      const onUp = (e: PointerEvent) => {
        const start = down;
        down = null;
        if (!start || this.frozen()) return;
        if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > 5 || Date.now() - start.t > 700) return;
        const r = canvas.getBoundingClientRect();
        ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
        raycaster.setFromCamera(ndc, cam);
        const hit = raycaster.intersectObjects(meshes.map(m => m.obj), false)[0];
        if (!hit) return;
        const local = gltf.scene.worldToLocal(hit.point.clone());
        this.pointPick.emit({
          mesh: (hit.object as any)?.name || null,
          point: [+local.x.toFixed(5), +local.y.toFixed(5), +local.z.toFixed(5)],
        });
      };
      canvas.addEventListener('pointerdown', onDown);
      canvas.addEventListener('pointerup', onUp);

      this.highlight = (name: string | null) => {
        for (const m of meshes) {
          const mat = Array.isArray(m.obj.material) ? m.obj.material[0] : m.obj.material;
          if (!mat) continue;
          if (name && m.name === name) {
            mat.emissive?.setHex(0x8e3a5d);
            mat.emissiveIntensity = 0.55;
          } else {
            mat.emissive?.setHex(0x000000);
            mat.emissiveIntensity = 0;
          }
        }
        draw();
      };

      this.setHidden = (names: string[]) => {
        for (const m of meshes) m.obj.visible = !names.includes(m.name);
        draw();
      };

      this.applyCam = (c: Cam) => {
        if (c.position && c.position.length === 3) cam.position.fromArray(c.position);
        if (c.target && c.target.length === 3) ctl.target.fromArray(c.target);
        if (c.zoom && c.zoom > 0.01) cam.zoom = c.zoom;
        cam.updateProjectionMatrix();
        ctl.update();
        draw();
      };

      const initial = this.camera();
      if (initial && initial.position) this.applyCam(initial);
      this.highlight(this.structure());
      this.setHidden(this.hidden() ?? []);
      this.lock(this.frozen());
      draw();
      this.state.set('ready');
      this.structures.emit(meshes.map(m => m.name));

      const onResize = () => { resize(); cam.aspect = (canvas.clientWidth || 320) / (canvas.clientHeight || 240); cam.updateProjectionMatrix(); draw(); };
      const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(onResize) : null;
      ro?.observe(canvas);

      this.stop = () => {
        canvas.removeEventListener('pointerdown', onDown);
        canvas.removeEventListener('pointerup', onUp);
        ro?.disconnect();
        ctl.dispose();
        scene.traverse((o: any) => {
          o.geometry?.dispose?.();
          const m = o.material;
          (Array.isArray(m) ? m : m ? [m] : []).forEach((x: any) => x.dispose?.());
        });
        renderer.dispose();
        renderer.forceContextLoss();
      };
    } catch (e) {
      this.err.set('مقدرتش أحمّل المجسم.');
      this.state.set('nogl');
    }
  }

  ngOnDestroy() { this.stop?.(); }
}
