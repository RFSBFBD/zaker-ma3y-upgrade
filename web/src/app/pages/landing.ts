import { Component, OnInit, inject, input, signal } from '@angular/core';
import { Prefs, T } from '../i18n';
import { Router, RouterLink } from '@angular/router';
import { Api } from '../api';
import { Logo } from '../logo';
import { environment } from '../../environments/environment';

/** One inline icon set for the landing. Line icons on purpose: they sit on the identity palette without shouting. */
@Component({
  selector: 'nb-ico',
  template: `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      @switch (name()) {
        @case ('upload') { <path d="M12 16V4m0 0L7 9m5-5 5 5"/><path d="M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2"/> }
        @case ('source') { <path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1"/><path d="M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/> }
        @case ('quiz') { <circle cx="12" cy="12" r="9"/><path d="M9.5 9.2a2.6 2.6 0 1 1 3.4 2.5c-.6.2-.9.8-.9 1.4v.4"/><path d="M12 17h.01"/> }
        @case ('cards') { <rect x="3" y="7" width="12" height="14" rx="2"/><path d="M7 4h11a2 2 0 0 1 2 2v11"/> }
        @case ('honest') { <path d="M12 3 4 6v6c0 4.4 3.2 7.7 8 9 4.8-1.3 8-4.6 8-9V6l-8-3Z"/><path d="m9 12 2 2 4-4"/> }
        @case ('map') { <circle cx="12" cy="5" r="2.2"/><circle cx="5" cy="18" r="2.2"/><circle cx="19" cy="18" r="2.2"/><path d="M12 7.2 6.4 15.8M12 7.2l5.6 8.6M7.2 18h9.6"/> }
        @case ('book') { <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v16H5.5A1.5 1.5 0 0 1 4 18.5v-13Z"/><path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H13v16h5.5a1.5 1.5 0 0 0 1.5-1.5v-13Z"/> }
        @case ('clock') { <circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/> }
        @case ('phone') { <rect x="7" y="2.5" width="10" height="19" rx="2.4"/><path d="M11 18.5h2"/> }
        @case ('check') { <path d="m4 12.5 5 5L20 6.5"/> }
        @case ('lang') { <path d="M3 5h11M8 3v2c0 5-2.5 8-5 9"/><path d="M6 12c1 3 3.5 5 7 6"/><path d="M13 21l4.5-11L22 21"/><path d="M15 17h5"/> }
        @case ('exam') { <path d="M7 3h7l4 4v14a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Z"/><path d="M14 3v4h4"/><path d="M9 13h6M9 17h4"/> }
      }
    </svg>`,
  styles: [`
    :host{display:inline-flex;flex:none}svg{width:1.3rem;height:1.3rem}
  `],
})
export class Ico { name = input.required<string>(); }

interface Faq { q: string; a: string }

/**
 * The first page a visitor sees, built from our own identity: maroon and rose on cream, and the same dark mode the
 * app has. It never shows a screenshot of the product: the hero card is a drawn mock, and every section says what
 * the tool actually does. The app lives at /الرئيسية, so opening the site never drops someone into a signup form.
 */
