import { Component, input, output, signal } from '@angular/core';
import { Api, ApiError, NoteCard, NoteImg, Region } from '../api';
import { inject } from '@angular/core';
import { T } from '../i18n';

/** Draw named boxes on the student's own photo or drawing. Labels are typed by the student; nothing is read from the picture. */
@Component({
  selector: 'nb-photo-labels',
  imports: [T],
  template: `
    <div class="wrap" #w>
      <img [src]="img().url" alt="" draggable="false">
      <div class="ov" (pointerdown)="down($event)" (pointermove)="move($event)" (pointerup)="up()" (pointercancel)="up()" data-testid="overlay">
        @for (r of regions(); track $index) {
          <div class="box" [style.left.%]="r.x*100" [style.top.%]="r.y*100" [style.width.%]="r.w*100" [style.height.%]="r.h*100"><span class="tag">{{ r.text }}</span></div>
        }
        @if (draft(); as d) { <div class="box draft" [style.left.%]="d.x*100" [style.top.%]="d.y*100" [style.width.%]="d.w*100" [style.height.%]="d.h*100"></div> }
      </div>
    </div>
    @if (pending(); as p) {
      <div class="row" style="margin-top:.6rem">
        <label for="lt" class="sr">{{ 'اسم المنطقة' | t:'Region name' }}</label>
        <input id="lt" class="grow" maxlength="40" [value]="name()" (input)="name.set(val($event))" (keydown.enter)="add()" [placeholder]="'اسم المنطقة، مثلا: الأذين الأيمن' | t:'Region name, e.g. Right atrium'">
        <button class="btn teal small" (click)="add()" [disabled]="!name().trim()">{{ 'ضيف' | t:'Add' }}</button>
        <button class="btn ghost small" (click)="pending.set(null)">{{ 'إلغاء' | t:'Cancel' }}</button>
      </div>
    } @else {
      <p class="muted small">{{ 'اسحب على الصورة عشان ترسم مربع وتسميه. الكتابة اللي في الصورة مش بتتقري تلقائي.' | t:'Drag on the picture to draw a box and name it. Text inside the picture is not read automatically.' }}</p>
    }
    @if (regions().length) {
      <ul class="lst">
        @for (r of regions(); track $index) { <li>{{ r.text }} <button class="btn ghost small" (click)="remove($index)" [attr.aria-label]="('امسح ' | t:'Remove ') + r.text">×</button></li> }
      </ul>
    }
    <div class="row" style="margin-top:.5rem">
      <button class="btn teal small" (click)="save()" [disabled]="busy() || !dirty()">{{ 'حفظ التسميات' | t:'Save labels' }}</button>
      @if (msg()) { <span role="status" class="small">{{ msg() }}</span> }
    </div>
  `,
  styles: [`
    .wrap{position:relative;display:inline-block;max-width:100%;line-height:0}
    .wrap img{max-width:100%;max-height:60vh;display:block;user-select:none}
    .ov{position:absolute;inset:0;touch-action:none;cursor:crosshair}
    .box{position:absolute;border:2px solid var(--coral);background:rgba(196,65,26,.12);border-radius:4px;pointer-events:none}
    .box.draft{border-style:dashed;border-color:var(--teal)}
    .tag{position:absolute;top:-1.5rem;inset-inline-start:0;background:var(--coral);color:#fff;font-size:.75rem;line-height:1.2;padding:.15rem .45rem;border-radius:10px;white-space:nowrap}
    .lst{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:.4rem;margin:.5rem 0}
    .lst li{border:1px solid var(--line);border-radius:14px;padding:.1rem .2rem .1rem .6rem;display:flex;align-items:center;gap:.2rem}
    .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
  `],
})
export class PhotoLabels {
  private api = inject(Api);
  noteId = input.required<number>(); img = input.required<NoteImg>(); card = output<NoteCard>();
  regions = signal<Region[]>([]); draft = signal<Region | null>(null); pending = signal<Region | null>(null);
  name = signal(''); busy = signal(false); msg = signal(''); dirty = signal(false);
  private start: { x: number; y: number } | null = null; private seen = '';
  constructor() { queueMicrotask(() => this.sync()); }
  ngDoCheck() { this.sync(); }
  private sync() { const k = JSON.stringify(this.img().labels ?? []); if (k !== this.seen) { this.seen = k; this.regions.set(this.img().labels ?? []); this.dirty.set(false); } }
  val(e: Event) { return (e.target as HTMLInputElement).value; }
  private pt(e: PointerEvent) { const r = (e.currentTarget as HTMLElement).getBoundingClientRect(); return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) }; }
  down(e: PointerEvent) { this.start = this.pt(e); this.pending.set(null); (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId); }
  move(e: PointerEvent) { if (!this.start) return; this.draft.set(this.box(this.start, this.pt(e))); }
  up() { const d = this.draft(); this.start = null; this.draft.set(null); if (d && d.w >= 0.03 && d.h >= 0.03) { this.pending.set(d); this.name.set(''); } }
  private box(a: { x: number; y: number }, b: { x: number; y: number }): Region { return { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x), h: Math.abs(a.y - b.y), text: '' }; }
  add() { const p = this.pending(), t = this.name().trim(); if (!p || !t || this.regions().length >= 20) return; this.regions.update(l => [...l, { ...p, text: t.slice(0, 40) }]); this.pending.set(null); this.dirty.set(true); }
  remove(i: number) { this.regions.update(l => l.filter((_, j) => j !== i)); this.dirty.set(true); }
  async save() {
    this.busy.set(true); this.msg.set('');
    try { const n = await this.api.setLabels(this.noteId(), this.img().id, this.regions()); this.dirty.set(false); this.msg.set('اتحفظت. / Saved.'); this.card.emit(n); }
    catch (e) { this.msg.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); } finally { this.busy.set(false); }
  }
}
