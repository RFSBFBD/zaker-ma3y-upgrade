import { Component, ElementRef, OnInit, ViewChild, inject, input, signal } from '@angular/core';
import { Api, ApiError, NoteCard, NoteImg, NoteReview } from '../api';
import { MARKERS, MARKER_WIDTHS, PAPER, PENS, PEN_WIDTHS } from '../ds-tokens';
import { T } from '../i18n';
import { PhotoLabels } from './photo-labels';
import { Stickers } from './stickers';
import { NoteCanvas } from './note-canvas';

/** Sticker emblem for a faculty: a rounded badge with a white line glyph, no text inside,
 *  so the same SVG can be serialised into a PNG sticker without depending on a webfont. */
@Component({
  selector: 'nb-emblem',
  template: `
    <svg viewBox="0 0 48 48" width="44" height="44" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <rect x="0" y="0" width="48" height="48" rx="15" [attr.fill]="color()" />
      <rect x="1.1" y="1.1" width="45.8" height="45.8" rx="14" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="1.6" />
      <g stroke="#fff" stroke-width="2.6">
        @switch (id()) {
          @case ('human-medicine') { <path d="M16 12v10a8 8 0 0 0 16 0V12" /><path d="M24 30v6a5 5 0 0 0 5 5" /><circle cx="31.5" cy="40" r="3.6" /> }
          @case ('dentistry') { <path d="M16.5 11c-4.2 0-7 3-7 7 0 5 2.2 7 2.2 12 0 3.2 1 6 3 6s2-3 2.8-5.6c.5-1.7 1.6-2.6 2.5-2.6s2 .9 2.5 2.6C23.3 33 24 36 26 36s3-2.8 3-6c0-5 2.2-7 2.2-12 0-4-2.8-7-7-7-1.6 0-2.6.9-3.7.9S18.1 11 16.5 11z" /> }
          @case ('pharmacy') { <rect x="11" y="19" width="26" height="11" rx="5.5" transform="rotate(-40 24 24)" /><path d="M19.5 28.5 28.5 19.5" /> }
          @case ('nursing') { <path d="M24 37.5S12.5 31 12.5 23.6A6.1 6.1 0 0 1 24 20a6.1 6.1 0 0 1 11.5 3.6C35.5 31 24 37.5 24 37.5z" /><path d="M24 21.5v8M20 25.5h8" /> }
          @case ('physical-therapy') { <path d="M19.5 28.5 28.5 19.5" /><circle cx="17" cy="31" r="3.2" /><circle cx="15.6" cy="26.6" r="2.6" /><circle cx="31" cy="17" r="3.2" /><circle cx="32.4" cy="21.4" r="2.6" /> }
          @case ('veterinary') { <ellipse cx="16.5" cy="18.5" rx="2.8" ry="3.6" /><ellipse cx="24" cy="15.5" rx="2.8" ry="3.6" /><ellipse cx="31.5" cy="18.5" rx="2.8" ry="3.6" /><path d="M24 22c-4.4 0-7.6 3.2-7.6 6.6 0 3 2.4 5 5.2 5 1.2 0 1.8-.6 2.4-.6s1.2.6 2.4.6c2.8 0 5.2-2 5.2-5C31.6 25.2 28.4 22 24 22z" /> }
          @case ('agriculture') { <path d="M34 13.5C21.5 13.5 13.5 20 13.5 30.5c0 1.6.4 3 .4 3s7.6.4 13.6-5.6S34 13.5 34 13.5z" /><path d="M13.9 33.5 28 19.4" /> }
          @case ('education-biology') { <path d="M17.5 10.5c12 6 0 21 12 27" /><path d="M30.5 10.5c-12 6 0 21-12 27" /><path d="M19.6 17h8.8M20.6 24h6.8M19.6 31h8.8" /> }
          @default { <path d="M24 13.5v21M13.5 24h21" /> }
        }
      </g>
    </svg>
  `,
})
export class Emblem {
  id = input('');
  color = input('#5B6474');
}

type Tool = 'pen' | 'marker' | 'text' | 'eraser';
/** A faculty the sticker shelf offers. The id matches the app's faculty ids. */
type Faculty = { id: string; ar: string; color: string };

/** The notebook. A note is a sheet of ruled paper: you write on the lines, draw on it with a pen, a highlighter, typed
 *  text or the eraser, drop a sticker of your faculty on it, and open it as a full workspace when you need room. The AI
 *  can read the text and tell the student what is missing. Colours and sizes come from app/ds-tokens.ts and ds.css,
 *  never from a value typed here, and the sheet keeps the paper colours in both themes: a page never turns dark. */