@Component({
  selector: 'nb-landing',
  imports: [RouterLink, Logo, Ico, T],
  template: `
  <div class="land" dir="rtl">
    <header class="nav">
      <div class="wrap row-nav">
        <a class="brand" routerLink="/" aria-label="ذاكر معي"><nb-logo [size]="30" /><span>ذاكر معي</span></a>
        <nav class="links" aria-label="روابط الصفحة">
          <a href="#how">إزاي بتشتغل</a>
          <a href="#what">من يومك</a>
          <a href="#faq">أسئلة</a>
        </nav>
        <!-- التلات سويتشات: الوضع، الألوان، اللغة. نفس الترتيب في التطبيق. -->
        <div class="prefs">
          <button class="icon" id="land-mode" type="button" (click)="prefs.switchMode($event)"
                  [attr.aria-label]="prefs.mode() === 'dark' ? 'الوضع النهاري' : 'الوضع الليلي'"
                  [attr.title]="prefs.mode() === 'dark' ? ('نهار' | t:'Light') : ('ليل' | t:'Dark')">
            @if (prefs.mode() === 'dark') {
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.6 1.6M17.4 17.4L19 19M19 5l-1.6 1.6M6.6 17.4L5 19"/></svg>
            } @else {
              <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21 12.8A8.5 8.5 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
            }
            <span class="mode-t">{{ prefs.mode() === 'dark' ? ('نهار' | t:'Light') : ('ليل' | t:'Dark') }}</span>
          </button>
          <div class="seg" role="group" id="land-palette" [attr.aria-label]="'ألوان الموقع' | t:'Site colours'">
            <button type="button" id="land-palette-rose" [attr.aria-pressed]="prefs.palette() === 'rose'" (click)="prefs.setPalette('rose')"
                    [attr.title]="'وردي' | t:'Rose'"><i class="sw-rose"></i><span class="lbl">{{ 'وردي' | t:'Rose' }}</span></button>
            <button type="button" id="land-palette-night" [attr.aria-pressed]="prefs.palette() === 'night'" (click)="prefs.setPalette('night')"
                    [attr.title]="'ليلي' | t:'Night'"><i class="sw-night"></i><span class="lbl">{{ 'ليلي' | t:'Night' }}</span></button>
          </div>
          <button class="icon" id="land-lang" type="button" (click)="prefs.toggleLang()"
                  [attr.aria-label]="prefs.lang() === 'ar' ? 'Switch to English' : 'التبديل للعربية'"
                  [attr.title]="prefs.lang() === 'ar' ? 'English' : 'العربية'">
            <span class="small">{{ prefs.lang() === 'ar' ? 'EN' : 'ع' }}</span>
          </button>
        </div>
        <div class="nav-cta">
          <a class="btn ghost small" id="have" routerLink="/login">عندي حساب</a>
          <a class="btn teal small" id="start" routerLink="/signup">ابدأ مذاكرة</a>
        </div>
      </div>
    </header>

    <!-- ١ · الهيرو -->
    <section class="hero">
      <div class="wrap hero-grid">
        <div class="hero-txt" data-reveal>
          <p class="eyebrow">مذاكرة من محاضرتك إنت</p>
          <h1>ارفع محاضرتك،<br><em>وذاكر معاك.</em></h1>
          <p class="lead">سجّل المحاضرة صوت، أو ارفع PDF أو صور. بنطلعلك ملخص بنقط، وشرح، وخريطة محتوى، وأسئلة وبطاقات مذاكرة، وكل نقطة مربوطة بالمقطع اللي جت منه في محاضرتك.</p>
          <div class="cta">
            <a class="btn teal" routerLink="/signup">ابدأ مذاكرة</a>
            <a class="btn ghost" href="#how">شوف إزاي بتشتغل</a>
          </div>
          <p class="trial"><nb-ico name="clock" /> التجربة ٣ أيام مجانًا · مادة واحدة · من غير أي دفع. تأكيد برقم الموبايل بس.</p>
        </div>

        <div class="hero-art" data-reveal aria-hidden="true">
          <div class="mock">
            <div class="mock-top"><span class="dots"><i></i><i></i><i></i></span><span class="mock-chip">محاضرة جديدة</span></div>
            <div class="wave">@for (h of wave; track $index) { <i [style.height.%]="h"></i> }</div>
            <div class="mock-rows">
              @for (r of mockRows; track r.n) {
                <div class="mock-row"><span class="num">{{ r.n }}</span><span class="lines"><i></i><i></i></span><span class="src">{{ r.src }} مصادر</span></div>
              }
            </div>
            <div class="mock-foot"><span class="pill-soft">الملخص جاهز</span><span class="pill-soft">١٢ سؤال</span><span class="pill-soft">٨ بطاقات</span></div>
          </div>
          <div class="bubble">
            <b>مش لاقي ده في محاضرتك</b>
            <span>بنقولها بدل ما نخترع.</span>
          </div>
        </div>
      </div>
    </section>

    <!-- ٢ · شريط المزايا -->
    <section class="strip-sec">
      <div class="wrap strip" data-reveal>
        @for (f of strip; track f.t) {
          <div class="strip-i"><nb-ico [name]="f.i" /><span>{{ f.t }}</span></div>
        }
      </div>
    </section>

    <!-- ٣ · ثلاث خطوات -->
    <section class="sec" id="how">
      <div class="wrap">
        <header class="sec-head" data-reveal>
          <p class="eyebrow">إزاي بتشتغل</p>
          <h2>ثلاث خطوات، وبس</h2>
        </header>
        <div class="steps" data-reveal>
          @for (s of steps; track s.n) {
            <article class="step"><span class="step-n">{{ s.n }}</span><h3>{{ s.t }}</h3><p>{{ s.d }}</p></article>
          }
        </div>
      </div>
    </section>

    <!-- ٤ · مش شات وخلاص -->
    <section class="sec" id="what">
      <div class="wrap">
        <header class="sec-head" data-reveal>
          <p class="eyebrow">من يومك</p>
          <h2>ست لحظات،<br>وكل واحدة ليها حل.</h2>
          <p class="sec-sub">مش مزايا على ورق. دي حاجات بتحصل كل أسبوع، وده اللي بيتعمل فيها هنا.</p>
        </header>
        <div class="grid6" data-reveal>
          @for (c of cases; track c.t) {
            <article class="fcard"><span class="when">{{ c.when }}</span><nb-ico [name]="c.i" /><h3>{{ c.t }}</h3><p>{{ c.d }}</p></article>
          }
        </div>
        <article class="wide" data-reveal>
          <nb-ico name="exam" />
          <div><h3>امتحاناتك السابقة بتتحسب</h3><p>الصق أسئلة امتحانات فاتت لنفس المادة، ونقولك إيه اللي بيتكرر فيها. عدد بسيط وواضح، ومش توقّع لامتحان جاي.</p></div>
        </article>
      </div>
    </section>

    <!-- ٥ · القسم الفاتح -->
    <section class="band">
      <div class="wrap band-grid">
        <div data-reveal>
          <p class="eyebrow dark">بصراحة</p>
          <h2>أنا مش بديل المحاضرة،<br>أنا اللي بيفهمك.</h2>
          <p class="band-p">المحتوى كله بيتبني من نص محاضرتك إنت. مش دكتور، ومش مرجع، ومش بديل عن الاتنين. بنرتّب لك اللي عندك، وبنوريك كل نقطة جت من فين، عشان تراجع من مصدرك.</p>
          <ul class="band-list">
            <li><nb-ico name="check" /> كل نقطة مربوطة بمقطع من المحاضرة</li>
            <li><nb-ico name="check" /> لو المحاضرة ما غطّتش حاجة، بنقول كده</li>
            <li><nb-ico name="check" /> النص الأصلي بيفضل زي ما هو، مش بنغيّره</li>
          </ul>
        </div>
        <figure class="quote" data-reveal>
          <blockquote>مش لاقي ده في محاضرتك.</blockquote>
          <figcaption>جملة بتظهر بدل إجابة مخترعة. مبدأ في ذاكر معي، مش شهادة من حد.</figcaption>
        </figure>
      </div>
    </section>

    <!-- ٦ · الكليات + الأسئلة -->
    <section class="sec" id="faq">
      <div class="wrap">
        <header class="sec-head" data-reveal>
          <p class="eyebrow">الأسئلة</p>
          <h2>كل كلية ليها محتواها</h2>
          <p class="sec-sub">المنهج مش واحد، فالأسلوب بيتغيّر حسب كليتك. اختار كليتك وشوف.</p>
        </header>
        <div class="chips" role="tablist" aria-label="الكليات" data-reveal>
          @for (f of facs; track f.n; let i = $index) {
            <button class="chip" role="tab" [attr.aria-selected]="pick() === i" [class.on]="pick() === i" (click)="pick.set(i)">{{ f.n }}</button>
          }
        </div>
        <p class="chip-note" data-reveal><b>{{ facs[pick()].n }}:</b> {{ facs[pick()].d }}</p>

        <h3 class="faq-h" data-reveal>اللي بيتسأل كتير</h3>
        <div class="faq" data-reveal>
          @for (q of faqs; track q.q; let i = $index) {
            <div class="faq-i" [class.open]="open() === i">
              <button class="faq-q" [attr.aria-expanded]="open() === i" (click)="toggle(i)"><span>{{ q.q }}</span><svg class="chev" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
              <div class="faq-a"><div><p>{{ q.a }}</p></div></div>
            </div>
          }
        </div>
      </div>
    </section>

    <!-- ٧ · الختام -->
    <section class="end">
      <div class="wrap">
        <div class="cta-card" data-reveal>
          <h2>يلا نذاكر</h2>
          <p>ارفع أول محاضرة، وشوف بنفسك.</p>
          <a class="btn teal big" routerLink="/signup">ابدأ مذاكرة</a>
          <p class="trial small">٣ أيام مجانًا · مادة واحدة · من غير أي دفع</p>
        </div>
      </div>
    </section>

    <!-- ٨ · الفوتر -->
    <footer class="site-foot" id="contact">
      <div class="wrap">
        <div class="fgrid">
          <div class="fbrand">
            <a class="fbrand-row" routerLink="/" aria-label="ذاكر معي">
              <nb-logo [size]="34" />
              <span class="fbrand-t"><b>ذاكر معي</b><small>Zaker Ma'aya</small></span>
            </a>
            <p class="fbrand-p">محاضراتك وملخصاتك وبطاقاتك، كلها من نص محاضرتك إنت.</p>
            <a class="btn teal" routerLink="/signup">ابدأ مذاكرة</a>
          </div>

          <nav class="fcol" aria-label="المنصة">
            <h3>المنصة</h3>
            <a routerLink="/signup">حساب جديد</a>
            <a routerLink="/login">دخول</a>
            <a href="#how">إزاي بتشتغل</a>
          </nav>

          <nav class="fcol" aria-label="المزايا">
            <h3>المزايا</h3>
            <a href="#what">من يومك</a>
            <a href="#faq">الكليات</a>
            <a href="#faq">الأسئلة الشائعة</a>
          </nav>

          <nav class="fcol" aria-label="تواصل">
            <h3>تواصل</h3>
            <a [attr.href]="waLink" target="_blank" rel="noopener">واتساب الدعم</a>
            <a [attr.href]="waLink" target="_blank" rel="noopener">استرجاع كلمة السر</a>
          </nav>
        </div>

        <div class="flegal">
          <p class="fnote">ذاكر معي أداة مذاكرة بالذكاء الاصطناعي، وليست بديلًا عن المراجع الطبية المعتمدة.</p>
          <p class="fnote fcredit">المحتوى التشريحي:
            <a class="fcred-licence" href="https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html"
               target="_blank" rel="noopener">BodyParts3D, Copyright 2008 DBCLS, CC BY 4.0</a>
            <a class="fcred-notice" href="https://dbarchive.biosciencedbc.jp/update_histories/180"
               target="_blank" rel="noopener">الإشعار</a></p>
          <p class="fcopy">© {{ year }} ذاكر معي · Zaker Ma'aya</p>
        </div>
      </div>
    </footer>
  </div>`,
  styles: [`
    :host{display:block}
    /* مفيش باليتة محلية هنا: اللاندنج بتاخد نفس توكنز الهوية اللي التطبيق بياخدها،
       فـ«وردي» و«ليلي» بيغيّروا الصفحة كلها مرة واحدة، من غير لون ذهبي تالت. */
    .land{--bg:var(--paper);--surface:var(--card);--surface2:var(--surface-2);
      --hair:var(--line);--hair2:var(--line-strong);
      --fg:var(--ink);--fg2:var(--ink2);--mute:var(--ink2);
      --gold:var(--teal);--gold2:var(--teal2);--onGold:var(--btn-fg);
      --cta-bg:linear-gradient(165deg,color-mix(in srgb,var(--teal) 8%,var(--card)),color-mix(in srgb,var(--teal) 16%,var(--card)));
      background:var(--bg);color:var(--fg);overflow-x:hidden}
    .wrap{width:100%;max-width:var(--wrap);margin:0 auto;padding:0 1.1rem}
    h1,h2,h3{margin:0}
    em{font-style:normal;color:var(--gold)}
    .eyebrow{font-size:var(--fs-1);font-weight:700;letter-spacing:.02em;color:var(--gold);margin:0 0 .5rem}
    .eyebrow.dark{color:var(--teal2)}

    /* الشريط العلوي */
    .nav{position:sticky;top:0;z-index:30;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(12px);border-bottom:1px solid var(--hair)}
    .row-nav{display:flex;align-items:center;gap:.6rem;min-height:64px}
    .brand{display:inline-flex;align-items:center;gap:.45rem;font-weight:800;color:var(--fg);text-decoration:none;font-size:var(--fs-3)}
    .links{display:none;gap:1.2rem;margin-inline-start:1.2rem}
    .links a{color:var(--mute);text-decoration:none;font-size:var(--fs-2);font-weight:600}
    .links a:hover{color:var(--gold)}
    .nav-cta{display:flex;gap:.45rem}
    .prefs{display:flex;gap:.4rem;align-items:center;margin-inline-start:auto}
    .icon{border:1px solid var(--hair2);background:transparent;color:var(--fg);border-radius:12px;min-width:38px;height:38px;padding:0 .5rem;cursor:pointer;font:inherit;font-size:var(--fs-2);display:inline-flex;align-items:center;justify-content:center;flex:none}
    .icon:hover{border-color:var(--teal2);color:var(--teal2)}
    .prefs .seg{border-color:var(--hair2)}
    .prefs .seg button{min-height:32px}
    .prefs .icon{gap:.3rem}
    .mode-t{font-weight:700;font-size:var(--fs-1)}
    @media (min-width:900px){.nav-cta{margin-inline-start:.4rem}}
    .nav-cta .btn{text-decoration:none}

    /* الأزرار: الذهبي هو الإجراء الأساسي */
    .land .btn.teal{background:var(--gold);color:var(--onGold);font-weight:800}
    .land .btn.teal:hover{background:var(--gold2)}
    .land .btn.ghost{background:transparent;border:1px solid var(--hair2);color:var(--fg)}

    /* الهيرو */
    .hero{padding:2rem 0 2.4rem}
    .hero-grid{display:grid;gap:2rem}
    .hero-txt h1{font-size:clamp(2rem,7vw,3.3rem);line-height:1.16;letter-spacing:-.01em}
    .lead{margin:.9rem 0 0;font-size:1.03rem;line-height:1.85;color:var(--fg2);max-width:34rem}
    .cta{display:flex;flex-wrap:wrap;gap:.6rem;margin-top:1.2rem}
    .cta .btn{text-decoration:none}
    .trial{display:flex;align-items:center;gap:.4rem;margin:.9rem 0 0;font-size:var(--fs-2);color:var(--mute)}
    .trial nb-ico{color:var(--gold)}
    .trial.small{font-size:var(--fs-1);justify-content:center}

    /* الكارت المرسوم (مش سكرين شوت) */
    .hero-art{position:relative;display:grid;place-items:center;padding:.2rem 0}
    .mock{width:100%;max-width:30rem;background:var(--surface);border:1px solid var(--hair);border-radius:22px;padding:1.1rem;display:grid;gap:.85rem;animation:float 7s ease-in-out infinite;box-shadow:0 30px 60px -40px rgba(0,0,0,.9)}
    .mock-top{display:flex;align-items:center;justify-content:space-between}
    .dots{display:inline-flex;gap:.25rem}
    .dots i{width:.42rem;height:.42rem;border-radius:50%;background:var(--hair2)}
    .mock-chip{font-size:var(--fs-1);font-weight:700;color:var(--gold);background:color-mix(in srgb,var(--gold) 16%,transparent);border-radius:var(--r-pill);padding:.15rem .6rem}
    .wave{display:flex;align-items:center;gap:.18rem;height:3.4rem;padding:.25rem .15rem;border-radius:14px;background:color-mix(in srgb,var(--gold) 10%,transparent)}
    .wave i{flex:1;background:color-mix(in srgb,var(--gold) 70%,transparent);border-radius:var(--r-pill);min-height:6%}
    .mock-rows{display:grid;gap:.5rem}
    .mock-row{display:flex;align-items:center;gap:.5rem;padding:.45rem .55rem;border:1px solid var(--hair);border-radius:12px}
    .num{width:1.35rem;height:1.35rem;flex:none;display:grid;place-items:center;border-radius:50%;background:color-mix(in srgb,var(--gold) 18%,transparent);color:var(--gold);font-size:var(--fs-1);font-weight:700}
    .lines{display:grid;gap:.28rem;flex:1}
    .lines i{display:block;height:.4rem;border-radius:var(--r-pill);background:color-mix(in srgb,var(--fg) 15%,transparent)}
    .lines i:last-child{width:62%}
    .src{font-size:var(--fs-1);color:var(--mute);white-space:nowrap}
    .mock-foot{display:flex;gap:.35rem;flex-wrap:wrap}
    .pill-soft{font-size:var(--fs-1);color:var(--mute);border:1px solid var(--hair);border-radius:var(--r-pill);padding:.1rem .5rem}
    .bubble{position:relative;margin-top:-.5rem;justify-self:end;max-width:15rem;background:var(--gold);color:var(--onGold);border-radius:16px 16px 16px 4px;padding:.6rem .85rem;display:grid;gap:.15rem;box-shadow:0 18px 40px -24px rgba(0,0,0,.9)}
    .bubble b{font-size:var(--fs-2)}
    .bubble span{font-size:var(--fs-1);opacity:.8}

    /* شريط المزايا */
    .strip-sec{padding:0 0 1.6rem}
    .strip{display:grid;grid-template-columns:1fr 1fr;gap:.7rem;background:var(--surface);border:1px solid var(--hair);border-radius:20px;padding:1rem}
    .strip-i{display:flex;align-items:center;gap:.45rem;font-size:var(--fs-2);font-weight:600;color:var(--fg2)}
    .strip-i nb-ico{color:var(--gold)}

    /* الأقسام */
    .sec{padding:3.2rem 0}
    .sec-head{display:grid;gap:.2rem;margin-bottom:1.6rem}
    .sec-head h2{font-size:clamp(1.55rem,5.5vw,2.3rem);line-height:1.25;color:var(--fg)}
    .sec-sub{margin:.35rem 0 0;color:var(--mute);font-size:var(--fs-2);max-width:36rem}

    .steps{display:grid;gap:1rem}
    .step{background:var(--surface);border:1px solid var(--hair);border-radius:20px;padding:1.4rem}
    .step-n{display:inline-grid;place-items:center;width:1.9rem;height:1.9rem;border-radius:50%;background:var(--gold);color:var(--onGold);font-weight:800;font-size:var(--fs-2);margin-bottom:.7rem}
    .step h3{font-size:var(--fs-3);margin-bottom:.4rem;color:var(--fg)}
    .step p{margin:0;color:var(--mute);font-size:var(--fs-2);line-height:1.8}

    .grid6{display:grid;gap:1rem}
    .fcard{background:var(--surface);border:1px solid var(--hair);border-radius:20px;padding:1.25rem}
    .fcard nb-ico{display:flex;color:var(--gold);margin-bottom:.6rem}
    .fcard h3{font-size:var(--fs-3);margin-bottom:.35rem;color:var(--fg)}
    .fcard p{margin:0;color:var(--mute);font-size:var(--fs-2);line-height:1.75}
    .when{display:inline-block;margin-bottom:.5rem;font-size:var(--fs-1);font-weight:700;color:var(--teal2);
      background:color-mix(in srgb,var(--teal) 10%,transparent);border-radius:var(--r-pill);padding:.1rem .5rem}
    .wide{display:flex;gap:.9rem;align-items:flex-start;margin-top:1rem;background:color-mix(in srgb,var(--gold) 8%,transparent);border:1px solid color-mix(in srgb,var(--gold) 32%,transparent);border-radius:20px;padding:1.25rem}
    .wide nb-ico{color:var(--gold);margin-top:.15rem}
    .wide h3{font-size:var(--fs-3);margin-bottom:.35rem;color:var(--fg)}
    .wide p{margin:0;color:var(--fg2);font-size:var(--fs-2);line-height:1.75}

    /* القسم المميّز: سطح تاني من نفس الباليتة، مش أبيض مثبّت */
    .band{background:var(--surface-2);color:var(--fg);padding:3.2rem 0;border-block:1px solid var(--hair)}
    .band-grid{display:grid;gap:1.6rem}
    .band h2{font-size:clamp(1.55rem,5.5vw,2.2rem);line-height:1.28;color:var(--fg)}
    .band-p{margin:.8rem 0 0;color:var(--fg2);font-size:var(--fs-2);line-height:1.9;max-width:34rem}
    .band-list{list-style:none;margin:1.1rem 0 0;padding:0;display:grid;gap:.5rem}
    .band-list li{display:flex;align-items:flex-start;gap:.45rem;font-size:var(--fs-2);color:var(--fg)}
    .band-list nb-ico{color:var(--teal2);margin-top:.1rem}
    .quote{margin:0;background:var(--card);border:1px solid var(--hair);border-radius:20px;padding:1.4rem;box-shadow:var(--shadow-2)}
    .quote blockquote{margin:0;font-size:1.06rem;font-weight:700;line-height:1.65;color:var(--fg)}
    .quote figcaption{margin-top:.55rem;font-size:var(--fs-1);color:var(--mute);line-height:1.75}

    /* الكليات والأسئلة */
    .chips{display:flex;gap:.45rem;overflow-x:auto;padding-bottom:.35rem;scrollbar-width:none}
    .chips::-webkit-scrollbar{display:none}
    .chip{flex:none;border:1px solid var(--hair2);background:transparent;color:var(--fg2);border-radius:var(--r-pill);padding:.45rem .9rem;font:inherit;font-size:var(--fs-2);font-weight:600;cursor:pointer;min-height:38px}
    .chip.on{background:var(--gold);border-color:var(--gold);color:var(--onGold)}
    .chip-note{margin:.8rem 0 0;font-size:var(--fs-2);color:var(--mute);line-height:1.85;min-height:3.4rem}
    .chip-note b{color:var(--fg)}
    .faq-h{margin:2.2rem 0 .8rem;font-size:var(--fs-4);color:var(--fg)}
    .faq{display:grid;gap:.6rem}
    .faq-i{background:var(--surface);border:1px solid var(--hair);border-radius:16px;overflow:hidden}
    .faq-q{width:100%;display:flex;align-items:center;justify-content:space-between;gap:.6rem;background:none;border:0;font:inherit;font-size:var(--fs-2);font-weight:700;color:var(--fg);text-align:start;padding:.95rem 1rem;cursor:pointer;min-height:52px}
    .chev{flex:none;color:var(--gold);transition:transform .25s ease}
    .faq-i.open .chev{transform:rotate(180deg)}
    .faq-a{display:grid;grid-template-rows:0fr;transition:grid-template-rows .28s ease}
    .faq-i.open .faq-a{grid-template-rows:1fr}
    .faq-a>div{overflow:hidden}
    .faq-a p{margin:0;padding:0 1rem 1rem;color:var(--mute);font-size:var(--fs-2);line-height:1.85}

    /* الختام */
    .end{padding:2rem 0 2.4rem}
    .cta-card{background:var(--cta-bg);border:1px solid color-mix(in srgb,var(--gold) 45%,transparent);color:var(--fg);border-radius:24px;padding:2rem 1.2rem;text-align:center;display:grid;justify-items:center;gap:.55rem}
    .cta-card h2{font-size:clamp(1.6rem,6vw,2.2rem);color:var(--fg)}
    .cta-card p{margin:0;color:var(--fg2);font-size:var(--fs-2)}
    .cta-card .btn{background:var(--gold);color:var(--onGold);margin-top:.6rem;text-decoration:none;font-weight:800}
    .cta-card .trial{color:var(--mute)}
    /* الفوتر نسختين: باندا البراند (الافتراضي)، أو «calm» — سطح من الباليتة وشريط براند رفيع.
       النص كله بياخد --band-fg، فتباينه ٨.٦–١٣ في الباندا و٥.٥–١٧ في الهادية. */
    .site-foot{--band-bg:var(--teal2);--band-fg:var(--btn-fg);
      background:var(--band-bg);color:var(--band-fg);margin-top:2.6rem;padding:2.6rem 0 1.4rem}
    .site-foot:not(.calm) nb-logo{--brand-mark:var(--btn-fg);--mark-line:var(--teal2)}
    .site-foot.calm{--band-bg:var(--surface-2);--band-fg:var(--ink);
      border-block-start:3px solid var(--teal)}
    .fgrid{display:grid;gap:1.9rem}
    .fbrand{display:grid;gap:.9rem;justify-items:start}
    .fbrand-row{display:inline-flex;align-items:center;gap:.55rem;color:var(--band-fg);text-decoration:none}
    .fbrand-t{display:grid;line-height:1.15}
    .fbrand-t b{font-size:1.05rem;font-weight:800}
    .fbrand-t small{font-size:.62rem;letter-spacing:.1em;opacity:.78}
    .fbrand-p{margin:0;justify-self:stretch;font-size:var(--fs-2);line-height:1.8;max-width:26rem;
      color:color-mix(in srgb,var(--band-fg) 84%,transparent)}
    .site-foot .btn.teal{background:var(--band-fg);color:var(--band-bg);font-weight:800;text-decoration:none}
    .site-foot .btn.teal:hover{background:color-mix(in srgb,var(--band-fg) 90%,transparent)}
    .site-foot.calm .btn.teal{background:var(--teal);color:var(--btn-fg)}
    .fcol{display:grid;gap:.45rem;align-content:start}
    .fcol h3{margin:0 0 .3rem;font-size:var(--fs-1);font-weight:800;letter-spacing:.02em;
      color:color-mix(in srgb,var(--band-fg) 72%,transparent)}
    .fcol a{color:var(--band-fg);text-decoration:none;font-size:var(--fs-2);font-weight:600;
      width:max-content;max-width:100%;padding:.15rem 0}
    .fcol a:hover{text-decoration:underline;text-underline-offset:3px}
    .fcol a:focus-visible{outline:2px solid var(--band-fg);outline-offset:3px;border-radius:4px}
    .flegal{display:grid;gap:.5rem;margin-top:1.9rem;padding-top:1.1rem;
      border-block-start:1px solid color-mix(in srgb,var(--band-fg) 24%,transparent)}
    .fnote{margin:0;font-size:var(--fs-2);line-height:1.85;max-width:54ch;
      color:color-mix(in srgb,var(--band-fg) 88%,transparent)}
    .fcopy{margin:0;font-size:var(--fs-1);color:color-mix(in srgb,var(--band-fg) 70%,transparent)}
    /* The credit is text on the band, not a band link: the band's link colour washed it out against the footer. */
    .fcredit a{color:inherit;text-decoration:underline;text-underline-offset:2px}
    /* The credit is one Latin sentence: it gets its own line, isolated and unwrapped, so bidi never splits
       "CC BY 4.0" across lines or glues the notice link to it. */
    .fcredit .fcred-licence{display:block;direction:ltr;unicode-bidi:isolate;white-space:nowrap;
      max-width:100%;overflow:hidden;text-overflow:ellipsis}
    .fcredit .fcred-notice{display:inline-block;margin-top:2px}
    @media (min-width:640px){
      .fgrid{grid-template-columns:1fr 1fr;gap:1.6rem 2rem}
      .fbrand{grid-column:1 / -1}
    }
    @media (min-width:900px){
      .fgrid{grid-template-columns:1.7fr 1fr 1fr 1fr;gap:2.4rem;align-items:start}
      .fbrand{grid-column:auto}
      .site-foot{padding:3.4rem 0 1.6rem}
      .flegal{grid-template-columns:1fr auto;align-items:center;gap:1.2rem}
    }

    /* الحركة */
    @keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-7px)}}
    @keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
    [data-reveal]{animation:rise .62s cubic-bezier(.2,.7,.3,1) both}
    @media (prefers-reduced-motion:reduce){
      .mock{animation:none}
      [data-reveal]{animation:none}
      .faq-a{transition:none}
    }

    /* هيدر الموبايل: العلامة لوحدها، أزرار أصغر، والمسارين بايتين */
    @media (max-width:600px){
      .brand span{display:none}
      .row-nav{gap:.35rem}
      .icon{min-width:34px;height:34px;padding:0 .3rem}
      .nav-cta{gap:.3rem}
      .nav-cta .btn{padding:.25rem .5rem;font-size:.78rem;white-space:nowrap}
      .seg .lbl{display:none}
      .prefs .seg button{padding:0 .42rem}
      .mode-t{display:none}
      .brand,.prefs,.nav-cta{flex:none}
      .bubble{justify-self:center;margin-top:.5rem;max-width:20rem}
    }

    @media (min-width:640px){
      .strip{grid-template-columns:repeat(4,1fr)}
      .steps{grid-template-columns:repeat(3,1fr)}
      .grid6{grid-template-columns:1fr 1fr}
    }
    @media (min-width:900px){
      .links{display:flex}
      .hero{padding:4rem 0 4.4rem}
      .hero-grid{grid-template-columns:1.02fr .98fr;align-items:center;gap:2.6rem}
      .sec{padding:5rem 0}
      .band{padding:4.6rem 0}
      .band-grid{grid-template-columns:1.12fr .88fr;align-items:center;gap:2.4rem}
      .grid6{grid-template-columns:repeat(3,1fr)}
      .cta-card{padding:3.2rem 2rem}
      .chip-note{min-height:2.4rem}
      .end{padding:3rem 0 3rem}
    }

  `],
})
export class LandingPage implements OnInit {
  private api = inject(Api);
  private router = inject(Router);
  prefs = inject(Prefs);

