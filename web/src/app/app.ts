import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterOutlet } from '@angular/router';
import { Api } from './api';
import { Logo } from './logo';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, Logo],
  template: `
    <header class="top">
      <a routerLink="/" class="brand" aria-label="نبراس"><nb-logo [size]="34" /><b>نبراس</b></a>
      <span class="grow"></span>
      @if (api.me(); as m) {
        <a routerLink="/حسابي" class="btn ghost small">حسابي</a>
        @if (m.user.role === 'admin') { <a routerLink="/الإدارة" class="btn ghost small">الإدارة</a> }
        <span class="muted small hide-s">{{ m.user.name }}</span>
        <button class="btn ghost small" (click)="out()">خروج</button>
      }
    </header>
    <main><router-outlet /></main>
    <footer class="foot muted small">نبراس أداة مذاكرة بالذكاء الاصطناعي. مش دكتور ومش بديل عن المراجع. راجع المعلومة الطبية من مصدرك قبل ما تعتمد عليها.</footer>
  `,
  styles: [`
    .top{display:flex;align-items:center;gap:.8rem;padding:.7rem clamp(1rem,4vw,2.5rem);position:sticky;top:0;z-index:5;
      background:#f7f2e8;border-bottom:1px solid var(--line)}
    .brand{display:flex;align-items:center;gap:.5rem;text-decoration:none;color:var(--ink);font-size:1.25rem}
    main{max-width:1100px;margin:0 auto;padding:1.2rem clamp(1rem,4vw,2rem) 3rem}
    .foot{text-align:center;padding:1.5rem 1rem 2rem;max-width:720px;margin:0 auto}
    @media (max-width:520px){.hide-s{display:none}}
  `],
})
export class App {
  api = inject(Api);
  private router = inject(Router);
  async out() { await this.api.logout(); this.router.navigate(['/دخول']); }
}
