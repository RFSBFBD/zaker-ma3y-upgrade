import { Injectable, Pipe, PipeTransform, inject, signal } from '@angular/core';

export type Lang = 'ar' | 'en';
export type Theme = 'default' | 'rose' | 'ocean';

/** Interface language and presentation theme. Both are manual, stored only in this browser, and reversible. */
@Injectable({ providedIn: 'root' })
export class Prefs {
  lang = signal<Lang>('ar');
  theme = signal<Theme>('default');

  constructor() {
    try {
      const l = localStorage.getItem('nb.lang'); const t = localStorage.getItem('nb.theme');
      if (l === 'ar' || l === 'en') this.lang.set(l);
      if (t === 'default' || t === 'rose' || t === 'ocean') this.theme.set(t);
    } catch { /* storage blocked: defaults */ }
    this.apply();
  }
  setLang(l: Lang) { this.lang.set(l); this.save('nb.lang', l); this.apply(); }
  setTheme(t: Theme) { this.theme.set(t); this.save('nb.theme', t); this.apply(); }
  private save(k: string, v: string) { try { localStorage.setItem(k, v); } catch { /* ignore */ } }
  private apply() {
    const d = document.documentElement;
    d.lang = this.lang(); d.dir = this.lang() === 'ar' ? 'rtl' : 'ltr';
    if (this.theme() === 'default') d.removeAttribute('data-theme'); else d.setAttribute('data-theme', this.theme());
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