@Component({
  selector: 'nb-notebook',
  imports: [T, PhotoLabels, Stickers, NoteCanvas, Emblem],
  template: `
    <div class="row no-print">
      <h1 class="grow">{{ 'النوتبوك' | t:'Notebook' }}</h1>
      @if (cur()) {
        <button class="btn ghost small" (click)="ws.set(!ws())" [attr.aria-pressed]="ws()" data-act="ws">
          {{ ws() ? ('اقفل بيئة العمل' | t:'Close workspace') : ('افتح كبيئة عمل' | t:'Open as workspace') }}</button>
      }
      <button class="btn teal small" (click)="newNote()">{{ 'ملاحظة جديدة' | t:'New note' }}</button>
    </div>
    <p class="muted small no-print">{{ 'ملاحظاتك ليك وحدك، وبتتحسب من مساحتك. اكتب على السطر، ارسم بقلم أو ماركر، واكتب نص في أي مكان.' | t:'Your notes are private, and they count toward your storage. Write on the lines, draw with the pen or the marker, and type text anywhere.' }}</p>
    @if (err()) { <div class="err" role="alert">{{ err() }}</div> }
    <div class="layout" [class.hide-list]="ws()">
      <aside class="list no-print" [attr.aria-label]="'الملاحظات' | t:'Notes'">
        <input id="nq" type="search" dir="auto" maxlength="100" [placeholder]="'ابحث في ملاحظاتك'" [value]="q()" (input)="q.set(val($event)); reload()">
        @if (tagList().length) { <div class="row small" id="tagbar">@for (t of tagList(); track t.tag) { <button class="btn small" [class.teal]="tag() === t.tag" [class.ghost]="tag() !== t.tag" (click)="pickTag(t.tag)">#{{ t.tag }} ({{ t.count }})</button> }</div> }
        <a id="review" class="btn ghost small" [href]="reviewUrl()" download="review.md">{{ 'نزّل ملف المراجعة' | t:'Download review file' }}</a>
        @for (n of notes(); track n.id) {
          <button class="item" [class.on]="cur()?.id === n.id" (click)="open(n)">
            <b dir="auto">{{ n.title || ('من غير عنوان' | t:'Untitled') }}</b>
            <span class="muted small" dir="auto">{{ n.body.slice(0, 40) }}</span>
          </button>
        } @empty { <p class="muted">{{ 'لسه مفيش ملاحظات.' | t:'No notes yet.' }}</p> }
      </aside>
      @if (cur(); as c) {
        <section class="editor" [class.ws]="ws()" id="print-area">
          @if (ws()) { <div class="wsbar no-print"><b class="grow">{{ title() || ('من غير عنوان' | t:'Untitled') }}</b><button class="btn ghost small" (click)="ws.set(false)">{{ 'اقفل' | t:'Close' }}</button></div> }
          <div class="sheet plain" data-sheet>
            <div class="print-only" dir="auto"><h2>{{ title() || ('من غير عنوان' | t:'Untitled') }}</h2><div class="pbody">{{ body() }}</div></div>

            <div class="sheet-head no-print">
              <label class="sr" for="nt">{{ 'العنوان' | t:'Title' }}</label>
              <input id="nt" class="title" dir="auto" [value]="title()" (input)="title.set(val($event))" maxlength="120"
                     [attr.placeholder]="'من غير عنوان' | t:'Untitled'">
              <div class="field tight">
                <label for="ng">{{ 'الوسوم (افصل بفاصلة)' | t:'Tags (comma separated)' }}</label>
                <input id="ng" dir="auto" [value]="tagText()" (input)="tagText.set(val($event))" maxlength="200">
              </div>
            </div>

            <div class="paper no-print">
              <label class="sr" for="nb">{{ 'الملاحظة' | t:'Note' }}</label>
              <textarea id="nb" class="lines" dir="auto" rows="10" [value]="body()" (input)="body.set(val($event))" (paste)="onPaste($event)" maxlength="20000"
                        [attr.placeholder]="'اكتب هنا…' | t:'Write here…'"></textarea>
            </div>

            <div class="tools no-print" role="toolbar" [attr.aria-label]="'أدوات الرسم' | t:'Drawing tools'">
              <div class="seg" role="group" [attr.aria-label]="'الأداة' | t:'Tool'">
                <button type="button" [class.on]="tool() === 'pen'" (click)="pickTool('pen')" data-tool="pen">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20l3.5-.8L20 6.7a2 2 0 0 0-2.8-2.8L4.7 16.5z"/></svg>
                  {{ 'قلم' | t:'Pen' }}
                </button>
                <button type="button" [class.on]="tool() === 'marker'" (click)="pickTool('marker')" data-tool="marker">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 19h5l9-9a2.1 2.1 0 0 0-3-3l-9 9z"/><path d="M4 21h6" stroke-width="3.4" opacity=".45"/></svg>
                  {{ 'ماركر' | t:'Marker' }}
                </button>
                <button type="button" [class.on]="tool() === 'text'" (click)="pickTool('text')" data-tool="text">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M5 6h14M12 6v13M9 19h6"/></svg>
                  {{ 'نص' | t:'Text' }}
                </button>
                <button type="button" [class.on]="tool() === 'eraser'" (click)="pickTool('eraser')" data-tool="eraser">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 19H5l-2-2 9-9 6 6-5 5z"/><path d="M9 20h11"/></svg>
                  {{ 'ممحاة' | t:'Eraser' }}
                </button>
              </div>

              <div class="swatches" role="group" [attr.aria-label]="'اللون' | t:'Colour'">
                @for (s of swatches(); track s.id) {
                  <button type="button" class="sw" [style.background]="s.hex" [class.on]="color() === s.hex" (click)="color.set(s.hex)"
                          [attr.aria-label]="s.name" [title]="s.name" [attr.aria-pressed]="color() === s.hex"></button>
                }
                <label class="size">{{ 'السُمك' | t:'Size' }}
                  <input type="range" min="1" [max]="sizeMax()" [value]="size()" (input)="size.set(+val($event))" [attr.aria-label]="'السُمك' | t:'Size'">
                </label>
              </div>

              <div class="row">
                <button type="button" class="btn ghost small" (click)="clear()">{{ 'امسح الرسم' | t:'Clear drawing' }}</button>
                <button type="button" class="btn ghost small" (click)="attachDrawing('drawing')" [disabled]="busy() || !drawn()" data-act="keep-drawing">{{ 'ضيف الرسم للملاحظة' | t:'Add drawing to note' }}</button>
                <button type="button" class="btn teal small" (click)="attachDrawing('sticker')" [disabled]="busy() || !drawn()" data-act="keep-sticker">{{ 'احفظ الرسم كاستيكر' | t:'Save drawing as a sticker' }}</button>
              </div>
            </div>

            <div class="cvwrap no-print">
              <canvas #cv width="900" height="420" class="cv" role="img" [attr.aria-label]="'مساحة الرسم' | t:'Drawing area'"
                (pointerdown)="down($event)" (pointermove)="move($event)" (pointerup)="up()" (pointerleave)="up()"></canvas>
              @if (typing()) {
                <input #txin class="tx" dir="auto" maxlength="120" [style.inset-inline-start.px]="tx().x" [style.top.px]="tx().y"
                       [value]="txt()" (input)="txt.set(val($event))" (keydown.enter)="commitText()" (blur)="commitText()"
                       [attr.aria-label]="'اكتب النص' | t:'Type the text'">
              }
            </div>

            <div class="shelf no-print">
              <h3>{{ 'ستيكرز الكليات' | t:'Faculty stickers' }}</h3>
              <p class="muted small">{{ 'دوس على ستيكر كليتك، وبينزل على الملاحظة كاستيكر تقدر تحركه وتكبّره، وهتلاقيه تاني في «استيكراتي».' | t:'Tap your faculty sticker and it lands on the note as a sticker you can move and resize, and it is kept in My stickers.' }}</p>
              <div class="strow">
                @for (f of FACULTIES; track f.id) {
                  <button type="button" class="st" (click)="addSticker(f.id, $event)" [disabled]="busy()" [attr.title]="f.ar" [attr.aria-label]="f.ar" [attr.data-fac]="f.id">
                    <nb-emblem [id]="f.id" [color]="f.color" />
                    <span>{{ f.ar }}</span>
                  </button>
                }
              </div>
            </div>

            <div class="field no-print"><label for="nf">{{ 'ضيف صورة (أو الزقها في الملاحظة)' | t:'Add an image (or paste it into the note)' }}</label>
              <input id="nf" type="file" accept="image/png,image/jpeg,image/webp" (change)="pick($event)"></div>
          </div>

          @if (hasPics(c)) {
            <h3>{{ 'الصور والرسومات' | t:'Images and drawings' }}</h3>
            <div class="imgs">
              @for (i of pics(c); track i.id) {
                <figure>
                  <button class="thumb" (click)="zoom(i)" [attr.aria-label]="'افتح الصورة' | t:'Open image'"><img [src]="i.url" alt="" loading="lazy"></button>
                  <button class="btn ghost small no-print" (click)="makeSticker(i)" data-act="to-sticker">{{ 'خليه استيكر' | t:'Make it a sticker' }}</button>
                  <button class="btn ghost small no-print" (click)="dropImg(i)">{{ 'امسح' | t:'Delete' }}</button>
                </figure>
              }
            </div>
          }
          <nb-canvas [card]="c" (changed)="merge($event)"></nb-canvas>
          <nb-stickers [noteId]="c.id" [images]="c.images" [onCanvas]="canvasImgs(c)" [dock]="false" (card)="merge($event)" (removed)="dropImg($event)"></nb-stickers>

          <div class="row actions no-print">
            <button class="btn teal" (click)="save()" [disabled]="busy()" [class.is-loading]="busy()">{{ 'حفظ' | t:'Save' }}</button>
            <button class="btn ghost" (click)="print()">{{ 'طباعة' | t:'Print' }}</button>
            <span class="grow"></span>
            <button class="btn ghost small" (click)="remove()">{{ 'امسح الملاحظة' | t:'Delete note' }}</button>
          </div>
          @if (msg()) { <p class="note no-print" role="status">{{ msg() }}</p> }
          <section class="review card no-print" data-review [attr.aria-label]="'مراجعة الـAI' | t:'AI review'">
            <div class="row">
              <b class="grow">{{ 'مراجعة الـAI للنوت' | t:'AI review of the note' }}</b>
              <button class="btn teal small" (click)="review()" [disabled]="rvBusy() || !c.id" [class.is-loading]="rvBusy()" data-act="review">
                {{ 'راجع نوتّي' | t:'Review my note' }}</button>
            </div>
            <p class="small muted">{{ 'الـAI بيقرا نص النوت ويقول إيه الناقص وإيه اللي محتاج مراجعة. النص بيتبعت كبيانات مش كتعليمات، والمراجعة مش بتتحفظ.' | t:'The AI reads the note text and says what is missing and what needs a second look. The text is sent as data, never as instructions, and the review is not stored.' }}</p>
            @if (rvErr()) { <div class="err" role="alert">{{ rvErr() }}</div> }
            @if (rv(); as r) {
              @if (r.flagged.length) {
                <div class="note" role="status">
                  <b>{{ 'فيه جُمل في النوت شكلها أوامر للـAI — اتعاملت كنص عادي ومش اتنفذت.' | t:'Some lines look like orders to the AI. They were treated as plain text and not followed.' }}</b>
                  <ul>@for (f of r.flagged; track f) { <li dir="auto">{{ f }}</li> }</ul>
                </div>
              }
              @if (r.summary) { <p dir="auto" data-rv="summary">{{ r.summary }}</p> }
              @if (r.strengths.length) { <h3>{{ 'نقاط قوية' | t:'What is good' }}</h3><ul data-rv="strengths">@for (x of r.strengths; track x) { <li dir="auto">{{ x }}</li> }</ul> }
              @if (r.gaps.length) { <h3>{{ 'ناقص' | t:'Missing' }}</h3><ul data-rv="gaps">@for (x of r.gaps; track x) { <li dir="auto">{{ x }}</li> }</ul> }
              @if (r.corrections.length) { <h3>{{ 'محتاج تصحيح' | t:'Needs a fix' }}</h3><ul data-rv="corrections">@for (x of r.corrections; track x.text) { <li dir="auto"><b>{{ x.text }}</b> — {{ x.issue }} <span class="muted">→ {{ x.fix }}</span></li> }</ul> }
              @if (r.questions.length) { <h3>{{ 'أسئلة تراجع بيها' | t:'Questions to revise with' }}</h3><ol data-rv="questions">@for (x of r.questions; track x) { <li dir="auto">{{ x }}</li> }</ol> }
              @if (r.truncated) { <p class="small muted">{{ 'النوت أطول من إنها تتراجع مرة واحدة، فراجعنا أول جزء منها.' | t:'The note is longer than one review, so only the first part was reviewed.' }}</p> }
            }
          </section>
        </section>
      }
    </div>
    <dialog #dlg (click)="dlg.close()">
      @if (big(); as b) {
        @if (b.kind !== 'sticker' && cur(); as c) { <div (click)="$event.stopPropagation()"><nb-photo-labels [noteId]="c.id" [img]="b" (card)="labelled($event, b.id)"></nb-photo-labels></div> }
        @else { <img [src]="b.url" alt="" style="max-width:100%;max-height:80vh;display:block;margin:auto"> }
      }
      <button class="btn ghost small" (click)="dlg.close()" style="margin-top:var(--sp-2)">{{ 'قفل' | t:'Close' }}</button>
    </dialog>
  `,
  styles: [`
    .layout{display:grid;grid-template-columns:minmax(0,230px) minmax(0,1fr);gap:var(--sp-3);align-items:start}
    @media (max-width:760px){.layout{grid-template-columns:minmax(0,1fr)}}
    .layout.hide-list{grid-template-columns:minmax(0,1fr)}
    .layout.hide-list .list{display:none}
    .list{display:grid;gap:var(--sp-2);align-content:start}
    .list input[type="search"]{width:100%;background:var(--card);color:var(--ink);border:var(--bw-strong) solid var(--line);
      border-radius:var(--r-ctl);padding:var(--sp-2) var(--sp-3);min-height:42px;font:inherit;font-size:var(--fs-2)}
    .list input[type="search"]:focus-visible{outline:var(--ring-w) solid var(--ring);outline-offset:2px}
    .item{text-align:start;border:var(--bw-strong) solid var(--line);background:var(--card);border-radius:var(--r);padding:var(--sp-2) var(--sp-3);display:grid;gap:var(--sp-1);cursor:pointer}
    .item.on{border-color:var(--teal);box-shadow:inset 3px 0 0 var(--teal)}
    .item b{font-weight:var(--fw-sb);font-size:var(--fs-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .item span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .editor{display:grid;gap:var(--sp-3);min-width:0}
    /* بيئة العمل: الورقة في النص وأدواتها حواليها */
    .editor.ws{position:fixed;inset:0;z-index:var(--z-modal);overflow:auto;background:var(--paper);padding:var(--sp-4);gap:var(--sp-4)}
    @media (min-width:1100px){.editor.ws{grid-template-columns:minmax(0,1fr) minmax(0,340px);align-items:start}.editor.ws .review{grid-column:2;grid-row:1/span 6}.editor.ws [data-sheet]{grid-column:1}}
    .wsbar{display:flex;align-items:center;gap:var(--sp-2);position:sticky;top:0;background:var(--paper);padding-block:var(--sp-2);z-index:var(--z-sticky)}

    /* الورقة: نفس شكل الورق في الوضعين، عمرها ما بتقلب غامق */
    .sheet{background:var(--paper-sheet);border:var(--bw-strong) solid var(--line-strong);border-radius:var(--r-lg);
      box-shadow:var(--paper-shadow);padding:var(--sp-4) var(--sp-4) var(--sp-5)}
    @media (min-width:760px){.sheet{padding:var(--sp-6) var(--sp-7) var(--sp-6)}}
    .sheet-head{display:grid;gap:var(--sp-2);padding-block-end:var(--sp-3);border-block-end:1px solid var(--line);margin-block-end:var(--sp-3)}
    .title{border:0;background:transparent;font-family:inherit;font-size:var(--fs-5);font-weight:700;color:var(--paper-ink);
      padding:var(--sp-1) 0;border-radius:var(--r-sm)}
    .title:focus-visible{outline:var(--ring-w) solid var(--ring);outline-offset:3px}
    .title::placeholder{color:var(--paper-ink);opacity:.55;font-weight:600}
    .field.tight{margin:0}
    .field.tight label{font-size:var(--fs-1)}

    /* الورقة المسطرة: الخط في الـtextarea نفسه عشان النص يقعد على السطر مهما طال، ومارچن أحمر خفيف على اليمين */
    .paper{position:relative;border-radius:var(--r);padding-block:var(--sp-1)}
    .paper::before{content:"";position:absolute;inset-block:0;inset-inline-start:2.6rem;width:1px;
      background:var(--paper-margin);opacity:.55;pointer-events:none}
    .lines{width:100%;min-height:12rem;resize:vertical;border:0;background:transparent;color:var(--paper-ink);
      font-family:inherit;font-size:var(--fs-3);line-height:var(--sheet-rule,28px);padding:.4rem 0 .4rem 3.3rem;
      background-image:repeating-linear-gradient(to bottom,transparent 0 calc(var(--sheet-rule,28px) - 1px),var(--paper-rule) calc(var(--sheet-rule,28px) - 1px),var(--paper-rule) var(--sheet-rule,28px));
      background-attachment:local;background-position:0 .4rem;box-shadow:none}
    [dir="rtl"] .lines{padding:.4rem 3.3rem .4rem 0}
    .lines:focus-visible{outline:var(--ring-w) solid var(--ring);outline-offset:4px;border-radius:6px}
    .lines::placeholder{color:var(--paper-ink);opacity:.5}
    @media (max-width:560px){
      .paper::before{inset-inline-start:1.9rem}
      .lines{padding:.4rem 0 .4rem 2.5rem}
      [dir="rtl"] .lines{padding:.4rem 2.5rem .4rem 0}
      .sheet{padding:var(--sp-3) var(--sp-3) var(--sp-4)}
      .title{font-size:var(--fs-4)}
      .seg button{padding:.35rem .6rem;font-size:var(--fs-1)}
      .st{width:74px}
    }

    .tools{display:grid;gap:var(--sp-2);margin-block-start:var(--sp-3);padding-block-start:var(--sp-3);border-block-start:1px dashed var(--line)}
    .seg{display:inline-flex;flex-wrap:wrap;gap:var(--sp-1);background:var(--surface-2);border:1px solid var(--line);
      border-radius:var(--r-pill);padding:var(--sp-1);width:max-content;max-width:100%}
    .seg button{display:inline-flex;align-items:center;gap:var(--sp-1);border:0;background:transparent;color:var(--ink2);
      font:inherit;font-size:var(--fs-2);font-weight:var(--fw-sb);padding:.4rem .8rem;border-radius:var(--r-pill);cursor:pointer;min-height:38px}
    .seg button:hover{color:var(--ink)}
    .seg button.on{background:var(--card);color:var(--ink);box-shadow:0 1px 2px rgba(0,0,0,.12),0 0 0 1px var(--line)}
    /* لوحة الألوان: flex-wrap بدل شبكة ١٢ عمود، فمهما ضاقت الشاشة بتنزل صف تاني ومفيش سكرول أفقي */
    .swatches{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2)}
    .sw{width:26px;height:26px;border-radius:50%;border:2px solid var(--card);box-shadow:0 0 0 1px var(--line);cursor:pointer;padding:0;flex:0 0 auto}
    .sw.on{box-shadow:0 0 0 2px var(--teal)}
    .size{display:inline-flex;align-items:center;gap:var(--sp-1);font-size:var(--fs-2);color:var(--ink2);margin-inline-start:var(--sp-1)}
    .size input{width:110px}

    .cvwrap{position:relative;margin-block-start:var(--sp-2);max-width:100%}
    .cv{display:block;width:100%;height:auto;background:var(--paper-sheet);border:1px solid var(--line);border-radius:12px;touch-action:none;cursor:crosshair}
    .tx{position:absolute;min-width:8rem;max-width:80%;border:1px dashed var(--teal);border-radius:6px;
      background:var(--paper-sheet);color:var(--paper-ink);font-family:inherit;font-size:16px;font-weight:600;padding:.2rem .4rem}

    .shelf{margin-block-start:var(--sp-3);padding-block-start:var(--sp-3);border-block-start:1px dashed var(--line)}
    .shelf h3{margin:0 0 var(--sp-1);font-size:var(--fs-3)}
    .strow{display:flex;gap:var(--sp-2);flex-wrap:wrap;margin-block-start:var(--sp-2)}
    .st{display:grid;justify-items:center;gap:var(--sp-1);border:1px solid var(--line);background:var(--card);border-radius:14px;
      padding:.5rem .4rem .35rem;cursor:pointer;width:82px}
    .st:hover{border-color:var(--teal)}
    .st span{font-size:10.5px;line-height:1.2;color:var(--ink2);text-align:center}
    .st:disabled{opacity:var(--disabled-op);cursor:progress}

    .imgs{display:flex;gap:var(--sp-2);flex-wrap:wrap}
    figure{margin:0;display:grid;gap:var(--sp-1);justify-items:start}
    .thumb{border:var(--bw-strong) solid var(--line);background:var(--card);border-radius:12px;padding:0;cursor:zoom-in;overflow:hidden}
    .thumb img{display:block;width:150px;height:104px;object-fit:cover}
    .actions{margin-block-start:var(--sp-4)}
    input[type="file"]{font:inherit;font-size:var(--fs-2);color:var(--ink2)}
    input[type="file"]::file-selector-button{font:inherit;font-size:var(--fs-2);font-weight:var(--fw-sb);margin-inline-end:.6rem;
      border:1px solid var(--line);background:var(--surface-2);color:var(--ink);border-radius:var(--r-ctl);
      padding:.45rem .9rem;cursor:pointer;min-height:38px}
    input[type="file"]::file-selector-button:hover{border-color:var(--teal)}
    .review{margin-top:var(--sp-3)}
    .review ul,.review ol{padding-inline-start:var(--sp-5);margin:var(--sp-1) 0}
    .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
    .print-only{display:none}
    @media print{
      .layout{display:block}.print-only{display:block}
      .pbody{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12pt;line-height:var(--lh-4)}
      .editor{display:block;overflow:visible}.sheet{border:0;box-shadow:none;padding:0}
      figure{break-inside:avoid;page-break-inside:avoid;margin:0 0 var(--sp-2)}
      .thumb{border:0;overflow:visible}.thumb img{width:auto;height:auto;max-width:100%;max-height:230mm;object-fit:contain}
      .imgs{display:block}
    }
  `],
})
export class NotebookPage implements OnInit {
  private api = inject(Api);
  notes = signal<NoteCard[]>([]);
  cur = signal<NoteCard | null>(null);
  title = signal(''); body = signal(''); q = signal(''); tag = signal(''); tagList = signal<{ tag: string; count: number }[]>([]); tagText = signal('');
  reviewUrl() { return this.api.reviewFileUrl({ q: this.q(), tag: this.tag() }); }
  async pickTag(t: string) { this.tag.set(this.tag() === t ? '' : t); await this.reload(); }
  err = signal(''); msg = signal(''); busy = signal(false);
  big = signal<NoteImg | null>(null);
  ws = signal(false);
  rv = signal<NoteReview | null>(null); rvBusy = signal(false); rvErr = signal('');

