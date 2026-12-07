import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterOutlet } from '@angular/router';
import { Api } from './api';
import { Logo } from './logo';
import { Prefs, T } from './i18n';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, Logo, T],
  template: `
    <header class="top">
      <a routerLink="/" class="brand" aria-label="ذاكر معي"><nb-logo [size]="34" /><b>{{ 'ذاكر معي' | t:"Zaker Ma'aya" }}</b></a>
      <span class="grow"></span>
      <button class="btn ghost small" (click)="prefs.setLang(prefs.lang() === 'ar' ? 'en' : 'ar')" [attr.aria-label]="'تغيير اللغة' | t:'Change language'">{{ prefs.lang() === 'ar' ? 'English' : 'عربي' }}</button>
      <select class="theme" [value]="prefs.theme()" (change)="prefs.setTheme($any($event.target).value)" [attr.aria-label]="'شكل الواجهة' | t:'Theme'">
        <option value="default">{{ 'الأساسي' | t:'Classic' }}</option>
        <option value="rose">{{ 'وردي ولاتيه' | t:'Pink & latte' }}</option>
        <option value="ocean">{{ 'أزرق وأسود' | t:'Blue & black' }}</option>
      </select>
      @if (api.me(); as m) {
        <a routerLink="/النوتبوك" class="btn ghost small">{{ 'النوتبوك' | t:'Notebook' }}</a>
        <a routerLink="/الخطة" class="btn ghost small">{{ 'خطتي' | t:'Plan' }}</a>
        <a routerLink="/التقدم" class="btn ghost small">{{ 'تقدمي' | t:'Progress' }}</a>
        <a routerLink="/أجوبة-مراجعة" class="btn ghost small" id="sa-link">{{ 'أجوبة مراجَعة' | t:'Reviewed Q&A' }}</a>
        <a routerLink="/البطاقات" class="btn ghost small">{{ 'البطاقات' | t:'Flashcards' }}</a>
        <a routerLink="/حسابي" class="btn ghost small">{{ 'حسابي' | t:'Account' }}</a>
        @if (m.user.role === 'admin') { <a routerLink="/الإدارة" class="btn ghost small">{{ 'الإدارة' | t:'Admin' }}</a> }
        <span class="muted small hide-s">{{ m.user.name }}</span>
        <button class="btn ghost small" (click)="out()">{{ 'خروج' | t:'Log out' }}</button>
      }
    </header>
    <main><router-outlet /></main>
    <footer class="foot muted small">{{ 'ذاكر معي أداة مذاكرة بالذكاء الاصطناعي. مش دكتور ومش بديل عن المراجع. راجع المعلومة الطبية من مصدرك قبل ما تعتمد عليها.' | t:"Zaker Ma'aya is an AI study tool. It is not a doctor and not a substitute for references. Check medical facts against your own sources before relying on them." }}</footer>
  `,
  styles: [`
    .top{display:flex;align-items:center;gap:.8rem;padding:.7rem clamp(1rem,4vw,2.5rem);position:sticky;top:0;z-index:5;
      background:var(--paper);border-bottom:1px solid var(--line)}
    .theme{width:auto;min-height:36px;border:1.5px solid var(--line);background:var(--card);border-radius:12px;padding:.2rem .5rem;font-size:.9rem}
    .top{flex-wrap:wrap}
    .brand{display:flex;align-items:center;gap:.5rem;text-decoration:none;color:var(--ink);font-size:1.25rem}
    main{max-width:1100px;margin:0 auto;padding:1.2rem clamp(1rem,4vw,2rem) 3rem}
    .foot{text-align:center;padding:1.5rem 1rem 2rem;max-width:720px;margin:0 auto}
    @media (max-width:520px){.hide-s{display:none}}
  `],
})
export class App {
  api = inject(Api);
  prefs = inject(Prefs);
  private router = inject(Router);
  async out() { await this.api.logout(); this.router.navigate(['/دخول']); }
}
