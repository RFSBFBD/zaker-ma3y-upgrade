import { Component, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Api } from './api';
import { Logo } from './logo';
import { Prefs, T } from './i18n';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Logo, T],
  template: `
    <header class="top">
      <a [routerLink]="api.me() ? '/الرئيسية' : '/'" class="brand" aria-label="ذاكر معي">
        <nb-logo [size]="28" />
        <span class="words"><b>{{ 'ذاكر معي' | t:"Zaker Ma'aya" }}</b><small>Zaker Ma'aya</small></span>
      </a>

      @if (api.me()) {
        <nav class="nav" [class.open]="navOpen()" (click)="navOpen.set(false)">
          <a routerLink="/النوتبوك" routerLinkActive="on">{{ 'النوتبوك' | t:'Notebook' }}</a>
          <a routerLink="/الخطة" routerLinkActive="on">{{ 'خطتي' | t:'Plan' }}</a>
          <a routerLink="/التقدم" routerLinkActive="on">{{ 'تقدمي' | t:'Progress' }}</a>
          <a routerLink="/البطاقات" routerLinkActive="on">{{ 'البطاقات' | t:'Flashcards' }}</a>
          <a routerLink="/أجوبة-مراجعة" routerLinkActive="on">{{ 'أجوبة مراجَعة' | t:'Reviewed Q&A' }}</a>
        </nav>
      }

      <span class="grow"></span>

      <button class="icon" type="button" id="langbtn" (click)="prefs.toggleLang()"
              [attr.aria-label]="('تغيير اللغة إلى ' + (prefs.lang() === 'ar' ? 'الإنجليزية' : 'العربية'))"
              [attr.title]="prefs.lang() === 'ar' ? 'English' : 'العربية'"
              style="display:inline-flex;align-items:center;gap:.3rem;min-width:44px">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.7 2.6 15.3 0 18M12 3c-2.6 2.7-2.6 15.3 0 18"/></svg>
        <span class="small">{{ prefs.lang() === 'ar' ? 'EN' : 'ع' }}</span>
      </button>
      <button class="icon" type="button" id="palettebtn" (click)="prefs.togglePalette()"
              [attr.aria-label]="'تبديل الألوان (ورد / ليل)' | t:'Switch colours (rose / night)'"
              [attr.title]="(prefs.palette() === 'rose' ? 'ورد' : 'ليل')">
        {{ prefs.palette() === 'rose' ? 'ورد' : 'ليل' }}
      </button>
      <button class="icon" type="button" (click)="prefs.toggleMode()"
              [attr.aria-label]="'تبديل النهار والليل' | t:'Switch light and dark'"
              [attr.title]="prefs.mode() === 'dark' ? 'نهار' : 'ليل'">
        @if (prefs.mode() === 'dark') {
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.6 1.6M17.4 17.4L19 19M19 5l-1.6 1.6M6.6 17.4L5 19"/></svg>
        } @else {
          <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M21 12.8A8.5 8.5 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
        }
      </button>

      @if (api.me(); as m) {
        <button class="icon burger" type="button" (click)="navOpen.set(!navOpen())"
                [attr.aria-expanded]="navOpen()" aria-label="القائمة">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
        </button>

        <details class="acct">
          <summary class="btn ghost small">
            <span class="who">{{ m.user.name }}</span>
            <svg class="caret" width="10" height="10" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M6 9l6 6 6-6z"/></svg>
          </summary>
          <div class="menu card">
            <a routerLink="/حسابي">{{ 'حسابي' | t:'Account' }}</a>
            <button class="linkish" type="button" (click)="prefs.toggleLang()">{{ 'اللغة: ' | t:'Language: ' }}{{ prefs.lang() === 'ar' ? 'English' : 'العربية' }}</button>
            <button class="linkish" type="button" (click)="prefs.toggleMode()">{{ 'الوضع: ' | t:'Theme: ' }}{{ prefs.mode() === 'dark' ? ('نهار' | t:'light') : ('ليل' | t:'dark') }}</button>
            @if (m.user.role === 'admin') {
              <a routerLink="/الإدارة">{{ 'الإدارة' | t:'Admin' }}</a>
              <a routerLink="/الإدارة/الذكاء">{{ 'إدارة الذكاء' | t:'AI admin' }}</a>
              <a routerLink="/الإدارة/مراجعة-الأجوبة">{{ 'مراجعة الأجوبة' | t:'Answer review' }}</a>
              <a routerLink="/الإدارة/سجل-المشاكل">{{ 'سجل المشاكل' | t:'Problems' }}</a>
              <a routerLink="/الإدارة/اقتراحات">{{ 'الاقتراحات' | t:'Suggestions' }}</a>
            }
            <hr>
            <button type="button" class="linkish" (click)="prefs.setLang(prefs.lang() === 'ar' ? 'en' : 'ar')">
              {{ prefs.lang() === 'ar' ? 'English' : 'عربي' }}
            </button>
            <button type="button" class="linkish" (click)="out()">{{ 'خروج' | t:'Log out' }}</button>
          </div>
        </details>
      }
    </header>
    <main><router-outlet /></main>
    <footer class="foot muted small">{{ 'ذاكر معي أداة مذاكرة بالذكاء الاصطناعي. مش دكتور ومش بديل عن المراجع. راجع المعلومة الطبية من مصدرك قبل ما تعتمد عليها.' | t:"Zaker Ma'aya is an AI study tool. It is not a doctor and not a substitute for references. Check medical facts against your own sources before relying on them." }}</footer>
  `,
  styles: [`
    .top{display:flex;align-items:center;gap:.4rem;min-height:64px;padding:.4rem clamp(1rem,3vw,2rem);
      position:sticky;top:0;z-index:10;
      background:color-mix(in srgb,var(--paper) 92%,transparent);
      -webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);
      border-bottom:1px solid var(--line)}
    .brand{display:flex;align-items:center;gap:.45rem;text-decoration:none;color:var(--ink);font-weight:700;font-size:1.08rem}
    .words{display:flex;flex-direction:column;line-height:1}
    .words small{font-size:.58rem;letter-spacing:.08em;color:var(--ink2);font-weight:500;margin-top:2px}
    .nav{display:flex;gap:.1rem;margin-inline-start:1rem}
    .nav a{text-decoration:none;color:var(--ink2);font-size:.94rem;padding:.45rem .65rem;border-radius:8px;white-space:nowrap}
    .nav a:hover{color:var(--ink);background:color-mix(in srgb,var(--ink) 6%,transparent)}
    .nav a.on{color:var(--teal);font-weight:600;background:color-mix(in srgb,var(--teal) 10%,transparent)}
    .icon{border:1px solid var(--line);background:transparent;color:var(--ink);border-radius:8px;
      min-width:34px;height:34px;padding:0 .5rem;cursor:pointer;font-size:.88rem;
      display:inline-flex;align-items:center;justify-content:center}
    .icon:hover{border-color:var(--ink2)}
    .burger{display:none}
    .acct{position:relative}
    .acct summary{list-style:none;cursor:pointer;display:inline-flex;align-items:center;gap:.35rem;max-width:11rem}
    .acct summary::-webkit-details-marker{display:none}
    .who{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .caret{opacity:.6;font-size:.75rem}
    .menu{position:absolute;inset-inline-end:0;top:calc(100% + .4rem);min-width:12rem;padding:.4rem;
      display:grid;gap:.1rem;box-shadow:0 12px 30px -18px rgba(0,0,0,.45);z-index:20}
    .menu a,.menu .linkish{display:block;text-align:start;text-decoration:none;color:var(--ink);
      background:none;border:0;padding:.5rem .6rem;border-radius:6px;font:inherit;font-size:.92rem;cursor:pointer}
    .menu a:hover,.menu .linkish:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
    .menu hr{border:0;border-top:1px solid var(--line);margin:.3rem 0}
    main{max-width:1100px;margin:0 auto;padding:1.2rem clamp(1rem,4vw,2rem) 3rem}
    .foot{text-align:center;padding:1.5rem 1rem 2rem;max-width:720px;margin:0 auto}
    @media (max-width:900px){
      .top{min-height:56px;padding:.35rem .9rem}
      .burger{display:inline-flex}
      .nav{display:none}
      .nav.open{display:flex;flex-direction:column;position:absolute;inset-inline:0;top:100%;
        margin:0;padding:.4rem .9rem .7rem;gap:.1rem;background:var(--card);border-bottom:1px solid var(--line);
        box-shadow:0 12px 24px -18px rgba(0,0,0,.4)}
      .nav.open a{padding:.6rem .4rem}
      .acct summary .who{display:none}
    }
  `],
})
export class App {
  api = inject(Api);
  prefs = inject(Prefs);
  navOpen = signal(false);
  private router = inject(Router);
  async out() { await this.api.logout(); this.router.navigate(['/login']); }
}