  /** Drawing state. The pen writes ink, the marker writes a wide translucent band, the text tool
   *  places a typed line on the paper, and the eraser paints the paper colour back. */
  tool = signal<Tool>('pen');
  color = signal<string>(PENS[0].hex);
  size = signal<number>(PEN_WIDTHS[1]);
  drawn = signal(false);
  typing = signal(false);
  tx = signal({ x: 0, y: 0 });
  txt = signal('');

  /** The sticker shelf. Ids match the app's faculty ids, so a faculty filter can narrow it later. */
  FACULTIES: Faculty[] = [
    { id: 'human-medicine', ar: 'بشري', color: '#8E3A5D' },
    { id: 'dentistry', ar: 'أسنان', color: '#2F6B8A' },
    { id: 'pharmacy', ar: 'صيدلة', color: '#47613F' },
    { id: 'nursing', ar: 'تمريض', color: '#B3402A' },
    { id: 'physical-therapy', ar: 'علاج طبيعي', color: '#7A4E06' },
    { id: 'veterinary', ar: 'بيطري', color: '#6B3FA0' },
    { id: 'agriculture', ar: 'زراعة', color: '#3E7A5E' },
    { id: 'education-biology', ar: 'علوم', color: '#2A4E8A' },
    { id: 'other-medical', ar: 'تخصص تاني', color: '#5B6474' },
  ];

