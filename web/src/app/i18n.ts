import { Injectable, Pipe, PipeTransform, inject, signal } from '@angular/core';

export type Lang = 'ar' | 'en';
export type Palette = 'rose' | 'night';
export type Mode = 'light' | 'dark';

/**
 * لغة الواجهة، ومود الهوية (ورد/ليل)، ونهار/ليل.
 * نفس نظام اللاندنج: data-palette + data-theme، والاختيار محفوظ في المتصفح بس.
 */
@Injectable({ providedIn: 'root' })
export class Prefs {
  lang = signal<Lang>('ar');
  palette = signal<Palette>('rose');
  mode = signal<Mode>('light');

  constructor() {
    try {
      const l = localStorage.getItem('nb.lang');
      const p = localStorage.getItem('nb.palette');
      const m = localStorage.getItem('nb.mode');
      if (l === 'ar' || l === 'en') this.lang.set(l);
      if (p === 'rose' || p === 'night') this.palette.set(p);
      if (m === 'light' || m === 'dark') {
        this.mode.set(m);
      } else {
        // أول زيارة: نحترم إعداد الجهاز، ونحوّل الثيم القديم لو موجود.
        const old = localStorage.getItem('nb.theme');
        if (old === 'rose') this.palette.set('rose');
        if (old === 'ocean') this.palette.set('night');
        if (typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches) this.mode.set('dark');
      }
    } catch { /* storage blocked: defaults */ }
    this.apply();
  }

  setLang(l: Lang) { this.lang.set(l); this.save('nb.lang', l); this.apply(); }
  setPalette(p: Palette) { this.palette.set(p); this.save('nb.palette', p); this.apply(); }
  setMode(m: Mode) { this.mode.set(m); this.save('nb.mode', m); this.apply(); }
  toggleLang() { this.setLang(this.lang() === 'ar' ? 'en' : 'ar'); }
  togglePalette() { this.setPalette(this.palette() === 'rose' ? 'night' : 'rose'); }
  toggleMode() { this.setMode(this.mode() === 'dark' ? 'light' : 'dark'); }

  /**
   * تبديل النهار والليل بأنيميشن دائري من مكان الزرار (View Transitions + clip-path)، وبيرجع للتبديل العادي
   * لو المتصفح مش داعم أو المستخدم طالب تقليل الحركة.
   */
  switchMode(ev?: { clientX?: number; clientY?: number }) {
    const next: Mode = this.mode() === 'dark' ? 'light' : 'dark';
    const doc = document as unknown as { startViewTransition?: (cb: () => void) => { ready: Promise<void> } };
    const reduce = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!doc.startViewTransition || reduce) { this.setMode(next); return; }
    const x = typeof ev?.clientX === 'number' ? ev.clientX : innerWidth / 2;
    const y = typeof ev?.clientY === 'number' ? ev.clientY : 0;
    const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    const t = doc.startViewTransition(() => this.setMode(next));
    void t.ready.then(() => {
      document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
        { duration: 280, easing: 'ease-in-out', pseudoElement: '::view-transition-new(root)' },
      );
    }).catch(() => undefined);
  }

  private save(k: string, v: string) { try { localStorage.setItem(k, v); } catch { /* ignore */ } }

  private apply() {
    const d = document.documentElement;
    d.lang = this.lang(); d.dir = this.lang() === 'ar' ? 'rtl' : 'ltr';
    d.setAttribute('data-palette', this.palette());
    if (this.mode() === 'dark') d.setAttribute('data-theme', 'dark'); else d.removeAttribute('data-theme');
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      const c = this.mode() === 'dark'
        ? (this.palette() === 'rose' ? '#1E1017' : '#0D1220')
        : (this.palette() === 'rose' ? '#FBF3EC' : '#F4F5F7');
      meta.setAttribute('content', c);
    }
  }
}

/** {{ 'عربي' | t:'English' }}. Missing English falls back to the Arabic text, never to a guess. */
@Pipe({ name: 't', pure: false })
export class T implements PipeTransform {
  private p = inject(Prefs);
  transform(ar: string, en?: string): string { return this.p.lang() === 'en' && en ? en : ar; }
}

/** English names for the built-in faculties and stages, keyed by id. The Arabic names come from the server. */
export const EN_NAMES: Record<string, string> = {
  'human-medicine': 'Human medicine', dentistry: 'Dentistry', 'physical-therapy': 'Physical therapy', pharmacy: 'Pharmacy', nursing: 'Nursing', veterinary: 'Veterinary medicine', agriculture: 'Agriculture', 'education-biology': 'Education (Biology)', 'other-medical': 'Another medical faculty',
  basic: 'Basic sciences', clinical: 'Clinical', internship: 'Internship', postgrad: 'Postgraduate', other: 'Other',
};