  /**
   * رقم الدعم على واتساب، جاي من `environment.supportPhone` (بيتبدل من ملف البيئة وقت البيلد).
   * الرقم الافتراضي هنا احتياطي بس — ومفيش رقم مكتوب في أي مكان تاني في الصفحة.
   */
  supportPhone = environment.supportPhone ?? '201509986867';
  get waLink() { return `https://wa.me/${this.supportPhone}`; }

  /** سنة الحقوق بالأرقام العربي، بتتحسب كل مرة عشان ما تقدمش */
  year = new Date().getFullYear().toString().replace(/\d/g, d => '٠١٢٣٤٥٦٧٨٩'[+d]);

  pick = signal(0);
  open = signal<number | null>(0);

  wave = [22, 48, 34, 72, 56, 88, 40, 66, 30, 78, 52, 92, 44, 62, 28, 70, 38, 84, 50, 60, 32, 74, 46, 58];
  mockRows = [{ n: 1, src: 3 }, { n: 2, src: 7 }, { n: 3, src: 12 }];

  strip = [
    { i: 'upload', t: 'صوت، PDF، أو صور' },
    { i: 'source', t: 'كل نقطة بمصدرها' },
    { i: 'cards', t: 'أسئلة وبطاقات' },
    { i: 'lang', t: 'بالعربي زي محاضرتك' },
  ];