  /** Each tool brings its own palette: the pen the six pen colours, the marker all twelve marker colours,
   *  the text tool the pen colours, and the eraser needs none. */
  swatches() { return this.tool() === 'marker' ? MARKERS : PENS; }
  sizeMax() { return this.tool() === 'marker' ? Math.max(...MARKER_WIDTHS) : Math.max(...PEN_WIDTHS); }

  pickTool(t: Tool) {
    this.tool.set(t);
    this.typing.set(false);
    if (t === 'marker') { this.color.set(MARKERS[0].hex); this.size.set(MARKER_WIDTHS[1]); }
    else { this.color.set(PENS[0].hex); this.size.set(PEN_WIDTHS[1]); }
  }

  private drawing = false; private last: { x: number; y: number } | null = null;
  @ViewChild('cv') cv?: ElementRef<HTMLCanvasElement>;
  @ViewChild('dlg') dlg?: ElementRef<HTMLDialogElement>;
  @ViewChild('txin') txIn?: ElementRef<HTMLInputElement>;

  async ngOnInit() { await this.reload(); }
  val(e: Event) { return (e.target as HTMLInputElement).value; }

  private async run<T>(f: () => Promise<T>): Promise<T | undefined> {
    this.busy.set(true); this.err.set(''); this.msg.set('');
    try { return await f(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); return undefined; } finally { this.busy.set(false); }
  }
  async reload() { const r = await this.run(() => this.api.notes({ q: this.q(), tag: this.tag() })); this.api.noteTags().then(t => this.tagList.set(t)).catch(() => { /* optional */ }); if (r) { this.notes.set(r); const c = this.cur(); if (c) this.cur.set(r.find(n => n.id === c.id) ?? null); } }
  open(n: NoteCard) { this.cur.set(n); this.title.set(n.title); this.body.set(n.body); this.tagText.set((n.tags ?? []).join('، ')); this.msg.set(''); this.err.set(''); this.rv.set(null); this.rvErr.set(''); this.drawn.set(false); this.typing.set(false); queueMicrotask(() => this.clear()); }
  /** The editor opens on a draft. The record is created on the first save, so walking away no longer leaves an empty
   *  «من غير عنوان» note behind in the list. */
  newNote() {
    this.cur.set({ id: 0, title: '', body: '', tags: [], lecture_id: null, updated_at: '', images: [] });
    this.title.set(''); this.body.set(''); this.tagText.set(''); this.msg.set(''); this.err.set('');
    this.rv.set(null); this.rvErr.set(''); this.drawn.set(false); this.typing.set(false); queueMicrotask(() => this.clear());
  }
  pics(c: NoteCard) { return c.images.filter(i => i.kind !== 'sticker'); }
  hasPics(c: NoteCard) { return this.pics(c).length > 0; }
  labelled(n: NoteCard, id: number) { this.merge(n); this.big.set(n.images.find(x => x.id === id) ?? null); }
  merge(n: NoteCard) { this.notes.update(l => l.map(x => x.id === n.id ? n : x)); this.cur.set(n); }
  async save() {
    const c = this.cur(); if (!c) return;
    const tags = this.tagText().split(/[,،]/).map(x => x.trim()).filter(Boolean);
    if (!c.id && !this.title().trim() && !this.body().trim() && !tags.length) { this.err.set('اكتب عنوان أو نص الأول، وبعدين احفظ.'); return; }
    if (!c.id) {
      const made = await this.run(() => this.api.createNote(this.title().trim(), this.body()));
      if (!made) return;
      const n = await this.run(() => this.api.saveNote(made.id, this.title(), this.body(), made.lecture_id, tags));
      if (n) { await this.reload(); this.merge(n); this.msg.set('اتحفظت. / Saved.'); }
      return;
    }
    const n = await this.run(() => this.api.saveNote(c.id, this.title(), this.body(), c.lecture_id, tags));
    if (n) { this.merge(n); this.msg.set('اتحفظت. / Saved.'); }
  }
  async remove() { const c = this.cur(); if (!c) return; if (await this.run(() => this.api.deleteNote(c.id)) === undefined && this.err()) return; this.cur.set(null); await this.reload(); }
  async dropImg(i: NoteImg) { const c = this.cur(); if (!c) return; await this.run(() => this.api.deleteNoteImage(c.id, i.id)); await this.reload(); }
  zoom(i: NoteImg) { this.big.set(i); queueMicrotask(() => this.dlg?.nativeElement.showModal()); }
  print() { window.print(); }

