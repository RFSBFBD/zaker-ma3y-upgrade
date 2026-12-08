import { Component, OnInit, inject } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Api } from '../api';
import { Logo } from '../logo';
import { T } from '../i18n';

/**
 * The first page a visitor sees. The app itself lives at /الرئيسية, so opening the site never drops someone
 * straight into a signup form: a visitor reads what this is and picks «ابدأ» or «عندي حساب», and a student who
 * is already signed in goes to their lectures without seeing it.
 */
@Component({
  selector: 'nb-landing',
  imports: [RouterLink, Logo, T],
  template: `
    <main class="land">
      <section class="hero">
        <nb-logo [size]="56" />
        <h1>{{ 'ذاكر معي' | t:"Zaker Ma'aya" }}</h1>
        <p class="lead">{{ 'حوّل محاضرتك لملخص وأسئلة وبطاقات، كلها من نص محاضرتك.' | t:'Turn your lecture into a summary, questions and flashcards, all from the lecture text itself.' }}</p>
        <p class="muted">{{ 'ارفع تسجيل أو PDF أو صور، والباقي علينا.' | t:'Upload a recording, a PDF or photos, and we do the rest.' }}</p>
        <div class="cta">
          <a class="btn teal" id="start" routerLink="/signup">{{ 'ابدأ مجانًا' | t:'Start free' }}</a>
          <a class="btn ghost" id="have" routerLink="/login">{{ 'عندي حساب' | t:'I have an account' }}</a>
        </div>
      </section>

      <section class="cards">
        @for (f of feats; track f.ar) {
          <article class="card"><h2>{{ f.ar | t:f.en }}</h2><p>{{ f.dAr | t:f.dEn }}</p></article>
        }
      </section>
    </main>`,
  styles: [`
    .land{max-width:980px;margin:0 auto;padding:2.4rem 1.1rem 3rem;display:grid;gap:2.2rem}
    .hero{display:grid;justify-items:center;text-align:center;gap:.55rem}
    h1{font-size:clamp(1.9rem,4vw,2.5rem);margin:.3rem 0 0}
    .lead{font-size:1.12rem;color:var(--ink);max-width:34rem;margin:0;line-height:1.7}
    .muted{color:var(--ink2);margin:0}
    .cta{display:flex;gap:.7rem;flex-wrap:wrap;justify-content:center;margin-top:.7rem}
    .cta a{text-decoration:none}
    .cards{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
    .card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:1rem 1.1rem;box-shadow:var(--shadow)}
    .card h2{font-size:1.02rem;margin:.1rem 0 .4rem}
    .card p{margin:0;color:var(--ink2);font-size:.95rem;line-height:1.6}
  `],
})
export class LandingPage implements OnInit {
  private api = inject(Api);
  private router = inject(Router);
  feats = [
    { ar: 'ملخص من محاضرتك', en: 'A summary from your lecture', dAr: 'نص منظم بنقط مرتبة، مش كلام عام.', dEn: 'Organised points, not generic text.' },
    { ar: 'أسئلة وبطاقات', en: 'Questions and flashcards', dAr: 'تختبر نفسك على اللي ذاكرته فعلًا.', dEn: 'Test yourself on what you actually studied.' },
    { ar: 'كل نقطة ليها مصدر', en: 'Every point has a source', dAr: 'تقدر تفتح المقطع اللي اتبنت عليه، فمفيش تخمين.', dEn: 'Open the passage each point came from, so nothing is guessed.' },
  ];

  ngOnInit(): void {
    if (this.api.me()) void this.router.navigate(['/الرئيسية']);
  }
}