  steps = [
    { n: '١', t: 'ارفع المحاضرة', d: 'تسجيل صوتي، أو PDF فيه نص، أو صور. لحد ١٠ ملفات مرة واحدة، والأصل بيتشال بعد التحويل.' },
    { n: '٢', t: 'بنقراها ونرتّبها', d: 'بنطلع النص، ونقسّمه، ونبني ملخص وشرح وخريطة محتوى، وكل جزء مربوط بمكانه.' },
    { n: '٣', t: 'ذاكر واختبر نفسك', d: 'أسئلة من نص محاضرتك، وبطاقات، وتقييمك الذاتي بيرتّب لك اللي محتاج مراجعة.' },
  ];

  cases = [
    { when: 'بعد المحاضرة', i: 'upload', t: 'لسه خارج من السكشن', d: 'سجّل الصوت وإنت ماشي. بعد ما ترفعه بتلاقي ملخص بنقط، وكل نقطة جنبها رقم المقطع اللي جت منه.' },
    { when: 'بالليل', i: 'source', t: 'واقف عند نقطة مش فاهمها', d: 'اسأل على النقطة دي من محاضرتك. الجواب بيوريك المقطع، ولو مش موجود بيقول «مش لاقي ده في محاضرتك».' },
    { when: 'قبل السكشن', i: 'book', t: 'السلايدز لسه على اللاب', d: 'ارفع PDF السلايدز أو صور السبورة، وبنطلّع النص ونبني عليه نفس الملخص والشرح.' },
    { when: 'قبل الامتحان', i: 'cards', t: 'مش عارف تبدأ منين', d: 'بطاقات مذاكرة بتتكرر على اللي بتنساه إنت، وكل محاضرة عليها «جاهز» أو «بيتذاكر» عشان تعرف إنت فين.' },
    { when: 'في الأتوبيس', i: 'map', t: 'عندك ١٠ دقايق', d: 'خريطة محتوى تفتحها وتقفلها بسرعة: الأساسي واللي بيتفرّع منه، من غير ما تقرا كل حاجة.' },
    { when: 'آخر الأسبوع', i: 'quiz', t: 'محتاج تعرف إنت فين', d: '«خطتي» بتوزّع محاضراتك على الأيام، و«تقدمي» بيوريك اللي خلص واللي فاضل قبل الامتحان.' },
  ];

