import { Component, inject, signal } from '@angular/core';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter } from 'rxjs';
import { Api } from './api';
import { Logo } from './logo';
import { Loader } from './loader';
import { Prefs, T } from './i18n';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Logo, Loader, T],
  template: `
    @if (!bare()) {
    <header class="top">
      <div class="bar">
        <a [routerLink]="api.me() ? '/الرئيسية' : '/'" class="brand" aria-label="ذاكر معي">
          <nb-logo [size]="28" />
          <span class="words"><b>{{ 'ذاكر معي' | t:"Zaker Ma'aya" }}</b><small>Zaker Ma'aya</small></span>
        </a>

        @if (api.me()) {
          <nav class="nav" [class.open]="navOpen()" (click)="navOpen.set(false)">
            <a routerLink="/notebooks" routerLinkActive="on">{{ 'النوتبوك' | t:'Notebook' }}</a>
            @if (oldNotes()) {
              <a routerLink="/ملاحظات-قديمة" routerLinkActive="on">{{ 'ملاحظات قديمة' | t:'Old notes' }}</a>
            }
            <a routerLink="/الخطة" routerLinkActive="on">{{ 'خطتي' | t:'Plan' }}</a>
            <a routerLink="/التقدم" routerLinkActive="on">{{ 'تقدمي' | t:'Progress' }}</a>
            <button class="logout" type="button" (click)="signOut()" data-logout>{{ 'تسجيل الخروج' | t:'Log out' }}</button>
            <a routerLink="/البطاقات" routerLinkActive="on">{{ 'البطاقات' | t:'Flashcards' }}</a>
            <a routerLink="/أجوبة-مراجعة" routerLinkActive="on">{{ 'أجوبة مراجَعة' | t:'Reviewed Q&A' }}</a>
          </nav>
        }

        <span class="grow"></span>

        <!-- نفس التلات سويتشات اللي في اللاندنج، بنفس الترتيب: الوضع، الألوان، اللغة. -->
        <div class="prefs">
          <button class="icon" type="button" id="modebtn" (click)="prefs.toggleMode()"
                  [attr.aria-label]="'تبديل النهار والليل' | t:'Switch light and dark'"
                  [attr.title]="prefs.mode() === 'dark' ? ('نهار' | t:'Light') : ('داكن' | t:'Dark')">
            @if (prefs.mode() === 'dark') {
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.6 1.6M17.4 17.4L19 19M19 5l-1.6 1.6M6.6 17.4L5 19"/></svg>
            } @else {
              <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21 12.8A8.5 8.5 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
            }
            <span class="lbl">{{ prefs.mode() === 'dark' ? ('نهار' | t:'Light') : ('داكن' | t:'Dark') }}</span>
          </button>
          <div class="seg" id="palettebtn" role="group" (click)="prefs.togglePalette()"
               [attr.aria-label]="'ألوان الموقع' | t:'Site colours'">
            <button type="button" [attr.aria-pressed]="prefs.palette() === 'rose'" (click)="$event.stopPropagation(); prefs.setPalette('rose')"
                    [attr.title]="'وردي' | t:'Rose'"><i class="sw-rose"></i><span class="lbl">{{ 'وردي' | t:'Rose' }}</span></button>
            <button type="button" [attr.aria-pressed]="prefs.palette() === 'night'" (click)="$event.stopPropagation(); prefs.setPalette('night')"
                    [attr.title]="'ليلي' | t:'Night'"><i class="sw-night"></i><span class="lbl">{{ 'ليلي' | t:'Night' }}</span></button>
          </div>
          <button class="icon" type="button" id="langbtn" (click)="prefs.toggleLang()"
                  [attr.aria-label]="('تغيير اللغة إلى ' + (prefs.lang() === 'ar' ? 'الإنجليزية' : 'العربية'))"
                  [attr.title]="prefs.lang() === 'ar' ? 'English' : 'العربية'">
            <span class="small">{{ prefs.lang() === 'ar' ? 'EN' : 'ع' }}</span>
          </button>
        </div>

        @if (api.me(); as m) {
          <button class="icon burger" type="button" (click)="navOpen.set(!navOpen())"
                  [attr.aria-expanded]="navOpen()" aria-label="القائمة">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
          </button>

          <details class="acct">
            <summary class="icon acct-btn" [attr.title]="m.user.name" [attr.aria-label]="m.user.name">
              <span class="ini" aria-hidden="true">{{ initial(m.user.name) }}</span>
            </summary>
            <div class="menu card">
              <div class="who-box">
                <span class="who">{{ m.user.name }}</span>
                <small>{{ m.user.role === 'admin' ? ('مسؤول' | t:'Admin') : ('طالب' | t:'Student') }}</small>
              </div>
              <hr>
              <a routerLink="/حسابي">{{ 'حسابي' | t:'Account' }}</a>
              @if (m.user.role === 'admin') {
                <a routerLink="/الإدارة">{{ 'الإدارة' | t:'Admin' }}</a>
                <a routerLink="/الإدارة/الذكاء">{{ 'إدارة الذكاء' | t:'AI admin' }}</a>
                <a routerLink="/الإدارة/مراجعة-الأجوبة">{{ 'مراجعة الأجوبة' | t:'Answer review' }}</a>
                <a routerLink="/الإدارة/سجل-المشاكل">{{ 'سجل المشاكل' | t:'Problems' }}</a>
                <a routerLink="/الإدارة/اقتراحات">{{ 'الاقتراحات' | t:'Suggestions' }}</a>
              }
              <hr>
              <button class="linkish" type="button" (click)="prefs.toggleLang()">{{ 'اللغة: ' | t:'Language: ' }}{{ prefs.lang() === 'ar' ? 'English' : 'العربية' }}</button>
              <button class="linkish" type="button" (click)="prefs.togglePalette()">{{ 'الألوان: ' | t:'Colours: ' }}{{ prefs.palette() === 'rose' ? ('ورد' | t:'rose') : ('ليل' | t:'night') }}</button>
              <button class="linkish" type="button" (click)="prefs.toggleMode()">{{ 'الوضع: ' | t:'Theme: ' }}{{ prefs.mode() === 'dark' ? ('نهار' | t:'light') : ('داكن' | t:'dark') }}</button>
              <hr>
              <button type="button" class="linkish" (click)="out()">{{ 'خروج' | t:'Log out' }}</button>
            </div>
          </details>
        }
      </div>
    </header>
    }
    <nb-loader />
    <main [class.bare]="bare()"><router-outlet /></main>
    @if (!bare()) {
    <footer class="foot muted small">{{ 'ذاكر معي أداة مذاكرة بالذكاء الاصطناعي. مش دكتور ومش بديل عن المراجع. راجع المعلومة الطبية من مصدرك قبل ما تعتمد عليها.' | t:"Zaker Ma'aya is an AI study tool. It is not a doctor and not a substitute for references. Check medical facts against your own sources before relying on them." }}</footer>
    }
  `,
  styles: [`
    .top{position:sticky;top:0;z-index:10;
      background:color-mix(in srgb,var(--paper) 92%,transparent);
      -webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);
      border-bottom:1px solid var(--line)}
    .bar{display:flex;align-items:center;gap:.5rem;min-height:64px;
      max-width:1100px;margin:0 auto;padding:.4rem clamp(1rem,4vw,2rem)}
    .brand{display:flex;align-items:center;gap:.45rem;text-decoration:none;color:var(--ink);font-weight:700;font-size:1.08rem;flex:0 0 auto}
    .words{display:flex;flex-direction:column;line-height:1}
    .words small{font-size:.58rem;letter-spacing:.08em;color:var(--ink2);font-weight:500;margin-top:2px}
    .nav{display:flex;gap:.15rem;margin-inline-start:.6rem;min-width:0}
    .nav a{text-decoration:none;color:var(--ink2);font-size:var(--fs-2);padding:.45rem .7rem;border-radius:var(--r-sm);
      white-space:nowrap;background:transparent}
    @media (hover:hover){
      .nav a:hover{color:var(--ink);background:color-mix(in srgb,var(--ink) 6%,transparent)}
    }
    .nav a.on{color:var(--teal);font-weight:700;background:transparent;
      box-shadow:inset 0 -2px 0 0 var(--teal)}
    .nav .logout{text-decoration:none;color:var(--ink2);font-size:var(--fs-2);padding:.45rem .7rem;
      border-radius:var(--r-sm);background:transparent;border:0;cursor:pointer;font-family:inherit;text-align:start;
      white-space:nowrap}
    .icon{border:1px solid var(--line);background:transparent;color:var(--ink);border-radius:var(--r-sm);
      min-width:var(--ctl-sm);height:var(--ctl-sm);padding:0 .4rem;cursor:pointer;font-size:.88rem;
      display:inline-flex;align-items:center;justify-content:center;flex:0 0 auto}
    .icon:hover{border-color:var(--ink2)}
    .prefs{display:flex;align-items:center;gap:.35rem;flex:0 0 auto}
    .prefs .lbl{font-weight:700;font-size:var(--fs-1)}
    .prefs .seg button{min-height:32px}
    .prefs .icon{gap:.3rem}
    .burger{display:none}
    .acct{position:relative;flex:0 0 auto}
    .acct-btn{width:var(--ctl-sm);height:var(--ctl-sm);min-width:var(--ctl-sm);padding:0;list-style:none;
      font-weight:700;font-size:var(--fs-2);border-radius:var(--r-sm)}
    .acct-btn::-webkit-details-marker{display:none}
    .acct-btn::marker{content:''}
    .ini{line-height:1}
    .menu{position:absolute;inset-inline-end:0;top:calc(100% + .4rem);min-width:13rem;padding:.4rem;
      display:grid;gap:.1rem;box-shadow:0 12px 30px -18px rgba(0,0,0,.45);z-index:20}
    .who-box{display:flex;flex-direction:column;gap:.1rem;padding:.45rem .6rem .3rem}
    .who{font-weight:700;font-size:.95rem;max-width:14rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .who-box small{color:var(--ink2);font-size:.78rem}
    .menu a,.menu .linkish{display:block;text-align:start;text-decoration:none;color:var(--ink);
      background:none;border:0;padding:.5rem .6rem;border-radius:var(--r-sm);font:inherit;font-size:var(--fs-2);cursor:pointer}
    .menu a:hover,.menu .linkish:hover{background:color-mix(in srgb,var(--ink) 6%,transparent)}
    .menu hr{border:0;border-top:1px solid var(--line);margin:.3rem 0}
    main{max-width:1100px;margin:0 auto;padding:1.2rem clamp(1rem,4vw,2rem) 3rem}
    main.bare{max-width:none;padding:0;margin:0}
    .foot{text-align:center;padding:1.5rem 1rem 2rem;max-width:720px;margin:0 auto}
    @media (max-width:900px){
      .bar{min-height:56px;padding:.3rem clamp(.8rem,4vw,1.2rem);gap:.3rem}
      /* التلات سويتشات بتفضل ظاهرة بكلامها ومساحة لمس 44px، من غير ما الهيدر ينزل صف تاني */
      .prefs{gap:.3rem}
      .prefs .lbl{display:inline;font-size:.66rem;font-weight:700;line-height:1}
      .prefs .icon{min-width:40px;height:44px;padding:0 .3rem;gap:.25rem}
      .prefs .seg{min-height:44px}
      .prefs .seg button{padding:0 .4rem;min-height:44px}
      .words{display:none}
      .burger{display:inline-flex;order:1;min-width:44px;height:44px}
      .acct{order:3}
      .acct-btn{width:44px;height:44px;min-width:44px}
      .nav{display:none}
      .nav.open{display:flex;flex-direction:column;position:absolute;inset-inline:0;top:100%;
        margin:0;padding:.4rem .9rem .7rem;gap:.1rem;background:var(--card);border-bottom:1px solid var(--line);
        box-shadow:0 12px 24px -18px rgba(0,0,0,.4)}
      .nav.open a{padding:.6rem .4rem}
    }
    /* شاشات أضيق من ٣٦٠px: نفس السويتشات بكلامها، بس بمساحات أقل عشان الهيدر يفضل سطر واحد من غير سكرول أفقي */
    @media (max-width:360px){
      .bar{gap:.2rem;padding-inline:clamp(.4rem,2.5vw,.7rem)}
      .prefs{gap:.2rem;min-width:0}
      .prefs .lbl{font-size:.6rem}
      .prefs .seg button{padding:0 .28rem}
    }
  `],
})
export class App {
  api = inject(Api);
  prefs = inject(Prefs);
  navOpen = signal(false);
  /** Signing out clears the server session, then lands on the public page so no cached view stays on screen. */
  async signOut() { try { await this.api.logout(); } finally { this.navOpen.set(false); await this.router.navigateByUrl('/'); } }
  private router = inject(Router);
  /** The landing page owns the whole window: no app header and no app footer on top of it. */
  bare = signal(this.isLanding());
  /** The old notes workspace is hidden unless the server switch says otherwise. */
  readonly oldNotes = signal(false);
  constructor() {
    if (this.api.me()) void this.api.features().then(f => this.oldNotes.set(f.old_notes)).catch(() => {});
    this.router.events.pipe(filter(e => e instanceof NavigationEnd)).subscribe(() => this.bare.set(this.isLanding()));
  }
  private isLanding() { const u = (this.router.url || '/').split('?')[0].split('#')[0]; return u === '/' || u === ''; }
  initial(n: string) { return ((n || '').trim().charAt(0) || '؟').toUpperCase(); }
  async out() { await this.api.logout(); this.router.navigate(['/login']); }
}