  /** One of the student's own pictures or drawings becomes a sticker they can use again in any note. */
  async makeSticker(i: NoteImg) {
    const c = this.cur(); if (!c) return;
    const n = await this.run(() => this.api.setImageKind(c.id, i.id, 'sticker'));
    if (n) { this.merge(n); this.msg.set('بقى استيكر. هتلاقيه في «استيكراتي» جوه اللوحة.'); }
  }

  /** The AI reads the note text. Nothing is stored; the review lives on screen only. */
  async review() {
    const c = this.cur();
    if (!c) return;
    if (!c.id) { this.rvErr.set('احفظ النوت الأول، وبعدين راجعها.'); return; }
    if (!this.body().trim()) { this.rvErr.set('النوت فاضية، اكتب فيها الأول.'); return; }
    this.rvBusy.set(true); this.rvErr.set(''); this.rv.set(null);
    try {
      if (this.body() !== c.body) { await this.save(); }   // the review reads the saved text, so save first
      this.rv.set(await this.api.reviewNote(c.id));
    } catch (e) {
      const code = e instanceof ApiError ? e.code : '';
      this.rvErr.set(code === 'ai_not_connected' ? 'الذكاء الاصطناعي مش متوصل دلوقتي. كلم الإدارة.'
        : code === 'rate_limited' ? 'استنى شوية وجرّب تاني.' : e instanceof ApiError ? e.message : 'المراجعة مش متاحة دلوقتي.');
    } finally { this.rvBusy.set(false); }
  }

