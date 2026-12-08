import { Component, OnInit, inject, input, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Api } from '../api';
import { Logo } from '../logo';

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
  styles: [`:host{display:inline-flex;flex:none}svg{width:1.3rem;height:1.3rem}`],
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
  imports: [RouterLink, Logo, Ico],
  template: `
  <div class="land" dir="rtl">
    <header class="nav">
      <div class="wrap row-nav">
        <a class="brand" routerLink="/" aria-label="ذاكر معي"><nb-logo [size]="30" /><span>ذاكر معي</span></a>
        <nav class="links" aria-label="روابط الصفحة">
          <a href="#how">إزاي بتشتغل</a>
          <a href="#what">مش شات وخلاص</a>
          <a href="#faq">أسئلة</a>
        </nav>
        <div class="nav-cta">
          <a class="btn ghost small" id="have" routerLink="/login">عندي حساب</a>
          <a class="btn teal small" id="start" routerLink="/signup">ابدأ مجانًا</a>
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
            <a class="btn teal" routerLink="/signup">ابدأ مجانًا</a>
            <a class="btn ghost" href="#how">شوف إزاي بتشتغل</a>
          </div>
          <p class="trial"><nb-ico name="clock" /> التجربة ٣ أيام مجانًا، من غير كارت. تأكيد برقم الموبايل بس.</p>
        </div>

        <div class="hero-art" data-reveal aria-hidden="true">
          <div class="mock">
            <div class="mock-top"><span class="dots"><i></i><i></i><i></i></span><span class="mock-chip">محاضرة جديدة</span></div>
            <div class="wave">@for (h of wave; track $index) { <i [style.height.%]="h"></i> }</div>
            <div class="mock-rows">
              @for (r of mockRows; track r.n) {
                <div class="mock-row"><span class="num">{{ r.n }}</span><span class="lines"><i></i><i></i></span><span class="src">مصدرها {{ r.src }}</span></div>
              }
            </div>
            <div class="mock-foot"><span class="pill-soft">الملخص جاهز</span><span class="pill-soft">١٢ سؤال</span><span class="pill-soft">٨ بطاقات</span></div>
          </div>
          <div class="bubble">
            <b>«مش لاقي ده في محاضرتك»</b>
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
          <p class="eyebrow">الفرق</p>
          <h2>مش شات وخلاص.<br>شغل مذاكرة كامل.</h2>
        </header>
        <div class="grid6" data-reveal>
          @for (c of feats; track c.t) {
            <article class="fcard"><nb-ico [name]="c.i" /><h3>{{ c.t }}</h3><p>{{ c.d }}</p></article>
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
          <blockquote>«مش لاقي ده في محاضرتك.»</blockquote>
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
          <a class="btn teal big" routerLink="/signup">ابدأ مجانًا</a>
          <p class="trial small">٣ أيام مجانًا · تأكيد برقم الموبايل · مفيش كارت</p>
        </div>
        <footer class="foot">
          <div class="foot-brand"><nb-logo [size]="24" /><span>ذاكر معي · Zaker Ma'aya</span></div>
          <p class="foot-note">أداة مذاكرة بالذكاء الاصطناعي. مش دكتور ومش بديل عن المراجع. راجع المعلومة الطبية من مصدرك قبل ما تعتمد عليها.</p>
          <p class="foot-copy">© ٢٠٢٦ ذاكر معي</p>
        </footer>
      </div>
    </section>
  </div>`,
  styles: [`
    :host{display:block}
    .land{background:var(--paper);color:var(--ink);overflow-x:hidden}
    .wrap{width:100%;max-width:var(--wrap);margin:0 auto;padding:0 1rem}
    h1,h2,h3{margin:0}
    em{font-style:normal;color:var(--teal)}
    .eyebrow{font-size:var(--fs-1);font-weight:700;letter-spacing:.02em;color:var(--teal);margin:0 0 .5rem}
    .eyebrow.dark{color:#8E3A5D}

    /* الشريط العلوي */
    .nav{position:sticky;top:0;z-index:30;background:color-mix(in srgb,var(--paper) 88%,transparent);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
    .row-nav{display:flex;align-items:center;gap:.6rem;min-height:58px}
    .brand{display:inline-flex;align-items:center;gap:.45rem;font-weight:800;color:var(--ink);text-decoration:none;font-size:var(--fs-3)}
    .links{display:none;gap:1.1rem;margin-inline-start:1rem}
    .links a{color:var(--ink2);text-decoration:none;font-size:var(--fs-2);font-weight:600}
    .links a:hover{color:var(--teal)}
    .nav-cta{display:flex;gap:.4rem;margin-inline-start:auto}
    .nav-cta .btn{text-decoration:none}

    /* الهيرو */
    .hero{padding:1.6rem 0 2rem}
    .hero-grid{display:grid;gap:1.6rem}
    .hero-txt h1{font-size:clamp(1.9rem,7vw,3.1rem);line-height:1.18;letter-spacing:-.01em}
    .lead{margin:.8rem 0 0;font-size:1.02rem;line-height:1.8;color:var(--ink2);max-width:34rem}
    .cta{display:flex;flex-wrap:wrap;gap:.6rem;margin-top:1.1rem}
    .cta .btn{text-decoration:none}
    .trial{display:flex;align-items:center;gap:.4rem;margin:.85rem 0 0;font-size:var(--fs-2);color:var(--ink2)}
    .trial nb-ico{color:var(--teal)}
    .trial.small{font-size:var(--fs-1);justify-content:center}

    /* الكارت المرسوم (مش سكرين شوت) */
    .hero-art{position:relative;display:grid;place-items:center;padding:.4rem 0}
    .mock{width:100%;max-width:30rem;background:var(--card);border:1px solid var(--line);border-radius:calc(var(--r) + 6px);padding:1rem;box-shadow:0 18px 40px -24px rgba(42,27,36,.45);display:grid;gap:.8rem;animation:float 7s ease-in-out infinite}
    .mock-top{display:flex;align-items:center;justify-content:space-between}
    .dots{display:inline-flex;gap:.25rem}
    .dots i{width:.42rem;height:.42rem;border-radius:50%;background:var(--line)}
    .mock-chip{font-size:var(--fs-1);font-weight:700;color:var(--teal);background:color-mix(in srgb,var(--teal) 12%,transparent);border-radius:var(--r-pill);padding:.15rem .6rem}
    .wave{display:flex;align-items:center;gap:.18rem;height:3.2rem;padding:.2rem .1rem;border-radius:var(--r-sm);background:color-mix(in srgb,var(--teal) 7%,transparent)}
    .wave i{flex:1;background:color-mix(in srgb,var(--teal) 55%,transparent);border-radius:var(--r-pill);min-height:6%}
    .mock-rows{display:grid;gap:.45rem}
    .mock-row{display:flex;align-items:center;gap:.5rem;padding:.4rem .5rem;border:1px solid var(--line);border-radius:var(--r-sm)}
    .num{width:1.35rem;height:1.35rem;flex:none;display:grid;place-items:center;border-radius:50%;background:color-mix(in srgb,var(--teal) 12%,transparent);color:var(--teal2);font-size:var(--fs-1);font-weight:700}
    .lines{display:grid;gap:.28rem;flex:1}
    .lines i{display:block;height:.4rem;border-radius:var(--r-pill);background:color-mix(in srgb,var(--ink) 13%,transparent)}
    .lines i:last-child{width:62%}
    .src{font-size:var(--fs-1);color:var(--ink2);white-space:nowrap}
    .mock-foot{display:flex;gap:.35rem;flex-wrap:wrap}
    .pill-soft{font-size:var(--fs-1);color:var(--ink2);border:1px solid var(--line);border-radius:var(--r-pill);padding:.1rem .5rem}
    .bubble{position:relative;margin-top:-.6rem;justify-self:end;max-width:15rem;background:var(--teal);color:var(--btn-fg);border-radius:var(--r) var(--r) var(--r) 4px;padding:.6rem .8rem;display:grid;gap:.15rem;box-shadow:0 12px 26px -18px rgba(42,27,36,.6)}
    .bubble b{font-size:var(--fs-2)}
    .bubble span{font-size:var(--fs-1);opacity:.85}

    /* الشريط */
    .strip-sec{padding:0 0 1rem}
    .strip{display:grid;grid-template-columns:1fr 1fr;gap:.6rem;background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:.8rem}
    .strip-i{display:flex;align-items:center;gap:.45rem;font-size:var(--fs-2);font-weight:600;color:var(--ink2)}
    .strip-i nb-ico{color:var(--teal)}

    /* الأقسام */
    .sec{padding:2.4rem 0}
    .sec-head{display:grid;gap:.2rem;margin-bottom:1.2rem}
    .sec-head h2{font-size:clamp(1.5rem,5.5vw,2.2rem);line-height:1.25}
    .sec-sub{margin:.3rem 0 0;color:var(--ink2);font-size:var(--fs-2);max-width:36rem}

    .steps{display:grid;gap:.8rem}
    .step{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:1.1rem}
    .step-n{display:inline-grid;place-items:center;width:2rem;height:2rem;border-radius:50%;background:color-mix(in srgb,var(--teal) 14%,transparent);color:var(--teal2);font-weight:800;margin-bottom:.6rem}
    .step h3{font-size:var(--fs-3);margin-bottom:.35rem}
    .step p{margin:0;color:var(--ink2);font-size:var(--fs-2);line-height:1.75}

    .grid6{display:grid;gap:.8rem}
    .fcard{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:1rem}
    .fcard nb-ico{color:var(--teal);margin-bottom:.5rem}
    .fcard h3{font-size:var(--fs-3);margin-bottom:.3rem}
    .fcard p{margin:0;color:var(--ink2);font-size:var(--fs-2);line-height:1.7}
    .wide{display:flex;gap:.8rem;align-items:flex-start;margin-top:.8rem;background:color-mix(in srgb,var(--teal) 8%,var(--card));border:1px solid var(--line);border-radius:var(--r);padding:1rem}
    .wide nb-ico{color:var(--teal);margin-top:.15rem}
    .wide h3{font-size:var(--fs-3);margin-bottom:.3rem}
    .wide p{margin:0;color:var(--ink2);font-size:var(--fs-2);line-height:1.7}

    /* القسم الفاتح: نفس الكريمي في الوضعين، عشان يبان كفقرة منفصلة */
    .band{background:#FBF3EC;color:#2A1B24;padding:2.4rem 0;border-block:1px solid rgba(42,27,36,.1)}
    .band-grid{display:grid;gap:1.2rem}
    .band h2{font-size:clamp(1.5rem,5.5vw,2.1rem);line-height:1.28;color:#2A1B24}
    .band-p{margin:.7rem 0 0;color:#5A4450;font-size:var(--fs-2);line-height:1.85;max-width:34rem}
    .band-list{list-style:none;margin:1rem 0 0;padding:0;display:grid;gap:.45rem}
    .band-list li{display:flex;align-items:flex-start;gap:.45rem;font-size:var(--fs-2);color:#2A1B24}
    .band-list nb-ico{color:#8E3A5D;margin-top:.1rem}
    .quote{margin:0;background:#fff;border:1px solid rgba(42,27,36,.12);border-radius:var(--r);padding:1.1rem;box-shadow:var(--shadow)}
    .quote blockquote{margin:0;font-size:1.05rem;font-weight:700;line-height:1.6;color:#2A1B24}
    .quote figcaption{margin-top:.5rem;font-size:var(--fs-1);color:#6B5560;line-height:1.7}

    /* الكليات والأسئلة */
    .chips{display:flex;gap:.4rem;overflow-x:auto;padding-bottom:.3rem;scrollbar-width:none}
    .chips::-webkit-scrollbar{display:none}
    .chip{flex:none;border:1px solid var(--line);background:var(--card);color:var(--ink2);border-radius:var(--r-pill);padding:.4rem .8rem;font:inherit;font-size:var(--fs-2);font-weight:600;cursor:pointer;min-height:36px}
    .chip.on{background:var(--teal);border-color:var(--teal);color:var(--btn-fg)}
    .chip-note{margin:.7rem 0 0;font-size:var(--fs-2);color:var(--ink2);line-height:1.8;min-height:3.2rem}
    .faq-h{margin:1.8rem 0 .7rem;font-size:var(--fs-4)}
    .faq{display:grid;gap:.45rem}
    .faq-i{background:var(--card);border:1px solid var(--line);border-radius:var(--r);overflow:hidden}
    .faq-q{width:100%;display:flex;align-items:center;justify-content:space-between;gap:.6rem;background:none;border:0;font:inherit;font-size:var(--fs-2);font-weight:700;color:var(--ink);text-align:start;padding:.85rem .9rem;cursor:pointer;min-height:48px}
    .chev{flex:none;color:var(--ink2);transition:transform .25s ease}
    .faq-i.open .chev{transform:rotate(180deg)}
    .faq-a{display:grid;grid-template-rows:0fr;transition:grid-template-rows .28s ease}
    .faq-i.open .faq-a{grid-template-rows:1fr}
    .faq-a>div{overflow:hidden}
    .faq-a p{margin:0;padding:0 .9rem .9rem;color:var(--ink2);font-size:var(--fs-2);line-height:1.8}

    /* الختام */
    .end{padding:1.2rem 0 2rem}
    .cta-card{background:linear-gradient(160deg,color-mix(in srgb,var(--teal) 92%,#000) 0%,var(--teal) 60%,var(--teal2) 100%);color:var(--btn-fg);border-radius:calc(var(--r) + 6px);padding:1.6rem 1.1rem;text-align:center;display:grid;justify-items:center;gap:.5rem}
    .cta-card h2{font-size:clamp(1.5rem,6vw,2.1rem);color:var(--btn-fg)}
    .cta-card p{margin:0;opacity:.9;font-size:var(--fs-2)}
    .cta-card .btn{background:var(--paper);color:var(--teal2);margin-top:.5rem;text-decoration:none;font-weight:800}
    .cta-card .trial{color:var(--btn-fg);opacity:.85}
    .foot{display:grid;gap:.5rem;padding:1.4rem 0 0;text-align:center;justify-items:center}
    .foot-brand{display:inline-flex;align-items:center;gap:.4rem;font-weight:700;font-size:var(--fs-2)}
    .foot-note{margin:0;font-size:var(--fs-1);color:var(--ink2);line-height:1.8;max-width:36rem}
    .foot-copy{margin:0;font-size:var(--fs-1);color:var(--ink2)}

    /* الحركة: دخول هادي لكل قسم، وحركة الكارت في الهيرو. بتقف كلها لو المستخدم طالب تقليل الحركة. */
    @keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-7px)}}
    @keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
    [data-reveal]{animation:rise .62s cubic-bezier(.2,.7,.3,1) both}
    @media (prefers-reduced-motion:reduce){
      .mock{animation:none}
      [data-reveal]{animation:none}
      .faq-a{transition:none}
    }

    @media (min-width:640px){
      .strip{grid-template-columns:repeat(4,1fr)}
      .steps{grid-template-columns:repeat(3,1fr)}
      .grid6{grid-template-columns:1fr 1fr}
    }
    @media (min-width:900px){
      .links{display:flex}
      .hero{padding:3rem 0 3.4rem}
      .hero-grid{grid-template-columns:1.05fr .95fr;align-items:center;gap:2rem}
      .sec{padding:3.6rem 0}
      .band{padding:3.4rem 0}
      .band-grid{grid-template-columns:1.15fr .85fr;align-items:center;gap:2rem}
      .grid6{grid-template-columns:repeat(3,1fr)}
      .cta-card{padding:2.6rem 2rem}
      .chip-note{min-height:2.2rem}
    }
  `],
})
export class LandingPage implements OnInit {
  private api = inject(Api);
  private router = inject(Router);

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

  feats = [
    { i: 'book', t: 'ملخص بنقط', d: 'نقط مرتبة من محاضرتك، مش كلام عام يصلح لأي حد.' },
    { i: 'source', t: 'كل نقطة بمقطعها', d: 'تفتح المقطع اللي النقطة جت منه، فتتأكد بنفسك.' },
    { i: 'quiz', t: 'أسئلة من نصك', d: 'اختبر نفسك على اللي ذاكرته فعلًا، مش على منهج عام.' },
    { i: 'cards', t: 'بطاقات مراجعة', d: 'بطاقات بتتكرر على اللي محتاج مراجعة، مش على اللي إنت فاهمه.' },
    { i: 'honest', t: 'بيقف عند اللي يعرفه', d: 'لو المحاضرة ما غطّتش حاجة، بيقول «مش لاقي» بدل ما يخترع.' },
    { i: 'map', t: 'خريطة محتوى', d: 'تشوف الصورة الكبيرة: إيه الأساسي وإيه اللي بيتفرّع منه.' },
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
    if (this.api.me()) void this.router.navigate(['/الرئيسية']);
  }

  toggle(i: number): void { this.open.set(this.open() === i ? null : i); }
}
