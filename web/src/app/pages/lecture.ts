import { Component, ElementRef, inject, input, OnDestroy, OnInit, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { T } from '../i18n';
import { Api, ApiError, Emphasis, ExamCard, INTENT_LABEL, Detail, mb, Msg, Progress, Quiz, STATUS } from '../api';
import { MindMap } from './mindmap';
import { Prefs } from '../i18n';
import { NotesPopup } from './notes-popup';

@Component({
  selector: 'lecture-page',
  imports: [FormsModule, RouterLink, MindMap, T, NotesPopup],
  styles: [`
    .tabs{display:flex;gap:.35rem;flex-wrap:wrap;margin:.9rem 0}
    .tab{border:1px solid var(--line);background:var(--card);color:var(--ink2);border-radius:99px;padding:.35rem .85rem;cursor:pointer;font-weight:600;font-size:.92rem;white-space:nowrap}
    .tab[aria-selected=true]{background:var(--teal);color:var(--btn-fg);border-color:var(--teal)}
    .cite{display:inline-block;min-width:1.35rem;text-align:center;font-size:.72rem;font-weight:700;background:color-mix(in srgb,var(--teal) 12%,transparent);color:var(--teal2);border-radius:5px;margin:0 .15rem;cursor:pointer;border:0}
    mark.key{background:color-mix(in srgb,var(--amber) 16%,transparent);color:inherit;padding:.1rem .45rem;border-inline-start:3px solid var(--amber);border-radius:4px}
    .keytag{font-size:.72rem;font-weight:600;color:var(--ink2);margin-inline-end:.35rem}
    .genbox{margin:0;background:color-mix(in srgb,var(--ok) 12%,transparent);border-radius:8px;padding:.6rem .7rem}
    .gentag{font-size:.72rem;font-weight:700;color:var(--ok)}
    .weak{border-inline-start:4px solid var(--amber);padding-inline-start:.7rem}
    .crow{display:grid;gap:.25rem;padding:.8rem 0;border-top:1px solid var(--line)} .crow:first-of-type{border-top:0}
    .cname{font-weight:700;font-size:1.05rem}
    .cbtn{display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.3rem}
    .sec{padding:.9rem 0;border-top:1px solid var(--line)} .sec:first-child{border-top:0}
    .bub{padding:.7rem 1rem;border-radius:12px;max-width:88%;white-space:pre-wrap}
    .me{background:var(--teal);color:var(--btn-fg);margin-inline-start:auto} .ai{background:var(--card);border:1px solid var(--line)}
    .chat{display:grid;gap:.6rem;margin-bottom:1rem}
    .idea{display:flex;gap:.6rem;padding:.6rem 0}
    .idea i{flex:none;width:1.6rem;height:1.6rem;border-radius:50%;background:var(--amber);color:#fff;display:grid;place-items:center;font-style:normal;font-weight:700;font-size:.85rem}
    pre.seg{white-space:pre-wrap;background:color-mix(in srgb,var(--ink) 5%,transparent);border-radius:8px;padding:.8rem;font-family:inherit;font-size:.92rem;max-height:340px;overflow:auto}
    .row>select{width:auto;min-width:9rem}
    .row>input{width:auto}
    @media (max-width:600px){.tab{padding:.3rem .65rem;font-size:.88rem}}
  `],
  template: `
  <a routerLink="/الرئيسية" class="small">{{ '← محاضراتك' | t:'← Your lectures' }}</a>
  @if (d(); as l) {
    <div class="row" style="margin-top:.4rem"><h1 class="grow" style="margin:0" dir="auto"><bdi>{{ l.title }}</bdi></h1>
      <span class="pill" [class]="'pill ' + tone()">{{ label() | t:enLabel() }}</span></div>
    @if (locked()) { <div class="note" role="status" id="locked"><b>{{ 'حسابك مقفول:' | t:'Your account is locked:' }}</b> {{ lockReason() }} {{ 'المحتوى المحفوظ ظاهر للقراءة، وأدوات الذكاء الاصطناعي بترجع لما الحساب يتفتح تاني.' | t:'Saved content stays readable; the AI tools come back when the account is active again.' }}</div> }
    @if (busy()) { <div class="note pulse" role="status">{{ 'بنجهّز المحاضرة في الخلفية. تقدر تقفل الصفحة وترجع، مش هتضيع.' | t:'We are preparing the lecture in the background. You can close the page and come back, nothing is lost.' }}
      @if (waited(); as w) { <span class="small muted"> · {{ 'مستنية' | t:'waiting' }} {{ w }}</span> }
      @if (stuck()) { <div style="margin-top:.5rem"><button class="btn small ghost" id="runnow" (click)="runNow()" [disabled]="runBusy()" [attr.aria-busy]="runBusy() ? 'true' : null">{{ runBusy() ? ('بنجرّب نشغّلها…' | t:'Starting it…') : ('شغّله دلوقتي' | t:'Run it now') }}</button></div> }
    </div> }
    @if (l.error_ar) { <div class="err">{{ l.error_ar }}</div> }
    @if (l.status === 'needs_ai') { <div class="note">{{ 'النص جاهز، لكن خدمة الذكاء الاصطناعي لسه مش متوصلة عند الإدارة. الملخص هيتعمل أول ما تتوصل.' | t:'The text is ready, but the AI service is not connected by the admin yet. The summary will be made as soon as it is.' }}</div> }
    @if (l.status === 'awaiting_approval') { <div class="note">{{ 'المعالجة دي كبيرة وبتستنى موافقة الإدارة.' | t:'This job is large and is waiting for admin approval.' }}</div> }
    @if (l.pack; as p) {
      <div class="row small" style="margin-top:.8rem"><label for="xl">{{ 'لغة الشرح' | t:'Explanation language' }}</label>
        <select id="xl" [ngModel]="xlang()" (ngModelChange)="setXlang($event)" name="xl"><option value="">{{ 'زي المحاضرة (للتلخيص والشرح)' | t:'Same as the lecture (summary and explanation)' }}</option><option value="en">English</option><option value="ar">العربية الفصحى</option><option value="egy">عامية مصرية</option></select>
        <span class="muted">{{ 'المصطلحات والأسماء بتفضل زي ما هي. ولو مختارتش لغة، إجابة السؤال بتيجي بلغة سؤالك.' | t:'Terms and names stay as they are. With no language picked, an answer comes in the language you ask in.' }}</span></div>
      <div class="tabs" role="tablist">
        @for (t of tabs; track t.id) { <button class="tab" role="tab" [attr.aria-selected]="tab() === t.id" (click)="pickTab(t.id)">{{ t.name | t:t.en }}</button> }
      </div>
      <section class="card">
      @switch (tab()) {
        @case ('sum') {
          <div class="row small" id="aisum" style="margin-bottom:.6rem">
            <label for="sm">{{ 'نوع الملخص' | t:'Summary type' }}</label>
            <select id="sm" [(ngModel)]="sumMode" name="sm"><option value="quick">{{ 'مراجعة سريعة' | t:'Quick revision' }}</option><option value="detailed">{{ 'مفصّل' | t:'Detailed' }}</option><option value="exam">{{ 'للامتحان' | t:'Exam focus' }}</option><option value="definitions">{{ 'تعريفات' | t:'Definitions' }}</option></select>
            <label for="sd">{{ 'المستوى' | t:'Level' }}</label>
            <select id="sd" [(ngModel)]="sumDepth" name="sd"><option value="beginner">{{ 'مبتدئ' | t:'Beginner' }}</option><option value="normal">{{ 'عادي' | t:'Normal' }}</option><option value="advanced">{{ 'متقدم' | t:'Advanced' }}</option></select>
            <button class="btn teal small" id="sumbtn" (click)="makeSummary()" [disabled]="sumBusy() || !aiOn()">{{ 'اعمل ملخص بالذكاء الاصطناعي' | t:'AI summary' }}</button></div>
          @if (sumErr()) { <div class="err" role="alert" id="sumerr">{{ sumErr() }}</div> }
          @if (sumOut(); as so) { <div class="note" id="sumout" dir="auto" style="white-space:pre-wrap">{{ so.abstained ? ('مقدرتش ألخص ده بشكل مدعوم بنص المحاضرة.' | t:'I could not support this summary with the lecture text.') : so.content }}
            @if (!so.abstained) { <div class="small muted">@for (c of so.cites; track c) { <span>[{{ c }}] </span> }</div> }</div> }
          @if (d()?.keywords?.length) { <p class="small muted" id="kw" dir="auto">{{ 'كلمات مفتاحية: ' | t:'Keywords: ' }}{{ d()!.keywords!.join(' · ') }}</p> }
          @for (s of p.summary; track $index) { <p dir="auto" [class.weak]="s.weak">@if (s.important) { <mark class="key"><span class="keytag">★ {{ 'مهم' | t:'Important' }}</span>{{ s.text }}</mark> } @else { {{ s.text }} } @for (c of s.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p> } }
        @case ('exp') {
          @if (xlang()) { <div class="row" style="margin-bottom:.6rem"><span class="small muted grow">{{ 'الشرح بـ' | t:'Explanation in' }} <b>{{ xname() }}</b>. {{ 'بيتولّد بالذكاء الاصطناعي من نص المحاضرة لما تطلبه، ويتحفظ عشان ميتعملش تاني. النص الأصلي بيفضل زي ما هو.' | t:'It is generated by AI from the lecture text when you ask for it, then saved so it is not made twice. The original text stays as it is.' }}</span>
            <button class="btn teal small" (click)="explainAll()" [disabled]="asking() || !aiOn()">{{ 'اشرح كل الأقسام' | t:'Explain all sections' }}</button></div> }
          @for (s of p.explanation; track $index) { <div class="sec" [class.weak]="s.weak"><h3>{{ s.title }}</h3>
            @if (xlang() && gen($index); as g) {
              <p class="genbox" dir="auto"><span class="gentag">{{ 'مولّد بالذكاء الاصطناعي · ' | t:'AI-generated · ' }}{{ xname() }}</span><br>{{ g.text }} @for (c of g.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p>
              <details><summary class="small">{{ 'النص الأصلي من المحاضرة' | t:'Original text from the lecture' }}</summary><p style="margin:.3rem 0 0" dir="auto">{{ s.text }} @for (c of s.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p></details>
            } @else {
              <p style="margin:0" dir="auto"><span class="small muted">{{ 'النص الأصلي · ' | t:'Original text · ' }}</span>{{ s.text }} @for (c of s.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p>
              @if (xlang()) { <button class="btn teal small" style="margin-top:.4rem" (click)="explainIn($index)" [disabled]="asking()">{{ 'اشرحه بـ' | t:'Explain in' }} {{ xname() }}</button> }
            }
            <button class="btn ghost small" style="margin-top:.4rem" (click)="unclear($index)" [disabled]="asking()">{{ 'الجزء ده مش واضح' | t:'This part is unclear' }}</button></div> }
          @if (err()) { <div class="err" role="alert">{{ err() }}</div> } }
        @case ('map') {
          <nb-map [data]="p.map" />
          @if (!aiOn()) { <div class="note" role="status" id="aioff" style="margin-top:1rem"><b>{{ 'الذكاء الاصطناعي متوقف مؤقتًا:' | t:'AI is paused:' }}</b> {{ 'الإدارة وقّفت خدمات الذكاء الاصطناعي دلوقتي. النص والملخصات المحفوظة لسه متاحة، والشرح والأسئلة هترجع لما يتشغّل تاني.' | t:'The admins have paused AI services. Your text and saved summaries are still here; explanations and questions come back when it is switched on again.' }}</div> }
          @if (!illustrationsOn()) { <div class="note" role="status" style="margin-top:1rem"><b>{{ 'رسومات توضيحية مولّدة:' | t:'Generated illustrations:' }}</b> {{ 'مش متاحة دلوقتي. الخريطة اللي فوق مرسومة بالكود من محتوى المحاضرة ومش بديل عن رسم طبي حقيقي. رجّع للمراجع المعتمدة في أي شكل أو تشريح.' | t:'not available right now. The map above is drawn by code from the lecture content and is not a substitute for a real medical drawing. Use approved references for any figure or anatomy.' }}</div> }
        }
        @case ('prog') {
          @if (nextHint(); as nx) { <div class="note" role="status"><b>{{ 'الأنسب دلوقتي:' | t:'Best next:' }}</b> {{ nx.concept }} <span class="small muted">({{ reasonText(nx.reason) }} · {{ 'مستوى' | t:'level' }} {{ levelText(nx.level) }})</span> <button class="btn ghost small" (click)="startQuiz(nx.concept)" [disabled]="quizBusy()" [attr.aria-busy]="quizBusy() ? 'true' : null">{{ quizBusy() ? ('بنجهّز السؤال…' | t:'Preparing the question…') : ('اختبرني فيه' | t:'Quiz me on it') }}</button></div> }
          @if (prog(); as g) {
            <p>{{ 'قيّمت نفسك إنك فاهم' | t:'You rated yourself as understanding' }} <b>{{ g.mastered }}</b> {{ 'من' | t:'of' }} {{ g.total }} {{ 'مفهوم. ده تقييم ذاتي منك، مش قياس لمستواك. المفاهيم اللي محتاجة مراجعة بتظهر الأول.' | t:'concepts. This is your own rating, not a measure of your level. Concepts that need review show first.' }}</p>
            <div class="bar" role="progressbar" aria-label="المفاهيم اللي فهمتها" [attr.aria-valuenow]="g.total ? 100 * g.mastered / g.total : 0" aria-valuemin="0" aria-valuemax="100" style="margin-bottom:1rem"><i [style.width.%]="g.total ? 100 * g.mastered / g.total : 0"></i></div>
            @for (i of g.items; track i.concept) {
              <div class="crow">
                <div class="cname" dir="auto">{{ i.concept }}</div>
                <div class="small muted">{{ i.due ? ('محتاجة مراجعة' | t:'Needs review') : ('مؤجّلة' | t:'Postponed') }} · {{ 'مستوى' | t:'level' }} {{ i.box }} {{ 'من' | t:'of' }} 4</div>
                <div class="cbtn"><button class="btn small teal" (click)="mark(i.concept, true)">{{ 'أنا فاهمها' | t:'I understand it' }}</button>
                <button class="btn small ghost" (click)="mark(i.concept, false)">{{ 'مش فاهمها' | t:'I do not understand it' }}</button>
                <button class="btn small" id="quizbtn" (click)="startQuiz(i.concept)" [disabled]="quizBusy()" [attr.aria-busy]="quizBusy() ? 'true' : null">{{ quizBusy() ? ('بنجهّز السؤال…' | t:'Preparing the question…') : ('اختبرني' | t:'Quiz me') }}</button></div>
              </div>
            }
            <div class="row small" id="quizopts" #quizbox><label for="qt">{{ 'نوع السؤال' | t:'Question type' }}</label>
              <select id="qt" [(ngModel)]="qtype" name="qt"><option value="mcq">{{ 'اختيار من متعدد' | t:'Multiple choice' }}</option><option value="tf">{{ 'صح / غلط' | t:'True / False' }}</option><option value="case">{{ 'حالة' | t:'Case-based' }}</option></select>
              <label for="qd">{{ 'الصعوبة' | t:'Difficulty' }}</label>
              <select id="qd" [(ngModel)]="qdiff" name="qd"><option value="">{{ 'تلقائي حسب مستواك' | t:'Auto (by your level)' }}</option><option value="foundation">{{ 'أساسي' | t:'Basic' }}</option><option value="application">{{ 'تطبيق' | t:'Application' }}</option><option value="challenge">{{ 'تحدي' | t:'Challenge' }}</option></select>
              <label for="qc">{{ 'عدد الأسئلة' | t:'Questions' }}</label>
              <select id="qc" [(ngModel)]="qcount" name="qc"><option [ngValue]="1">1</option><option [ngValue]="3">3</option><option [ngValue]="5">5</option></select></div>
            @if (quizBusy()) { <div class="note pulse" role="status">{{ 'بنجهّز سؤال من نص المحاضرة…' | t:'Preparing a question from the lecture text…' }}</div> }
            @if (quizErr()) { <div class="err" role="alert" id="quizerr">{{ quizErr() }}
              @if (lastC()) { <button class="btn small ghost" id="quizretry" style="margin-top:.4rem" (click)="startQuiz(lastC())" [disabled]="quizBusy()">{{ 'جرّب تاني' | t:'Try again' }}</button> }</div> }
            @if (quiz(); as z) {
              <div class="card" style="margin-top:1rem;border-color:var(--teal)">
                <h3>{{ 'سؤال عن' | t:'Question about' }} «{{ z.concept }}»</h3>
                <p dir="auto">{{ z.question }}</p>
                @if (quizAnchor()) { <p class="small muted" data-quizanchor>{{ 'السؤال على الموضوع: ' | t:'Question on the topic: ' }}«{{ quizAnchor() }}»</p> }
                @if (quizNote()) { <p class="small muted" data-quiznote>{{ quizNote() }}</p> }
                <div style="display:grid;gap:.5rem">
                  @for (o of z.options; track $index) {
                    <button class="btn ghost" style="text-align:start;white-space:normal" [disabled]="!!result()" (click)="choose($index)"
                      [style.border-color]="result() && $index === result()!.answer_idx ? 'var(--ok)' : ''"><span dir="auto">{{ o }}</span></button>
                  }
                </div>
                @if (queue().length && result()) { <button class="btn teal small" id="nextq" style="margin-top:.5rem" (click)="nextQ()">{{ 'السؤال اللي بعده' | t:'Next question' }} ({{ queue().length }})</button> }
                @if (result(); as r) {
                  <p [style.color]="r.correct ? 'var(--ok)' : 'var(--bad)'"><b>{{ r.correct ? ('إجابتك صح.' | t:'Your answer is correct.') : ('إجابتك غلط.' | t:'Your answer is wrong.') }}</b> <span dir="auto">{{ r.explanation }}</span>
                    @for (c of r.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button> }</p>
                  <p class="small muted">{{ 'السؤال اتولّد بالذكاء الاصطناعي من نص محاضرتك ومتراجع بفحص آلي بسيط، مش من دكتور. راجع مصدرك.' | t:'The question was generated by AI from your lecture text and checked only by a simple automatic check, not by a doctor. Check your source.' }}</p>
                }
              </div>
            }
            <p class="small muted">{{ 'التقييم الذاتي بيرتّب مراجعتك بس. مش اختبار ولا دليل إنك أتقنت المفهوم.' | t:'Self-rating only orders your review. It is not a test and not proof that you mastered the concept.' }}</p>
          }
        }
        @case ('exams') {
          <h3>{{ 'اللي ظهر في امتحانات سابقة' | t:'What appeared in past exams' }}</h3>
          <p class="small muted">{{ 'ده عدّ لعدد مرات ظهور كلمات كل مفهوم في الأسئلة اللي إنت لصقتها من امتحانات سابقة لنفس المادة. مش توقّع لامتحان جاي، وبيعتمد على كمية الأسئلة اللي حطيتها.' | t:'This counts how often the words of each concept appear in the questions you pasted from past exams of this subject. It is not a prediction of a coming exam, and it depends on how many questions you added.' }}</p>
          @if (emp(); as e) {
            @if (e.total_questions === 0) { <div class="note">{{ 'لسه ما ضفتش امتحانات. الصق أسئلة امتحان سابق تحت.' | t:'No exams added yet. Paste a past exam below.' }}</div> }
            @else {
              <p>{{ e.exams }} {{ 'امتحان' | t:'exam(s)' }} · {{ e.total_questions }} {{ 'سؤال' | t:'questions' }}</p>
              @if (e.small_sample) { <div class="note" role="status">{{ 'العينة صغيرة (أقل من 30 سؤال)، فخد الأرقام بحذر.' | t:'The sample is small (under 30 questions), so take the numbers with care.' }}</div> }
              @for (c of e.concepts; track c.concept) {
                <div class="crow"><div class="cname" dir="auto">{{ c.concept }} <span class="pill info">{{ c.questions }} {{ 'سؤال' | t:'questions' }}</span></div>
                  @for (x of c.examples; track $index) { <div class="small muted" dir="auto">«{{ x.text }}» ({{ x.exam }})</div> }</div>
              }
              @if (e.no_match.length) { <p class="small muted">{{ 'مفاهيم مالقيناش لها أسئلة في العينة:' | t:'Concepts with no matching question in the sample:' }} {{ e.no_match.join('، ') }}</p> }
            }
          }
          <h3 style="margin-top:1rem">{{ 'ضيف امتحان سابق' | t:'Add a past exam' }}</h3>
          <div class="field"><label for="et">{{ 'عنوان الامتحان' | t:'Exam title' }}</label><input id="et" dir="auto" [(ngModel)]="exTitle" name="et"></div>
          <div class="field"><label for="el">{{ 'الدكتور (اختياري)' | t:'Lecturer (optional)' }}</label><input id="el" dir="auto" [(ngModel)]="exLect" name="el"></div>
          <div class="field"><label for="eb">{{ 'الأسئلة (الصقها هنا، سؤال في كل فقرة)' | t:'Questions (paste here, one per paragraph)' }}</label><textarea id="eb" rows="6" dir="auto" [(ngModel)]="exBody" name="eb"></textarea></div>
          <button class="btn teal small" (click)="addExam()" [disabled]="exBusy()">{{ 'ضيف الامتحان' | t:'Add exam' }}</button>
          @if (exErr()) { <div class="err" role="alert">{{ exErr() }}</div> }
          @for (x of exams(); track x.id) { <div class="row small" style="margin-top:.5rem"><span class="grow" dir="auto">{{ x.title }} · {{ x.questions }} {{ 'سؤال' | t:'questions' }}</span><button class="btn ghost small" (click)="dropExam(x)">{{ 'مسح' | t:'Delete' }}</button></div> }
          <p class="small muted">{{ 'الامتحانات دي ليك إنت بس ومبتتحسبش على طلاب تانيين.' | t:'These exams are only yours and are never pooled with other students.' }}</p>
        }
        @case ('ask') {
          <div class="chatbar row small" data-chatbar>
            <select class="grow" [attr.aria-label]="'المحادثات' | t:'Chats'" data-chat-select (change)="openChat($event)">
              @for (c of chats(); track c.id) { <option [value]="c.id" [selected]="c.id === chatActive()">{{ c.title }} ({{ c.count }})</option> }
            </select>
            <button type="button" class="btn ghost small" data-chat="new" (click)="startName('new')">{{ 'محادثة جديدة' | t:'New chat' }}</button>
            @if (chatActive()) { <button type="button" class="btn ghost small" data-chat="rename" (click)="startName('rename')">{{ 'تسمية' | t:'Rename' }}</button> }
            <button type="button" class="btn ghost small" data-chat="delete" (click)="dropChat()">{{ chatActive() ? ('مسح' | t:'Delete') : ('فضّي' | t:'Clear') }}</button>
            <a class="btn ghost small" data-chat="export" [href]="chatExport()" download>{{ 'تصدير' | t:'Export' }}</a>
          </div>
          @if (naming()) {
            <form class="row" (ngSubmit)="saveName()" data-nameform><input class="grow" name="cn" maxlength="80" dir="auto" [(ngModel)]="nameVal" [attr.aria-label]="'اسم المحادثة' | t:'Chat name'" data-chat-name style="border:1.5px solid var(--line);border-radius:12px;padding:.5rem .7rem;min-height:42px">
              <button class="btn teal small" type="submit">{{ 'حفظ' | t:'Save' }}</button><button class="btn ghost small" type="button" (click)="naming.set('')">{{ 'إلغاء' | t:'Cancel' }}</button></form> }
          @if (chatErr()) { <div class="err" role="alert">{{ chatErr() }}</div> }
          <div class="chat">
            @for (m of msgs(); track m.id) { <div class="bub" [class.me]="m.role === 'user'" [class.ai]="m.role !== 'user'">@if (m.sentences?.length) { <div class="sourced">
                @for (s of m.sentences; track $index) { <p style="margin:.25rem 0" dir="auto">{{ s.text }} @for (r of s.refs; track r) { <button class="cite" (click)="openRef(m, r)" [attr.aria-label]="('مرجع ' | t:'reference ') + r">{{ r }}</button> }</p> }
                @if (m.terms?.length) { <div class="terms" data-terms style="margin-top:.4rem;display:flex;flex-wrap:wrap;gap:.35rem">
                  @for (tm of m.terms; track $index) { <button type="button" class="chip" data-term [attr.aria-expanded]="termCard()?.term === tm.term" (click)="showTerm(tm)">{{ tm.term }}</button> }
                </div> }
                @if (termCard(); as tc) { <p class="small termcard" data-termsrc dir="auto" style="margin:.35rem 0;border:1px solid var(--line);border-radius:10px;padding:.4rem .6rem;background:var(--card)">{{ tc.sentence }} <button type="button" class="cite" (click)="openRef(m, tc.ref)">[{{ tc.ref }}]</button></p> }
                <div class="small muted" style="margin-top:.4rem" data-refs>@for (s of m.sources ?? []; track s.number) { <div [attr.data-ref]="s.number" style="margin:.15rem 0">
                  <button class="cite" (click)="openRef(m, s.number)">[{{ s.number }}]</button>
                  @if (s.kind === 'lecture') { <span>{{ 'من محتواك: ' | t:'From your content: ' }}{{ s.title }} — {{ 'مقطع' | t:'segment' }} {{ s.n }}</span> }
                  @else { @if (s.url) { <a [href]="s.url" target="_blank" rel="noopener noreferrer">{{ s.title }}</a> } @else { <span>{{ s.title }}</span> }@if (s.page) { <span> · {{ 'ص' | t:'p.' }} {{ s.page }}</span> } <span dir="ltr"> · {{ s.licence }} · {{ s.attribution }}</span> }
                </div> }
                @if (m.dropped) { <div style="margin-top:.25rem">{{ m.dropped }} {{ 'جملة اتشالت لأنها مش مسنودة بمصدر.' | t:'sentence(s) removed for having no support.' }}</div> }
                <button type="button" class="btn ghost small" data-simplify style="margin-top:.35rem" (click)="simplifyMore(m)" [disabled]="asking()">{{ 'بسّطها أكتر' | t:'Simplify it more' }}</button>
                </div></div> } @else { <span dir="auto">{{ m.content }}</span> }
              @if (m.source === 'external') { <div class="note small ext" role="note">{{ 'من خارج المحاضرة: معلومة عامة مش متأكد منها من نص المحاضرة. راجع مرجعك أو دكتورك قبل ما تعتمد عليها.' | t:'From outside the lecture: general knowledge, not checked against the lecture text. Verify with your textbook or doctor before relying on it.' }}</div> }
              @if (m.source === 'web') { <div class="note small ext webnote" role="note">{{ 'من خارج المحاضرة: المعلومة دي من ويكيبيديا (CC BY-SA 4.0) مش من نص محاضرتك. راجع مرجعك أو دكتورك قبل ما تعتمد عليها.' | t:'From outside the lecture: from Wikipedia (CC BY-SA 4.0), not your lecture text. Verify with your textbook or doctor before relying on it.' }}
                @for (w of m.web_sources ?? []; track w.url) { <div dir="ltr"><a [href]="w.url" target="_blank" rel="noopener noreferrer">{{ w.title }}</a> · {{ w.licence }}</div> } </div> }
              @if (m.cite_refs?.length) { <div style="margin-top:.3rem" class="refs">@for (r of m.cite_refs; track r.g) { <button class="cite refbtn" (click)="segRef(r)">{{ r.title }} · {{ r.n }}</button> }</div> }
              @else if (m.cites.length && !m.sentences?.length) { <div style="margin-top:.3rem">@for (c of m.cites; track c) { <button class="cite" (click)="seg(c)">{{ c }}</button>}</div> }
              @if (m.role !== 'user' && !m.abstained && m.id > 0 && m.source !== 'external') { <div class="small muted fb" style="margin-top:.3rem">
                @if (m.cached) { <span class="pill ok cachedtag">{{ m.reviewed ? ('إجابة مراجَعة من الإدارة' | t:'Reviewed answer') : ('إجابة محفوظة عندنا (من غير استدعاء ذكاء اصطناعي)' | t:'Stored answer (no AI call)') }}</span> }
                <button class="btn ghost small fbup" [attr.aria-pressed]="m.rating === 'up'" [class.on]="m.rating === 'up'" (click)="rate(m, 'up')" [attr.aria-label]="'الإجابة مفيدة' | t:'Helpful'">👍</button>
                <button class="btn ghost small fbdown" [attr.aria-pressed]="m.rating === 'down'" [class.on]="m.rating === 'down'" (click)="rate(m, 'down')" [attr.aria-label]="'الإجابة غلط أو مش واضحة' | t:'Wrong or unclear'">👎</button>
                @if (m.rating === 'down') { <span class="fbnote">{{ 'شكرًا، مش هنعرض الإجابة دي تاني.' | t:'Thanks, we will not show this answer again.' }}</span> } </div> }
              @if (m.role !== 'user' && !m.abstained && m.id > 0 && (m.source === 'lecture' || !m.source)) { <button class="btn ghost small moreweb" style="margin-top:.4rem" (click)="moreFromWeb($index)" [disabled]="asking()">{{ 'تفاصيل أكتر من النت' | t:'More detail from the web' }}</button> }
              @if (m.abstained && m.role !== 'user' && m.source !== 'web') { <button class="btn ghost small askweb" style="margin-top:.4rem" (click)="moreFromWeb($index)" [disabled]="asking()">{{ 'مش في المحتوى. تسمح أبحث في النت (بحث عميق) لسؤال ده بس؟' | t:'Not in your content. Allow a deep web search for this question only?' }}</button> } </div> }
            @if (asking()) { <div class="bub ai pulse">{{ 'بيفكر…' | t:'Thinking…' }}</div> }
            @if (err()) { <div class="bub ai fail" role="alert" data-askfail><span>{{ err() }}</span> <button class="btn ghost small" (click)="retryAsk()" [disabled]="asking()" data-askretry>{{ 'جرّب تاني' | t:'Try again' }}</button></div> }
          </div>
          @for (b of p.brainstorm; track $index) { <div class="idea"><i>؟</i><button class="btn ghost small" (click)="q = b">{{ b }}</button></div> }
          <details class="srcpick small" [open]="srcOpen()" (toggle)="srcOpen.set($any($event.target).open); loadSources()">
            <summary>{{ 'مصادر السؤال: ' | t:'Sources for the question: ' }}{{ srcs().length ? (srcs().length + 1) + ' ' + ('محاضرات' | t:'lectures') : ('المحاضرة دي بس' | t:'this lecture only') }}</summary>
            @for (x of others(); track x.id) { <label class="row" style="gap:.4rem"><input type="checkbox" [checked]="srcs().includes(x.id)" (change)="toggleSrc(x.id)" [attr.data-src]="x.id"> {{ x.title }}</label> }
            @if (!others().length) { <span class="muted">{{ 'مفيش محاضرات تانية جاهزة.' | t:'No other ready lectures.' }}</span> }
          </details>
          <div class="row modes" role="group" [attr.aria-label]="'مصدر الإجابة' | t:'Answer source'" style="gap:.4rem;margin:.4rem 0;flex-wrap:wrap">
            <button type="button" class="btn small" [class.teal]="mode() === 'sources'" [class.ghost]="mode() !== 'sources'" [attr.aria-pressed]="mode() === 'sources'" id="m-sources" (click)="setMode('sources')">{{ 'من مصادري بس' | t:'My sources only' }}</button>
            <button type="button" class="btn small" [class.teal]="mode() === 'sourced'" [class.ghost]="mode() !== 'sourced'" [attr.aria-pressed]="mode() === 'sourced'" id="m-sourced" (click)="setMode('sourced')">{{ 'بمرجع على كل جملة' | t:'A reference on every sentence' }}</button>
                        <button type="button" class="btn small" [class.teal]="mode() === 'web'" [class.ghost]="mode() !== 'web'" [attr.aria-pressed]="mode() === 'web'" id="m-web" (click)="setMode('web')">{{ 'من النت (بحث عميق)' | t:'From the web (deep search)' }}</button>
          </div>
          <form class="row" (ngSubmit)="ask()"><input class="grow" name="q" [(ngModel)]="q" [placeholder]="'اسأل عن حاجة في المحاضرة' | t:'Ask about something in the lecture'" style="border:1.5px solid var(--line);border-radius:12px;padding:.65rem .8rem;min-height:46px;background:#fff">
            <button class="btn teal" [disabled]="asking() || !aiOn() || q.trim().length < 2">{{ 'اسأل' | t:'Ask' }}</button></form>
          @if (checkConcept(); as cc) { <div class="note" role="status">{{ 'عايز سؤال يتأكد إنك فهمت؟' | t:'Want a question to check you understood?' }} <button class="btn teal small" (click)="checkNow(cc)">{{ 'اسألني سؤال عن' | t:'Ask me a question about' }} «{{ cc }}»</button></div> }
          @if (err()) { <div class="err">{{ err() }}</div> }
          @if (mode() === 'sources') { <p class="small muted">{{ 'الإجابات من نص المحاضرة بس. لو الإجابة مش موجودة فيها هنقولك كده.' | t:'Answers come from the lecture text only. If the answer is not in it, we will say so.' }}</p> }
          @else if (mode() === 'sourced') { <p class="small muted">{{ 'كل جملة في الإجابة معاها رقم المرجع اللي اتأكدنا منها. اضغط الرقم تشوف المقطع أو المرجع الأصلي. أي جملة مش مسنودة بتتشال، ولو مفيش سند خالص هنقولك إنها مش في المحتوى.' | t:'Every sentence carries the number of the reference it was checked against. Click a number to see the passage or the original source. Any unsupported sentence is removed, and if nothing supports the question we say so.' }}</p> }
          @else { <p class="small muted">{{ 'لو الإجابة مش في المحاضرة هنبحث في مصادر مفتوحة على النت (ويكيبيديا) وهنوضّح إنها من خارج المحاضرة ونحط الرابط.' | t:'If the lecture does not have the answer we look in open web sources (Wikipedia) and label it as outside the lecture, with the link.' }}</p> }
        }
      }
      </section>
      @if (ref(); as rf) { <section class="card" style="margin-top:1rem" id="refcard"><h3>{{ rf.title }} · {{ 'المقطع' | t:'Passage' }} {{ rf.n }}</h3>@if (rf.time) { <p class="small muted" dir="ltr">⏱ {{ rf.time }}</p> }<pre class="seg" id="passage" dir="auto">{{ rf.text }}</pre></section> }
      @else if (shown()) { <section class="card" style="margin-top:1rem"><h3>{{ 'المقطع' | t:'Passage' }} {{ shown() }} {{ 'من المحاضرة' | t:'of the lecture' }}</h3>@if (shownTime() !== null) { <p class="small muted" dir="ltr" data-time>⏱ {{ shownTime() }}</p> }<pre class="seg" id="passage" dir="auto">{{ shownText() }}</pre></section> }
    }
    @if (l.pack) { <nb-notes-popup [lecture]="l.id" /><div style="height:4.5rem" aria-hidden="true"></div> }
    <p class="small muted" style="margin-top:1rem">{{ mbv(l.bytes) }} {{ 'من مساحتك.' | t:'of your storage.' }} <button class="btn ghost small" (click)="del()">{{ 'مسح المحاضرة' | t:'Delete lecture' }}</button></p>
  } @else { <p class="muted pulse">{{ 'بنحمّل…' | t:'Loading…' }}</p> }`,
})
export class LecturePage implements OnInit, OnDestroy {
  id = input.required<string>();
  private api = inject(Api); private router = inject(Router); private prefs = inject(Prefs);
  d = signal<Detail | null>(null); msgs = signal<Msg[]>([]); tab = signal('sum'); asking = signal(false); err = signal(''); lastQ = signal(''); quizNote = signal(''); quizAnchor = signal(''); shown = signal(0); mode = signal<'auto' | 'sources' | 'web' | 'sourced'>('sources'); srcs = signal<number[]>([]); srcOpen = signal(false); others = signal<{ id: number; title: string }[]>([]); ref = signal<{ title: string; text: string; time: string | null; n: number } | null>(null);
  q = ''; mbv = mb; private t: any;
  tabs = [{ id: 'sum', name: 'الملخص', en: 'Summary' }, { id: 'exp', name: 'الشرح', en: 'Explanation' }, { id: 'map', name: 'خريطة المحتوى', en: 'Content map' }, { id: 'ask', name: 'اسأل وفكّر', en: 'Ask and think' }, { id: 'prog', name: 'راجع تقدمك', en: 'Review progress' }, { id: 'exams', name: 'امتحانات سابقة', en: 'Past exams' }];
  busy() { return STATUS[this.d()?.status ?? '']?.busy ?? false; }
  runBusy = signal(false);
  /** Silence is worse than a wait: a lecture that has been queued for a minute says how long, and offers to run now. */
  private ageSeconds(): number | null {
    const c = this.d()?.created_at;
    if (!c) return null;
    const t = Date.parse(c);
    return Number.isFinite(t) ? Math.max(0, Math.round((Date.now() - t) / 1000)) : null;
  }
  waited(): string {
    const s = this.ageSeconds();
    if (s === null || s < 60) return '';
    const m = Math.floor(s / 60);
    if (m < 60) return `${m} ${'د'}`;
    const h = Math.floor(m / 60);
    return `${h} ${'س'} ${m % 60} ${'د'}`;
  }
  stuck(): boolean { const s = this.ageSeconds(); return s !== null && s >= 60; }
  async runNow() {
    this.runBusy.set(true);
    try { await this.api.retry(+this.id()); await this.load(); } catch { /* the poll below shows whatever the server says next */ }
    finally { this.runBusy.set(false); }
  }
  enLabel() { return ({ queued: 'Queued', transcribing: 'Transcribing', converting: 'Converting to text', processing: 'Studying it', awaiting_approval: 'Waiting for admin approval', ready: 'Ready', failed: 'Failed', needs_ai: 'Waiting for AI' } as Record<string, string>)[this.d()?.status ?? ''] ?? ''; }
  intentEn(i: string) { return ({ quiz_me: 'a quiz', memorize: 'to memorize', compare: 'a comparison', simplify: 'simpler', example: 'an example', clinical: 'application', summarize: 'a summary', explain: 'an explanation', define: 'a definition' } as Record<string, string>)[i] ?? i; }
  label() { return STATUS[this.d()?.status ?? '']?.label ?? ''; }
  tone() { return STATUS[this.d()?.status ?? '']?.tone ?? ''; }
  shownText() {
    const sg = this.d()?.segments?.find(x => x.n === this.shown());
    return sg?.text ?? 'المقطع مش متاح.';
  }
  shownTime() {
    const t = this.d()?.segments?.find(x => x.n === this.shown())?.t;
    if (t == null) return null;
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60, p = (n: number) => String(n).padStart(2, '0');
    return h ? `${h}:${p(m)}:${p(s)}` : `${m}:${p(s)}`;
  }
  prog = signal<Progress | null>(null);
  quiz = signal<Quiz | null>(null); result = signal<{ correct: boolean; answer_idx: number; explanation: string; cites: number[] } | null>(null);
  quizBusy = signal(false); quizErr = signal('');
  sumMode = 'quick'; sumDepth = 'normal'; sumBusy = signal(false); sumErr = signal(''); sumOut = signal<{ content: string; cites: number[]; abstained: boolean } | null>(null);
  qtype = 'mcq'; qdiff = ''; qcount = 1; queue = signal<Quiz[]>([]);
  async makeSummary() {
    this.sumBusy.set(true); this.sumErr.set(''); this.sumOut.set(null);
    try { this.sumOut.set(await this.api.summary(+this.id(), this.sumMode, this.sumDepth, this.xlang())); } catch (e) { this.sumErr.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.sumBusy.set(false);
  }
  lastC = signal('');
  /** The question or the error renders under the concept list, which on a phone is off-screen: every click scrolls it into view,
   *  so a tap never looks like nothing happened. */
  readonly quizbox = viewChild<ElementRef<HTMLElement>>('quizbox');
  private revealQuiz() {
    setTimeout(() => { const el = this.quizbox()?.nativeElement; if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, 0);
  }
  /** One click always ends in one of three visible states: a question, a clear error with a retry, or a loading line. It used to
   *  hang with no message and leave the button disabled, so the second click sent nothing at all. */
  async startQuiz(c: string) {
    const concept = (c ?? '').trim();
    this.lastC.set(concept);
    if (!concept) { this.quizErr.set('اكتب المفهوم الأول، وبعدين اضغط اختبرني.'); this.revealQuiz(); return; }
    if (!this.aiOn()) { this.quizErr.set('الذكاء الاصطناعي متوقف مؤقتًا، فمش هينفع أولّد سؤال دلوقتي. النص والملخصات المحفوظة لسه متاحة.'); this.revealQuiz(); return; }
    this.quizBusy.set(true); this.result.set(null); this.quiz.set(null); this.queue.set([]);
    try {
      const r = await this.api.quiz(+this.id(), concept, { qtype: this.qtype, difficulty: this.qdiff || null, count: this.qcount });
      const all = 'items' in r ? r.items : [r];
      if (!all.length || !all[0]) { this.quizErr.set('مفيش سؤال رجع دلوقتي. جرّب تاني بعد شوية.'); return; }
      this.quizErr.set(''); this.quiz.set(all[0]); this.queue.set(all.slice(1));
      const meta = ('items' in r ? r : all[0]) as { note?: string | null; anchor?: string | null; anchor_kind?: string | null };
      this.quizNote.set(meta?.note ?? '');
      this.quizAnchor.set(meta?.anchor_kind && meta.anchor_kind !== 'concept' ? (meta.anchor ?? '') : '');
    } catch (e) {
      this.quizErr.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.');
    } finally { this.quizBusy.set(false); this.revealQuiz(); }
  }
  nextQ() { const q = this.queue(); if (!q.length) return; this.result.set(null); this.quiz.set(q[0]); this.queue.set(q.slice(1)); }
  async choose(i: number) {
    const q = this.quiz(); if (!q) return;
    try { this.result.set(await this.api.answerQuiz(q.id, i)); this.prog.set(await this.api.progress(+this.id())); await this.refreshNext(); } catch (e) { this.quizErr.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
  }
  illustrationsOn() { return !!this.api.me()?.capabilities?.illustrations; }
  /** The admin's emergency stop shows up in /api/me as capabilities.ai = false: every AI control closes with it. */
  aiOn() { return this.api.me()?.capabilities?.ai !== false; }
  /** A locked account reads what it already has, but the AI controls close here as well as on the server. */
  locked() { return this.api.me()?.access?.state === 'locked'; }
  lockReason() {
    const r = this.api.me()?.access?.reason;
    const ar: Record<string, string> = { trial_ended: 'الفترة التجريبية خلصت.', subscription_ended: 'الاشتراك خلص.', admin: 'الإدارة وقفت الحساب.', phone_unverified: 'رقم الموبايل لسه ما اتأكدش.', deleted: 'الحساب متمسح.' };
    return ar[r ?? ''] ?? 'الوصول متوقف دلوقتي.';
  }
  intentLabel(i: string) { return INTENT_LABEL[i] ?? i; }
  nextHint = signal<{ concept: string; reason: string; level: string } | null>(null);
  reasonText(r: string) { if (this.prefs.lang() === 'en') return ({ never_seen: 'not started yet', missed_recently: 'missed recently', due_for_review: 'due for review', all_caught_up: 'all reviewed' } as Record<string, string>)[r] ?? r; return ({ never_seen: 'لسه ما بدأتش فيه', missed_recently: 'غلطت فيه قريب', due_for_review: 'جه ميعاد مراجعته', all_caught_up: 'كل حاجة متراجعة' } as Record<string, string>)[r] ?? r; }
  levelText(l: string) { if (this.prefs.lang() === 'en') return ({ foundation: 'foundation', application: 'application', challenge: 'challenge' } as Record<string, string>)[l] ?? l; return ({ foundation: 'أساسي', application: 'تطبيق', challenge: 'تحدي' } as Record<string, string>)[l] ?? l; }
  async mark(c: string, ok: boolean) { this.prog.set(await this.api.mark(+this.id(), c, ok)); await this.refreshNext(); }
  async refreshNext() { try { this.nextHint.set((await this.api.next(+this.id())).next); } catch { this.nextHint.set(null); } }
  emp = signal<Emphasis | null>(null); exams = signal<ExamCard[]>([]); exTitle = ''; exLect = ''; exBody = ''; exErr = signal(''); exBusy = signal(false);
  async loadExams() { try { const [e, l] = await Promise.all([this.api.emphasis(+this.id()), this.api.exams()]); this.emp.set(e); this.exams.set(l.filter(x => x.subject_id === this.d()?.subject_id)); } catch { /* keep last */ } }
  async addExam() {
    this.exErr.set(''); this.exBusy.set(true);
    try { await this.api.addExam({ subject_id: this.d()!.subject_id, title: this.exTitle, lecturer: this.exLect, body: this.exBody }); this.exTitle = this.exLect = this.exBody = ''; await this.loadExams(); await this.api.refresh(); }
    catch (e) { this.exErr.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.exBusy.set(false);
  }
  async dropExam(x: ExamCard) { await this.api.deleteExam(x.id); await this.loadExams(); await this.api.refresh(); }
  pickTab(id: string) { this.tab.set(id); if (id === 'exams') this.loadExams(); }
  xlang = signal<string>((() => { try { const v = localStorage.getItem('nb.xlang'); return v === 'en' || v === 'ar' || v === 'egy' ? v : ''; } catch { return ''; } })());
  setXlang(v: string) { this.xlang.set(v); try { localStorage.setItem('nb.xlang', v); } catch { /* ignore */ } }
  xname() { return ({ en: 'English', ar: 'العربية الفصحى', egy: 'العامية المصرية' } as Record<string, string>)[this.xlang()] ?? ''; }
  gen(i: number) { return this.d()?.pack?.lang_sections?.[this.xlang()]?.[String(i)] ?? null; }
  async explainIn(i: number): Promise<boolean> {
    this.err.set(''); this.asking.set(true); let ok = false;
    try {
      const a = await this.api.explain(+this.id(), i, this.xlang());
      if (a.abstained) { this.err.set(this.prefs.lang() === 'en' ? 'The lecture text does not support an explanation of this part, so none was made.' : 'نص المحاضرة مش كفاية يدعم شرح الجزء ده، فمعملتش شرح.'); }
      else {
        const x = this.d(); if (x?.pack) { const ls = { ...(x.pack.lang_sections ?? {}) }; ls[a.lang] = { ...(ls[a.lang] ?? {}), [String(i)]: { text: a.content, cites: a.cites } }; this.d.set({ ...x, pack: { ...x.pack, lang_sections: ls } }); }
        ok = true;
      }
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.asking.set(false); return ok;
  }
  async explainAll() { const n = this.d()?.pack?.explanation.length ?? 0; for (let i = 0; i < n; i++) { if (this.gen(i)) continue; if (!await this.explainIn(i)) break; } }
  termCard = signal<{ term: string; sentence: string; ref: number } | null>(null);
  /** A term chip shows the reference sentence behind it; the same chip again closes it. */
  showTerm(tm: { term: string; sentence: string; ref: number }) { const cur = this.termCard(); this.termCard.set(cur && cur.term === tm.term ? null : tm); }
  /** «بسّطها أكتر»: a second pass over the same references. A sentence that leaves its reference is dropped server-side. */
  async simplifyMore(m: Msg) {
    this.err.set(''); this.termCard.set(null); this.asking.set(true);
    try {
      const a = await this.api.simplifySourced(+this.id(), m.id, this.xlang());
      if (a.abstained) { this.err.set('مقدرتش أبسطها من غير ما أخرج عن المرجع، فسيبتها زي ما هي.'); }
      else { this.msgs.update(list => [...list, { ...a, role: 'assistant' }]); }
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.asking.set(false);
  }
  checkConcept = signal<string | null>(null);
  async unclear(i: number) {
    this.err.set(''); this.asking.set(true); this.checkConcept.set(null);
    try {
      const a = await this.api.clarify(+this.id(), i, this.xlang());
      this.msgs.update(m => [...m, { ...a, role: 'assistant' }]); this.tab.set('ask');
      if (a.concept && !a.abstained) this.checkConcept.set(a.concept);
      this.prog.set(await this.api.progress(+this.id())); await this.refreshNext();
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.asking.set(false);
  }
  async checkNow(c: string) { this.checkConcept.set(null); this.tab.set('prog'); await this.startQuiz(c); }
  seg(n: number) { this.ref.set(null); this.shown.set(n); setTimeout(() => document.getElementById('passage')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50); }
  async ngOnInit() { await this.load(); this.poll(); }
  ngOnDestroy() { clearTimeout(this.t); }
  private poll() { this.t = setTimeout(async () => { if (this.busy()) await this.load(); this.poll(); }, 3000); }
  chats = signal<{ id: number; title: string; count: number }[]>([]); chatActive = signal(0); naming = signal<'' | 'new' | 'rename'>(''); nameVal = ''; chatErr = signal('');
  chatExport() { return this.api.chatExportUrl(+this.id(), this.chatActive()); }
  private applyChats(c: { active: number; chats: { id: number; title: string; count: number }[] }) { this.chats.set(c.chats); this.chatActive.set(c.active); this.mode.set(this.savedMode()); this.srcs.set(this.savedSrcs()); }
  private modeKey() { return `nb-mode-${this.id()}-${this.chatActive()}`; }
  private savedMode(): 'sources' | 'web' | 'sourced' { try { const v = localStorage.getItem(this.modeKey()); return v === 'web' ? 'web' : v === 'sourced' ? 'sourced' : 'sources'; } catch { return 'sources'; } }
  private srcKey() { return `nb-srcs-${this.id()}-${this.chatActive()}`; }
  private savedSrcs(): number[] { try { const v = JSON.parse(localStorage.getItem(this.srcKey()) ?? '[]'); return Array.isArray(v) ? v.filter((x: unknown) => typeof x === 'number') : []; } catch { return []; } }
  toggleSrc(id: number) { const cur = this.srcs(); const next = cur.includes(id) ? cur.filter(x => x !== id) : [...cur, id].slice(0, 4); this.srcs.set(next); try { localStorage.setItem(this.srcKey(), JSON.stringify(next)); } catch { /* not remembered */ } }
  async loadSources() { if (this.others().length) return; try { this.others.set((await this.api.lectures()).filter(x => x.id !== +this.id() && x.status === 'ready').map(x => ({ id: x.id, title: x.title }))); } catch { /* picker stays empty */ } }
  async segRef(r: { lecture_id: number; n: number; title: string }) {
    if (r.lecture_id === +this.id()) { this.ref.set(null); this.seg(r.n); return; }
    try { const d = await this.api.lecture(r.lecture_id); const sg = d.segments?.find(x => x.n === r.n); this.shown.set(0);
      this.ref.set({ title: r.title, text: sg?.text ?? 'المقطع مش متاح.', n: r.n, time: sg?.t == null ? null : `${Math.floor(sg.t / 60)}:${String(sg.t % 60).padStart(2, '0')}` });
      setTimeout(() => document.getElementById('passage')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50); } catch { this.err.set('مقدرتش أفتح المقطع دلوقتي.'); } }
  setMode(m: 'sources' | 'web' | 'sourced') { this.mode.set(m); try { localStorage.setItem(this.modeKey(), m); } catch { /* private mode: the choice just is not remembered */ } }
  async loadChats() { try { this.applyChats(await this.api.chats(+this.id())); } catch { /* the lecture view still works without the chat list */ } }
  async openChat(e: Event) { const id = +(e.target as HTMLSelectElement).value; this.chatErr.set(''); try { this.applyChats(await this.api.openChat(+this.id(), id)); this.msgs.set((await this.api.chatMessages(+this.id(), id)).chat); } catch { this.chatErr.set('مقدرتش أفتح المحادثة.'); } }
  startName(k: 'new' | 'rename') { this.naming.set(k); this.nameVal = k === 'rename' ? (this.chats().find(c => c.id === this.chatActive())?.title ?? '') : ''; }
  async saveName() {
    const t = this.nameVal.trim(); if (!t) { this.chatErr.set('اكتب اسم للمحادثة.'); return; } this.chatErr.set('');
    try {
      if (this.naming() === 'new') { this.applyChats(await this.api.newChat(+this.id(), t)); this.msgs.set([]); }
      else this.applyChats(await this.api.renameChat(+this.id(), this.chatActive(), t));
      this.naming.set('');
    } catch { this.chatErr.set('معرفتش أحفظ الاسم.'); }
  }
  async dropChat() { if (!confirm(this.chatActive() ? 'تمسح المحادثة دي بكل رسايلها؟' : 'تفضّي المحادثة الأساسية؟')) return; this.chatErr.set(''); try { this.applyChats(await this.api.deleteChat(+this.id(), this.chatActive())); this.msgs.set((await this.api.chatMessages(+this.id(), this.chatActive())).chat); } catch { this.chatErr.set('معرفتش أمسح المحادثة.'); } }
  async load() { try { const x = await this.api.lecture(+this.id()); this.d.set(x); this.msgs.set(x.chat); this.loadChats(); if (x.pack) { this.prog.set(await this.api.progress(+this.id())); await this.refreshNext(); } } catch { this.router.navigate(['/الرئيسية']); } }
  async rate(m: Msg, rating: string) { try { await this.api.rate(m.id, rating, rating === 'down' ? 'wrong' : ''); this.msgs.update(a => a.map(x => x.id === m.id ? { ...x, rating } : x)); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); } }
  /** A numbered reference on a sourced answer: your own lecture segment, or the approved source it came from. */
  openRef(m: Msg, number: number) {
    const s = (m.sources ?? []).find(x => x.number === number); if (!s) return;
    if (s.kind === 'lecture' && s.lecture_id) { void this.segRef({ lecture_id: s.lecture_id, n: s.n ?? 0, title: s.title }); return; }
    if (s.url) window.open(s.url, '_blank', 'noopener');
  }
  async ask() {
    const text = this.q.trim(); this.q = ''; this.err.set(''); this.asking.set(true); this.lastQ.set(text);
    this.msgs.update(m => [...m, { id: -Date.now(), role: 'user', content: text, cites: [], abstained: false }]);
    try {
      const md = this.mode();
      if (md === 'sourced') {
        const s = await this.api.askSourced(+this.id(), text, this.xlang());
        this.msgs.update(m => [...m, { ...s, role: 'assistant' }]);
        this.asking.set(false);
        return;
      }
      const a = await this.api.ask(+this.id(), text, this.xlang(), md, md === 'sources' ? this.srcs() : []); this.msgs.update(m => [...m, { ...a, role: 'assistant' }]);
      if (a.action === 'quiz' && a.concept) { this.tab.set('prog'); this.asking.set(false); await this.startQuiz(a.concept); return; }
    }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    this.asking.set(false);
  }
  /** The failed question is kept, so the retry re-sends the same words instead of an empty box. */
  retryAsk() { if (this.asking()) return; this.q = this.lastQ(); if (this.q.trim()) this.ask(); }
  /** The question a follow-up button belongs to. The answer is not always right after the user turn (a greeting line, an
   *  abstain line, two answers in a row), so walk back to the nearest question instead of assuming i-1: that assumption
   *  made the button look dead, with no request and no message. */
  private prevQuestion(i: number): string {
    for (let j = i - 1; j >= 0; j--) { const m = this.msgs()[j]; if (m && m.role === 'user' && m.content.trim()) return m.content; }
    return '';
  }
  private followUpBlocked(): boolean {
    if (!this.aiOn()) { this.err.set('الذكاء الاصطناعي متوقف مؤقتًا، فمش هينفع أبعت طلب دلوقتي. النص والملخصات المحفوظة لسه متاحة.'); return true; }
    return false;
  }
  async moreFromWeb(i: number) {
    const q = this.prevQuestion(i);
    this.err.set('');
    if (!q) { this.err.set('مش لاقي السؤال اللي الإجابة دي بتاعته. اكتب سؤالك في الخانة تحت وجرّب تاني.'); return; }
    if (this.followUpBlocked()) return;
    this.asking.set(true);
    try { const a = await this.api.ask(+this.id(), q, this.xlang(), 'web'); this.msgs.update(m => [...m, { ...a, role: 'assistant' }]); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    finally { this.asking.set(false); }
  }
  async askExternal(i: number) {
    const q = this.prevQuestion(i);
    this.err.set('');
    if (!q) { this.err.set('مش لاقي السؤال اللي الإجابة دي بتاعته. اكتب سؤالك في الخانة تحت وجرّب تاني.'); return; }
    if (this.followUpBlocked()) return;
    this.asking.set(true);
    try { const a = await this.api.askExternal(+this.id(), q); this.msgs.update(m => [...m, { ...a, role: 'assistant' }]); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.'); }
    finally { this.asking.set(false); }
  }
  async del() { if (confirm('مسح المحاضرة نهائيًا؟')) { await this.api.remove(+this.id()); this.router.navigate(['/الرئيسية']); } }
}
