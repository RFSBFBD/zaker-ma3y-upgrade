import { Component, OnDestroy, inject, signal } from '@angular/core';
import { NavigationCancel, NavigationEnd, NavigationError, NavigationStart, Router } from '@angular/router';
import { Logo } from './logo';
import { T } from './i18n';

/** أي انتقال بيخلص في أقل من كده بيعدّي من غير ما الشاشة تبان، عشان مفيش رمشة. */
const SHOW_AFTER = 150;
/** أقل مدة نبان فيها بعد ما ظهرنا، عشان ما نختفيش في نص الحركة. */
const MIN_VISIBLE = 240;

@Component({
  selector: 'nb-loader',
  imports: [Logo, T],
  template: `
    <div class="veil" [class.on]="on()" [attr.aria-hidden]="!on()" role="status" aria-live="polite">
      <span class="edge" aria-hidden="true"><i></i></span>
      <div class="stage">
        <div class="mark">
          <nb-logo [size]="72" />
          <span class="sweep" aria-hidden="true"></span>
        </div>
        <p class="word">{{ 'ذاكر معي' | t:"Zaker Ma'aya" }}</p>
        <p class="cap">{{ 'بنجهّز الصفحة…' | t:'Getting the page ready…' }}</p>
        <span class="rail" aria-hidden="true"><i></i></span>
      </div>
    </div>
  `,
  styles: [`
    .veil{position:fixed;inset:0;z-index:60;display:grid;place-items:center;background:var(--paper);
      opacity:0;visibility:hidden;pointer-events:none;
      transition:opacity .18s ease,visibility 0s linear .18s}
    .veil.on{opacity:1;visibility:visible;pointer-events:auto;
      transition:opacity .18s ease,visibility 0s linear 0s}
    /* هالة خفيفة ورا العلامة، بلون البراند، عشان النص ما يبقاش تايه في فراغ */
    .veil::after{content:"";position:absolute;width:min(420px,72vw);aspect-ratio:1;border-radius:50%;
      background:radial-gradient(circle,color-mix(in srgb,var(--brand-mark) 16%,transparent),transparent 70%);
      filter:blur(6px);pointer-events:none}
    /* خيط رفيع على حرف الشاشة: أوضح إشارة إن فيه حاجة بتحصل */
    .edge{position:absolute;inset-block-start:0;inset-inline:0;height:2px;
      background:color-mix(in srgb,var(--brand-mark) 18%,transparent);overflow:hidden}
    .edge>i{display:block;height:100%;width:35%;background:var(--brand-mark);
      animation:edge 1.5s cubic-bezier(.65,0,.35,1) infinite}
    .stage{position:relative;display:grid;justify-items:center;gap:.5rem;padding:2rem;text-align:center}
    .mark{position:relative;display:grid;place-items:center;width:104px;height:104px;
      animation:breathe 1.9s ease-in-out infinite}
    .mark nb-logo{display:block;color:var(--ink)}
    .sweep{position:absolute;inset:0;overflow:hidden;border-radius:50%}
    .sweep::after{content:"";position:absolute;inset-block:0;width:55%;
      background:linear-gradient(100deg,transparent,color-mix(in srgb,#fff 62%,transparent),transparent);
      animation:sweep 1.6s cubic-bezier(.4,0,.2,1) infinite}
    .word{margin:.4rem 0 0;font-weight:800;font-size:var(--fs-5,1.55rem);color:var(--ink)}
    .cap{margin:0;font-size:var(--fs-2,.9rem);color:var(--ink2)}
    .rail{display:block;width:180px;height:4px;margin-top:.35rem;border-radius:var(--r-pill,999px);
      background:color-mix(in srgb,var(--brand-mark) 22%,transparent);overflow:hidden}
    .rail>i{display:block;height:100%;width:45%;border-radius:var(--r-pill,999px);
      background:var(--brand-mark);animation:run 1.3s cubic-bezier(.65,0,.35,1) infinite}
    @keyframes breathe{0%,100%{transform:translateY(0) scale(1)}50%{transform:translateY(-4px) scale(1.05)}}
    @keyframes sweep{0%{transform:translateX(-130%)}65%,100%{transform:translateX(280%)}}
    @keyframes run{0%{transform:translateX(-110%)}100%{transform:translateX(330%)}}
    @keyframes edge{0%{transform:translateX(-110%)}100%{transform:translateX(300%)}}
    [dir="rtl"] .sweep::after,[dir="rtl"] .rail>i,[dir="rtl"] .edge>i{animation-direction:reverse}
    @media (prefers-reduced-motion:reduce){
      .veil,.veil.on{transition:opacity .01ms linear,visibility 0s}
      .mark{animation:none}
      .sweep,.edge{display:none}
      .rail>i{width:100%;animation:none;opacity:.85}
    }
  `],
})
export class Loader implements OnDestroy {
  private router = inject(Router);
  readonly on = signal(false);
  private showT?: ReturnType<typeof setTimeout>;
  private hideT?: ReturnType<typeof setTimeout>;
  private shownAt = 0;

  constructor() {
    this.router.events.subscribe((e) => {
      if (e instanceof NavigationStart) {
        if (this.hideT) { clearTimeout(this.hideT); this.hideT = undefined; }
        if (this.on()) return;
        if (this.showT) clearTimeout(this.showT);
        this.showT = setTimeout(() => { this.shownAt = Date.now(); this.on.set(true); }, SHOW_AFTER);
      } else if (e instanceof NavigationEnd || e instanceof NavigationCancel || e instanceof NavigationError) {
        if (this.showT) { clearTimeout(this.showT); this.showT = undefined; }
        if (!this.on()) return;
        const wait = Math.max(0, MIN_VISIBLE - (Date.now() - this.shownAt));
        this.hideT = setTimeout(() => this.on.set(false), wait);
      }
    });
  }

  ngOnDestroy() {
    if (this.showT) clearTimeout(this.showT);
    if (this.hideT) clearTimeout(this.hideT);
  }
}