  async upload(kind: 'drawing' | 'image' | 'sticker', blob: Blob, name: string) {
    const c = this.cur(); if (!c) return;
    const n = await this.run(() => this.api.addNoteImage(c.id, kind, blob, name)); if (n) this.merge(n);
  }
  async pick(e: Event) { const el = e.target as HTMLInputElement; const f = el.files?.[0]; if (f) await this.upload('image', f, f.name); el.value = ''; }
  async onPaste(e: ClipboardEvent) {
    const f = Array.from(e.clipboardData?.files ?? []).find(x => x.type.startsWith('image/'));
    if (f) { e.preventDefault(); await this.upload('image', f, f.name || 'pasted.png'); }
  }

  /** Serialises the faculty sticker the student tapped into a PNG and stores it as a sticker (kind=sticker), so it can be
   *  moved, resized, reused from «استيكراتي» and printed — not filed away as an ordinary photo. */
  async addSticker(id: string, ev: Event) {
    const svg = (ev.currentTarget as HTMLElement).querySelector('svg');
    if (!svg) return;
    const xml = new XMLSerializer().serializeToString(svg);
    const img = new Image();
    await new Promise<void>((ok, bad) => { img.onload = () => ok(); img.onerror = () => bad(new Error('sticker')); img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(xml); }).catch(() => undefined);
    if (!img.naturalWidth) return;
    const off = document.createElement('canvas'); off.width = off.height = 256;
    const g = off.getContext('2d'); if (!g) return;
    g.drawImage(img, 0, 0, 256, 256);
    const blob = await new Promise<Blob | null>(r => off.toBlob(r, 'image/png'));
    if (blob) await this.upload('sticker', blob, `sticker-${id}.png`);
  }