  facs = [
    { n: 'الطب البشري', d: 'ربط بين البنية والوظيفة والمرض، وتفكير إكلينيكي من نص محاضرتك.' },
    { n: 'طب الأسنان', d: 'ربط المفهوم النظري بالتطبيق والإجراء في مجال الأسنان.' },
    { n: 'الصيدلة', d: 'آلية العمل والتفاعلات والاستخدام، من غير أي جرعة مش موجودة في النص.' },
    { n: 'التمريض', d: 'الملاحظة والتقييم والتنفيذ الآمن والتوثيق ورعاية المريض.' },
    { n: 'العلاج الطبيعي', d: 'الحركة والوظيفة والفحص، وربطها بخطة العلاج والتأهيل.' },
    { n: 'الطب البيطري', d: 'الفروق بين الأنواع، والربط بين البنية والوظيفة والمرض.' },
    { n: 'الزراعة', d: 'العملية الحيوية أو الإنتاجية والعوامل المؤثرة وتطبيقها في الحقل.' },
    { n: 'كلية تانية', d: 'الأسلوب العام، واسم كليتك بيتكتب في حسابك، والمحتوى من محاضرتك.' },
  ];

  faqs: Faq[] = [
    { q: 'هل بيحلّلي الامتحان؟', a: 'لأ. بيساعدك تفهم وتحفظ وتراجع من محاضرتك، وبيوريك كل نقطة جت من فين. مفيش وعود بدرجات، والمراجعة النهائية من مصدرك.' },
    { q: 'المحاضرات بترفع إزاي؟', a: 'تسجيل صوتي، أو ملف PDF فيه نص، أو صور، لحد ١٠ ملفات مرة واحدة ومساحة ٥٠ ميجا. اللي بيتحفظ هو النص والملخص، والأصل بيتمسح بعد التحويل.' },
    { q: 'التجربة ٣ أيام محتاجة كارت؟', a: 'لأ، مفيش كارت. بتعمل حساب برقم موبايلك، وبتأكّده بكود، والتجربة ٣ أيام كاملة.' },
    { q: 'المحتوى بتاعي بيتحفظ فين؟', a: 'على حسابك إنت. محاضراتك وملخصاتك مش منشورة لحد، ومفيش حاجة بتظهر لطالب تاني.' },
    { q: 'بيشتغل من الموبايل؟', a: 'أيوه، الموقع بيشتغل من المتصفح على الموبايل واللاب، وفيه وضع ليلي.' },
    { q: 'لو المحاضرة طويلة أوي؟', a: 'بنقسّمها أجزاء وبنكملها لوحدنا في الخلفية. تقدر تقفل الصفحة وترجع، والشغل بيكمّل.' },
  ];

  ngOnInit(): void {
    // اللاندنج بتفتح على الوضع الغامق زي المرجع، بس لو الزائر اختار وضع قبل كده بنحترم اختياره.
    try { if (!localStorage.getItem('nb.mode')) this.prefs.setMode('dark'); } catch { /* متجر مقفول */ }
    if (this.api.me()) void this.router.navigate(['/الرئيسية']);
  }

  toggle(i: number): void { this.open.set(this.open() === i ? null : i); }
}