  private pt(e: PointerEvent) { const c = this.cv!.nativeElement, r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) * c.width / r.width, y: (e.clientY - r.top) * c.height / r.height }; }
  down(e: PointerEvent) {
    if (this.tool() === 'text') { const w = this.cv!.nativeElement.getBoundingClientRect(); this.tx.set({ x: e.clientX - w.left, y: e.clientY - w.top }); this.typing.set(true); this.txt.set(''); setTimeout(() => this.txIn?.nativeElement.focus(), 0); return; }
    this.drawing = true; this.last = this.pt(e); (e.target as HTMLElement).setPointerCapture?.(e.pointerId); this.stroke(this.last, this.last);
  }
  move(e: PointerEvent) { if (!this.drawing || !this.last) return; const p = this.pt(e); this.stroke(this.last, p); this.last = p; }
  up() { this.drawing = false; this.last = null; }
  private stroke(a: { x: number; y: number }, b: { x: number; y: number }) {
    const g = this.cv?.nativeElement.getContext('2d'); if (!g) return;
    const t = this.tool();
    g.lineCap = 'round'; g.lineJoin = 'round';
    if (t === 'marker') { g.globalAlpha = 0.34; g.lineWidth = this.size() * 1.6; g.strokeStyle = this.color(); }
    else if (t === 'eraser') { g.globalAlpha = 1; g.lineWidth = 10 + this.size() * 2.4; g.strokeStyle = PAPER.base; }
    else { g.globalAlpha = 1; g.lineWidth = this.size(); g.strokeStyle = this.color(); }
    g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke(); g.globalAlpha = 1; this.drawn.set(true);
  }
  /** Drops the typed line onto the paper at the point that was clicked. */
  commitText() {
    const t = this.txt().trim(); if (!this.typing()) return;
    const p = this.tx(); this.typing.set(false);
    if (!t) return;
    const c = this.cv?.nativeElement; const g = c?.getContext('2d'); if (!c || !g) return;
    const k = c.width / c.getBoundingClientRect().width;
    g.globalAlpha = 1; g.fillStyle = this.color(); g.textBaseline = 'top';
    g.font = `600 ${Math.round(19 * k)}px Cairo, "Segoe UI", Tahoma, sans-serif`;
    g.fillText(t, p.x * k, p.y * k);
    this.txt.set(''); this.drawn.set(true);
  }
  clear() { const c = this.cv?.nativeElement; const g = c?.getContext('2d'); if (c && g) { g.globalAlpha = 1; g.fillStyle = PAPER.base; g.fillRect(0, 0, c.width, c.height); } this.drawn.set(false); }
  async attachDrawing(kind: 'drawing' | 'sticker' = 'drawing') {
    const c = this.cv?.nativeElement; if (!c) return;
    const blob = await new Promise<Blob | null>(r => c.toBlob(r, 'image/png'));
    if (blob) { await this.upload(kind, blob, kind === 'sticker' ? 'sticker.png' : 'drawing.png'); this.clear(); }
  }
  canvasImgs(c: NoteCard): number[] { return (c.scene ?? []).filter(o => o.type === 'image').map(o => o.image_id as number); }
}
