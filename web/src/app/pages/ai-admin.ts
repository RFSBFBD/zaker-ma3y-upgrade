import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api, ApiError } from '../api';
import { T } from '../i18n';

export interface Prov { id: number; name: string; kind: string; base_url: string; model: string; account_id: string; enabled: boolean; role: string; key: string; priority?: number; weight?: number; daily_requests?: number; daily_tokens?: number; trains_on_data?: boolean | null; trains_on_data_effective?: boolean }
export interface Route { provider_id: number | null; model: string }
export interface PresetCell { provider_id: number | null; name: string | null; tier: number | null }
export interface PresetView { recommended: Record<string, PresetCell>; current: Record<string, PresetCell>; auto: boolean; providers: number }
const TASKS: [string, string, string][] = [
  ['summary', 'تلخيص المحاضرات', 'Lecture summaries'], ['explain', 'الشرح', 'Explanations'], ['qa', 'أسئلة وأجوبة', 'Q&A'], ['quiz', 'توليد الاختبارات', 'Quiz generator'],
  ['flashcards', 'البطاقات', 'Flashcards'], ['concept_map', 'خرائط المفاهيم', 'Concept maps'], ['video', 'تحليل الفيديو', 'Video analysis'], ['convert', 'تحويل المحاضرات المرفوعة (صور وصوت)', 'Lecture conversion (photos, audio)'], ['admin', 'مهام الإدارة', 'Admin tasks'],
];

/** Admin-only AI Management. The API key is typed here once, sent over the session to the backend, stored encrypted, and shown back only as the last 4 characters. */
@Component({
  selector: 'ai-admin-page',
  imports: [FormsModule, T],
  styles: [`
    .row{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;padding:.6rem 0;border-top:1px solid var(--line)}
    .row:first-of-type{border-top:0}
    input,select{border:1.5px solid var(--line);border-radius:10px;padding:.4rem;min-height:40px;max-width:100%}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(11rem,1fr));gap:.5rem;margin:.5rem 0}
    .pill2{border-radius:99px;padding:.1rem .6rem;font-size:.75rem;border:1.5px solid var(--line)}
    .warn{color:var(--bad)}
    table{width:100%;border-collapse:collapse;font-size:.85rem} td,th{padding:.3rem .4rem;border-top:1px solid var(--line);text-align:start}
    /* On a phone eight columns cannot fit: the router tables scroll sideways instead of breaking words in half. */
    .tablewrap{overflow-x:auto;-webkit-overflow-scrolling:touch}
    .tablewrap table{min-width:44rem}
    .tablewrap.narrow table{min-width:26rem}
    #rtwrap-hint{display:none}
    @media (max-width:640px){ #rtwrap-hint{display:block} }
    .tablewrap th,.tablewrap td{white-space:nowrap}
    .grid input[type=checkbox]{width:1.4rem;height:1.4rem;accent-color:var(--teal,#0f766e)}
  `],
  template: `
  <h1>{{ 'إدارة الذكاء الاصطناعي' | t:'AI Management' }}</h1>
  <p class="muted small">{{ 'المفاتيح بتتخزن مشفرة على السيرفر وبتظهر آخر 4 حروف بس. مفيش مفتاح بيوصل لمتصفح الطالب.' | t:'Keys are stored encrypted on the server and only the last 4 characters are shown. No key ever reaches a student browser.' }}</p>
  @if (!canStore()) { <p class="warn" role="alert" id="nokey">{{ 'مفتاح التشفير الرئيسي (MSP_SECRET_KEY) مش متظبط على السيرفر، فمش هينفع تحفظ مفاتيح لسه.' | t:'The server master secret (MSP_SECRET_KEY) is not set, so keys cannot be saved yet.' }}</p> }
  @if (err()) { <p class="warn" role="alert" id="err">{{ err() }}</p> }
  @if (msg()) { <p role="status" id="msg">{{ msg() }}</p> }

  @for (a of alerts(); track $index) {
    <p class="warn" role="status" [attr.data-alert]="a.code">{{ alertText(a) }}</p>
  }

  <section class="card" id="emergency" style="margin-top:1rem"><h2>{{ 'إيقاف طارئ' | t:'Emergency stop' }}</h2>
    <p class="small muted">{{ 'بيقفل الـAI كله فورًا من غير ما يلمس المفاتيح ولا الحدود ولا التوجيه. نفس الزرار بيرجّعه.' | t:'Stops all AI at once without touching keys, limits or routing. The same button turns it back on.' }}</p>
    <div class="row">
      <span class="pill2" [class.warn]="aiOn() !== '1'" id="emstate">{{ aiOn() === '1' ? ('شغال' | t:'Running') : ('واقف' | t:'Stopped') }}</span>
      <input id="emreason" [(ngModel)]="emReason" maxlength="200" [placeholder]="'سبب الإيقاف (اختياري)' | t:'Reason (optional)'">
      <button class="btn small" id="emswitch" (click)="emergency(aiOn() === '1')">{{ aiOn() === '1' ? ('وقّف الـAI مؤقتًا' | t:'Stop AI now') : ('رجّع التشغيل' | t:'Turn AI back on') }}</button>
    </div>
  </section>

  <section class="card" id="provider-usage"><h2>{{ 'استهلاك كل مزود النهارده' | t:'Per-provider usage today' }}</h2>
    @for (q of provUsage(); track q.id) {
      <div class="row" [attr.data-pu]="q.name"><b dir="ltr">{{ q.name }}</b>
        <span class="small" dir="ltr">{{ q.requests_today }}{{ q.daily_requests ? ' / ' + q.daily_requests : '' }} req · {{ q.tokens_today }}{{ q.daily_tokens ? ' / ' + q.daily_tokens : '' }} tok</span>
        @if (q.percent_used !== null) { <span class="pill2">{{ q.percent_used }}%</span> }
        <span class="pill2" [class.warn]="q.status !== 'ok'">{{ statusText(q.status) }}</span>
      </div>
    }
  </section>

  <section class="card" id="providers"><h2>{{ 'المزودين' | t:'Providers' }}</h2>
    @for (p of provs(); track p.id) {
      <div class="row" [attr.data-prov]="p.name">
        <b dir="ltr">{{ p.name }}</b><span class="pill2" dir="ltr">{{ p.kind }}</span><span class="small" dir="ltr">{{ p.model || '-' }}</span>
        <span class="small" dir="ltr">{{ p.key || ('من غير مفتاح' | t:'no key') }}</span>
        <span class="pill2">{{ p.role === 'primary' ? ('أساسي' | t:'Primary') : p.role === 'fallback' ? ('احتياطي' | t:'Fallback') : ('-' | t:'-') }}</span>
        @if (!p.enabled) { <span class="pill2">{{ 'موقوف' | t:'Off' }}</span> }
        <button class="btn small ghost" (click)="role(p, 'primary')" [disabled]="!p.enabled">{{ 'خليه أساسي' | t:'Make primary' }}</button>
        <button class="btn small ghost" (click)="role(p, 'fallback')" [disabled]="!p.enabled">{{ 'خليه احتياطي' | t:'Make fallback' }}</button>
        <button class="btn small ghost" (click)="toggle(p)">{{ p.enabled ? ('وقّف' | t:'Disable') : ('شغّل' | t:'Enable') }}</button>
        <span class="pill2" [class.warn]="p.trains_on_data_effective" [attr.data-trains]="p.trains_on_data_effective">{{ p.trains_on_data_effective ? ('بيتدرّب على البيانات' | t:'Trains on data') : ('مش بيتدرّب' | t:'No training') }}</span>
        <button class="btn small ghost" (click)="trains(p, !p.trains_on_data_effective)">{{ p.trains_on_data_effective ? ('اعتبره آمن' | t:'Mark as safe') : ('اعتبره بيتدرّب' | t:'Mark as training') }}</button>
        <button class="btn small ghost" (click)="test(p)">{{ 'اختبر الاتصال' | t:'Test connection' }}</button>
        <button class="btn small ghost" (click)="edit(p)">{{ 'عدّل' | t:'Edit' }}</button>
        <button class="btn small ghost" (click)="remove(p)">{{ 'امسح' | t:'Delete' }}</button>
      </div>
    } @empty { <p class="muted">{{ 'مفيش مزود متضاف. لحد ما تضيف، بيتستخدم المزود بتاع إعدادات السيرفر (لو موجود).' | t:'No provider added. Until you add one, the server-environment provider is used (if any).' }}</p> }
    <h3>{{ form.id ? ('تعديل مزود' | t:'Edit provider') : ('إضافة مزود' | t:'Add provider') }}</h3>
    <div class="grid">
      <label>{{ 'الاسم' | t:'Name' }}<input id="pn" [(ngModel)]="form.name" maxlength="60" dir="ltr"></label>
      <label>{{ 'النوع' | t:'Type' }}<select id="pk" [(ngModel)]="form.kind"><option value="gemini">Gemini</option><option value="cloudflare">Cloudflare Workers AI</option><option value="openai_compat">OpenAI-compatible</option><option value="openrouter">OpenRouter (المفتاح من البيئة)</option><option value="self_hosted">موديل محلي / self-hosted</option><option value="anthropic">Claude (Anthropic)</option></select></label>
      <label>{{ 'الموديل' | t:'Model' }}<input id="pm" [(ngModel)]="form.model" maxlength="100" dir="ltr"></label>
      <label>Base URL<input id="pu" [(ngModel)]="form.base_url" maxlength="200" dir="ltr" [placeholder]="form.kind === 'openai_compat' ? 'https://openrouter.ai/api/v1' : form.kind === 'self_hosted' ? 'http://127.0.0.1:8000/v1' : 'https://'"></label>
      @if (form.kind === 'cloudflare') { <label>Account ID<input id="pa" [(ngModel)]="form.account_id" maxlength="80" dir="ltr"></label> }
      <label>{{ 'الأولوية (الأقل الأول)' | t:'Priority (lower first)' }}<input id="pp" type="number" min="1" [(ngModel)]="form.priority"></label>
      <label>{{ 'الوزن (توزيع الطلبات بين مفاتيح نفس الأولوية)' | t:'Weight (traffic share among keys at the same priority)' }}<input id="pw" type="number" min="1" [(ngModel)]="form.weight"></label>
      <label>{{ 'حد الطلبات اليومي عند المزود (0 = مجهول)' | t:'Provider daily request limit (0 = unknown)' }}<input id="pdr" type="number" min="0" [(ngModel)]="form.daily_requests"></label>
      <label>{{ 'حد التوكنز اليومي عند المزود (0 = مجهول)' | t:'Provider daily token limit (0 = unknown)' }}<input id="pdt" type="number" min="0" [(ngModel)]="form.daily_tokens"></label>
      <label>{{ 'مفتاح الـAPI' | t:'API key' }}<input id="pkey" type="password" autocomplete="new-password" [(ngModel)]="form.api_key" maxlength="400" dir="ltr" [placeholder]="form.id ? ('سيبه فاضي عشان يفضل القديم' | t:'Leave empty to keep the stored key') : ''"></label>
    </div>
    <div class="row"><button class="btn teal" id="psave" (click)="save()" [disabled]="busy()">{{ 'حفظ' | t:'Save' }}</button>
      @if (form.id) { <button class="btn ghost" (click)="reset()">{{ 'إلغاء' | t:'Cancel' }}</button> }</div>
  </section>

  <section class="card" id="preset" style="margin-top:1rem"><h2>{{ 'التوزيع الموصى به' | t:'Recommended split' }}</h2>
    <p class="small muted">{{ 'المهام الكتيرة (ملخصات، أسئلة، بطاقات، خريطة المحتوى) على الطبقة المجانية أو الموديل المحلي، والشرح والدقة الطبية على المزوّد المدفوع. بيتطبّق لوحده أول ما يبقى فيه مزوّد تاني، ومش بيلمس أي توجيه ظبطته بإيدك.' | t:'The bulk work (summaries, questions, cards, concept map) goes to the free tier or the local model, and explanation and medical accuracy to the paid provider. It applies by itself as soon as a second provider exists, and never touches a route you set by hand.' }}</p>
    <button class="btn ghost" id="previewbtn" (click)="previewPreset()">{{ 'اعرض التوزيع' | t:'Preview the split' }}</button>
    @if (preset(); as pr) {
      <div class="small" id="presetview" style="margin-top:.5rem">
        @for (t of tasks; track t[0]) { <div class="row" [attr.data-ptask]="t[0]"><span style="min-width:9rem">{{ t[1] | t:t[2] }}</span><b dir="ltr">{{ pr.recommended[t[0]]?.name || '-' }}</b><span class="muted" dir="ltr">tier {{ pr.recommended[t[0]]?.tier ?? '-' }}</span>@if (pr.current[t[0]]?.provider_id !== pr.recommended[t[0]]?.provider_id) { <span class="small muted">← {{ 'هيتغير' | t:'will change' }}</span> }</div> }
      </div>
      <button class="btn teal" id="applybtn" (click)="applyPreset()" [disabled]="busy()">{{ 'طبّق التوزيع' | t:'Apply the split' }}</button>
    }
    @if (presetMsg()) { <p class="small" id="presetmsg" role="status">{{ presetMsg() }}</p> }
  </section>

  <section class="card" id="routing" style="margin-top:1rem"><h2>{{ 'توجيه الموديلات لكل مهمة' | t:'Model routing per task' }}</h2>
    @for (t of tasks; track t[0]) {
      <div class="row" [attr.data-task]="t[0]"><span style="min-width:9rem">{{ t[1] | t:t[2] }}</span>
        <select [attr.aria-label]="t[1]" [ngModel]="routes()[t[0]]?.provider_id ?? ''" (ngModelChange)="setRoute(t[0], $event, routes()[t[0]]?.model ?? '')">
          <option value="">{{ 'الأساسي (افتراضي)' | t:'Primary (default)' }}</option>
          @for (p of provs(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }
        </select>
        <input [attr.aria-label]="t[1] + ' model'" dir="ltr" maxlength="100" [ngModel]="routes()[t[0]]?.model ?? ''" (change)="setRoute(t[0], routes()[t[0]]?.provider_id ?? '', $any($event.target).value)" [placeholder]="'موديل (اختياري)' | t:'Model (optional)'">
        <label class="small"><input type="checkbox" [checked]="off(t[0])" (change)="switchOff(t[0], $any($event.target).checked)"> {{ 'وقّف الخدمة دي' | t:'Switch this service off' }}</label>
      </div>
    }
  </section>

  <section class="card" id="limits" style="margin-top:1rem"><h2>{{ 'حدود الطلبة اليومية' | t:'Daily student limits' }}</h2>
    <div class="grid">
      <label>{{ 'أقصى طلبات AI في اليوم لكل طالب (0 = من غير حد)' | t:'Max AI requests per student per day (0 = no limit)' }}<input id="lreq" type="number" min="0" [(ngModel)]="limReq" dir="ltr"></label>
      <label>{{ 'أقصى Tokens في اليوم لكل طالب (0 = من غير حد)' | t:'Max tokens per student per day (0 = no limit)' }}<input id="ltok" type="number" min="0" [(ngModel)]="limTok" dir="ltr"></label>
      <label>{{ 'أقصى طلبات AI في الساعة لكل حساب (0 = من غير حد)' | t:'Max AI requests per account per hour (0 = no limit)' }}<input id="lhour" type="number" min="0" [(ngModel)]="limHour" dir="ltr"></label>
      <label>{{ 'نسبة التنبيه من سقف الساعة (%)' | t:'Alert at this share of the hourly cap (%)' }}<input id="lshare" type="number" min="0" max="100" [(ngModel)]="limShare" dir="ltr"></label>
    </div>
    <button class="btn teal" id="lsave" (click)="saveLimits()">{{ 'حفظ الحدود' | t:'Save limits' }}</button>
    <p class="small muted">{{ 'حد لطالب معين أو إيقاف الـAI عنده: لسه مفيش شاشة، موجود في الـAPI بس.' | t:'Limits or a block for one student: API only so far, no screen yet.' }}</p>
  </section>

  <section class="card" id="router" style="margin-top:1rem"><h2>{{ 'الراوتر: توزيع المهام على المفاتيح' | t:'Router: how work is spread across keys' }}</h2>
    <p class="small muted">{{ 'الراوتر بيختار المفتاح حسب نوع المهمة وصعوبتها وصحة المفتاح وسرعته، ولو المفتاح القائد سكت مفتاح تاني بيبدأ نفس الطلب بالتوازي وأول رد سليم هو اللي يرجع للطالب. كل محاولة بتتحسب بالتوكنز والتكلفة.' | t:'The router picks the key from the kind of task, how heavy it is, and each key health and speed. If the leading key goes quiet, a second key starts the same call in parallel and the first good answer is the one the student gets. Every attempt is counted with its tokens and cost.' }}</p>
    @if (rt()?.keys; as keys) {
      <div class="grid">
        <label>{{ 'الراوتر شغال' | t:'Router on' }}<input id="rton" type="checkbox" [checked]="rt().settings.enabled" (change)="saveRouter({ enabled: $any($event.target).checked })"></label>
        <label>{{ 'السباق بعد (ms، 0 = مقفول)' | t:'Race after (ms, 0 = off)' }}<input id="rtrace" type="number" min="0" max="120000" [value]="rt().settings.race_ms" (change)="saveRouter({ race_ms: +$any($event.target).value })"></label>
        <label>{{ 'أقصى توازي' | t:'Max parallel' }}<input id="rtpar" type="number" min="1" max="16" [value]="rt().settings.max_parallel" (change)="saveRouter({ max_parallel: +$any($event.target).value })"></label>
        <label>{{ 'أقصى طلبات شغالة على مفتاح واحد (0 = مفتوح)' | t:'Max in-flight per key (0 = no cap)' }}<input id="rtcap" type="number" min="0" max="64" [value]="rt().settings.max_inflight_per_key" (change)="saveRouter({ max_inflight_per_key: +$any($event.target).value })"></label>
        <label>{{ 'المزوّد الفري لمين؟' | t:'Free tier for' }}<select id="rtfree" [value]="rt().settings.free_scope" (change)="saveRouter({ free_scope: $any($event.target).value })">
          <option value="general_only">{{ 'شغل من غير محتوى طلبة' | t:'work without student content' }}</option>
          <option value="off">{{ 'مقفول تمامًا' | t:'off' }}</option>
          <option value="all">{{ 'كل حاجة (للتجربة)' | t:'everything (testing)' }}</option>
        </select></label>
      </div>
      <p class="small muted" id="rtwrap-hint">{{ 'على الموبايل اسحب الجدول لليسار عشان تشوف باقي الأعمدة.' | t:'On a phone, swipe the table left to see the other columns.' }}</p>
      <div class="tablewrap"><table id="rtkeys"><tr><th>{{ 'المفتاح' | t:'Key' }}</th><th>{{ 'الطبقة' | t:'Tier' }}</th><th>{{ 'طلبات النهاردة' | t:'Requests today' }}</th><th>Tokens</th><th>{{ 'التكلفة' | t:'Cost' }}</th><th>{{ 'أخطاء' | t:'Errors' }}</th><th>{{ 'متوسط الزمن' | t:'Avg ms' }}</th><th>{{ 'الحالة' | t:'Status' }}</th></tr>
        @for (k of keys; track k.id) { <tr [attr.data-rkey]="k.name"><td dir="ltr">{{ k.name }}</td><td>tier {{ k.tier }}</td><td>{{ k.requests_today || 0 }}</td><td>{{ k.tokens_today || 0 }}</td><td dir="ltr">\${{ k.cost_today_usd || 0 }}</td><td>{{ k.error_rate || 0 }}%</td><td>{{ k.avg_ms || 0 }}</td><td>{{ statusText(k.status) }}</td></tr> }
      </table></div>
      @if (rt().accounts?.length) {
        <h3>{{ 'استهلاك الحسابات النهاردة' | t:'Per account today' }}</h3>
        <div class="tablewrap narrow"><table id="rtaccounts"><tr><th>{{ 'الحساب' | t:'Account' }}</th><th>{{ 'طلبات' | t:'Requests' }}</th><th>Tokens</th><th>{{ 'التكلفة' | t:'Cost' }}</th><th>{{ 'حد الطلبات' | t:'Request limit' }}</th></tr>
          @for (a of rt().accounts; track a.user_id) { <tr [attr.data-racc]="a.user_id"><td>{{ a.name || a.user_id }}</td><td>{{ a.requests_today }}</td><td>{{ a.tokens_today }}</td><td dir="ltr">\${{ a.cost_today_usd }}</td><td>{{ a.limit_requests || ('من غير حد' | t:'no limit') }}</td></tr> }
        </table></div>
      }
      <p class="small muted" id="rtraces">{{ 'سباقات النهاردة' | t:'Races today' }}: {{ rt().races?.started || 0 }} — {{ 'كسبها المفتاح التاني' | t:'won by the second key' }}: {{ rt().races?.second_won || 0 }}</p>
      @if (ans(); as a) {
        <h3>{{ 'نسبة نجاح الإجابة' | t:'Answer success rate' }}</h3>
        <p class="small" id="rtanswers">
          <b dir="ltr">{{ a.quality_rate_pct ?? '—' }}%</b> {{ 'جودة (نجح ÷ (تشغيلات − أعطال منصة))' | t:'quality (ok / (runs - platform failures))' }}
          · <b dir="ltr">{{ a.student_view_rate_pct ?? '—' }}%</b> {{ 'زي ما الطالب شافه (نجح ÷ كل التشغيلات)' | t:'as the student saw it (ok / all runs)' }}
        </p>
        <p class="small muted" id="rtanscounts">{{ 'تشغيلات' | t:'Runs' }}: {{ a.runs }} · {{ 'نجح' | t:'ok' }}: {{ a.ok }} · {{ 'امتنع' | t:'abstained' }}: {{ a.abstain }} · {{ 'أعطال منصة' | t:'platform failures' }}: {{ a.infra }} · {{ 'إعادات محاولة' | t:'retries' }}: {{ a.retried }}</p>
        @if (a.reasonList?.length) {
          <p class="small muted" id="rtansreasons">{{ 'أسباب الامتناع' | t:'Why it abstained' }}:
            @for (r of a.reasonList; track r.reason) { <span dir="ltr">{{ r.reason }} ({{ r.count }})</span> }
          </p>
        }
      }
      @if (routerMsg()) { <p class="small" id="routormsg" role="status">{{ routerMsg() }}</p> }
    }
  </section>

  <section class="card" id="usage" style="margin-top:1rem"><h2>{{ 'الاستهلاك والتكلفة' | t:'Usage and cost' }}</h2>
    @if (usage(); as u) {
      <p>{{ 'النهاردة' | t:'Today' }}: {{ u.today.requests }} {{ 'طلب' | t:'requests' }} · {{ u.today.tokens_in + u.today.tokens_out }} tokens · $<span dir="ltr">{{ u.today.cost_usd }}</span></p>
      <p>{{ 'الشهر' | t:'This month' }}: {{ u.month.requests }} · {{ u.month.tokens_in + u.month.tokens_out }} tokens · $<span dir="ltr">{{ u.month.cost_usd }}</span></p>
      <p id="released-line" class="muted">{{ 'طلبات اتبعتت للموديل واتلغت أو اترفضت بعد الرد (استهلكت من الحصة المجانية ومش محسوبة في الأرقام اللي فوق)' | t:'Requests sent to the model then failed or refused after the reply (they use free-tier quota and are NOT counted above)' }}: {{ 'النهاردة' | t:'today' }} {{ u.today.released_or_failed }} · {{ 'الشهر' | t:'month' }} {{ u.month.released_or_failed }}</p>
      @if (u.latency.length) { <table><tr><th>{{ 'المزود' | t:'Provider' }}</th><th>{{ 'نداءات' | t:'Calls' }}</th><th>{{ 'متوسط الزمن (ms)' | t:'Avg ms' }}</th><th>OK</th></tr>
        @for (l of u.latency; track l.provider) { <tr><td dir="ltr">{{ l.provider }}</td><td>{{ l.calls }}</td><td>{{ l.avg_ms }}</td><td>{{ l.ok }}</td></tr> }</table> }
      @if (u.by_service.length) { <h3>{{ 'حسب الخدمة' | t:'By service' }}</h3><table>@for (s of u.by_service; track s.key) { <tr><td dir="ltr">{{ s.key }}</td><td>{{ s.requests }}</td><td>{{ s.tokens }} tokens</td><td dir="ltr">\${{ s.cost_usd }}</td></tr> }</table> }
      @if (u.recent_errors.length) { <h3>{{ 'آخر الأخطاء' | t:'Recent errors' }}</h3><table>@for (e of u.recent_errors; track $index) { <tr><td dir="ltr">{{ e.task }}</td><td dir="ltr">{{ e.provider }}</td><td dir="ltr">{{ e.error }}</td><td>{{ e.ms }} ms</td></tr> }</table> }
      @if (!u.month.requests && !u.latency.length) { <p class="muted">{{ 'مفيش استهلاك لسه.' | t:'No usage yet.' }}</p> }
    }
  </section>`,
})
export class AiAdminPage implements OnInit {
  private api = inject(Api);
  tasks = TASKS;
  provs = signal<Prov[]>([]); routes = signal<Record<string, Route>>({}); canStore = signal(true);
  rt = signal<any>(null); routerMsg = signal(''); ans = signal<any>(null);
  usage = signal<any>(null); alerts = signal<{ code: string; provider?: string; age_days?: number; percent_used?: number | null; student?: string; requests_last_hour?: number; requests_last_minute?: number; cap?: number; limit_per_minute?: number }[]>([]); provUsage = signal<any[]>([]);
  err = signal(''); msg = signal(''); busy = signal(false);
  settings: Record<string, string> = {}; limReq = 0; limTok = 0; limHour = 60; limShare = 80;
  emReason = ''; aiOn = signal('1');
  form: { id: number | null; name: string; kind: string; model: string; base_url: string; account_id: string; api_key: string; enabled: boolean; priority: number; weight: number; daily_requests: number; daily_tokens: number } = this.blank();
  private blank() { return { id: null, name: '', kind: 'gemini', model: '', base_url: '', account_id: '', api_key: '', enabled: true, priority: 100, weight: 100, daily_requests: 0, daily_tokens: 0 }; }
  reset() { this.form = this.blank(); }
  async ngOnInit() { await this.load(); }
  async load() {
    try {
      const r: any = await this.api.admin('GET', '/ai/providers');
      const u: any = await this.api.admin('GET', '/ai/usage');
      const o: any = await this.api.admin('GET', '/overview'); this.settings = o.settings ?? {};
      const d = o.setting_defaults ?? {}; this.limReq = +(this.settings['ai_daily_requests_per_student'] ?? d['ai_daily_requests_per_student'] ?? 0); this.limTok = +(this.settings['ai_daily_tokens_per_student'] ?? d['ai_daily_tokens_per_student'] ?? 0);
      this.limHour = +(this.settings['ai_hourly_requests_per_student'] ?? d['ai_hourly_requests_per_student'] ?? 60); this.limShare = +(this.settings['ai_alert_share_pct'] ?? d['ai_alert_share_pct'] ?? 80);
      this.offs = Object.fromEntries(TASKS.map(t => [t[0], (this.settings['ai_off_' + t[0]] ?? d['ai_off_' + t[0]] ?? '0') === '1']));
      // plain fields are assigned first; the signals last, because setting a signal is what re-renders the page
      this.aiOn.set(u.ai_enabled ?? '1'); this.usage.set(u); this.provUsage.set(u.providers ?? []); this.alerts.set(u.alerts); this.canStore.set(r.can_store_keys); this.routes.set(r.routes); this.provs.set(r.providers);
      await this.loadRouter();
    } catch (e) { this.fail(e); }
  }
  /** The router panel is its own request: a router endpoint that is not deployed yet must not blank the page. */
  async loadRouter() {
    try { this.rt.set(await this.api.admin('GET', '/ai/router')); } catch { this.rt.set(null); }
    // The answer success rate comes from the rows the pipeline itself writes, so this panel and any measurement agree.
    try { const a: any = await this.api.admin('GET', '/ai/router/answers'); a.reasonList = Object.entries(a.reasons ?? {}).map(([reason, count]) => ({ reason, count })); this.ans.set(a); }
    catch { this.ans.set(null); }
  }
  async saveRouter(patch: object) {
    this.routerMsg.set('');
    try { const settings = await this.api.admin('PUT', '/ai/router/settings', patch); this.rt.set({ ...(this.rt() ?? {}), settings }); this.routerMsg.set('اتحفظ.'); }
    catch (e) { this.routerMsg.set(e instanceof ApiError && e.code === 'light_above_heavy' ? 'حد «خفيف» لازم يكون أقل من «تقيل».' : 'معرفناش نحفظ إعداد الراوتر.'); }
  }
  alertText(a: { code: string; provider?: string; age_days?: number; percent_used?: number | null; student?: string; requests_last_hour?: number; requests_last_minute?: number; cap?: number; limit_per_minute?: number; resets_at?: string | null }): string {
    const n = a.provider ?? '';
    switch (a.code) {
      case 'rotate_key': return 'غيّر مفتاح ' + n + ' (' + a.age_days + ' يوم)';
      case 'provider_warning': return 'المزود ' + n + ' وصل ' + a.percent_used + '% من حده اليومي. جهّز مفتاح تاني قبل ما يخلص.';
      case 'provider_out': return 'المزود ' + n + ' خلص حده اليومي. الطلبات بتروح للمزود اللي بعده.';
      case 'provider_cooling_down': return 'المزود ' + n + ' واقف مؤقتاً (حد أو مفتاح مرفوض). الطلبات بتروح للمزود اللي بعده.';
      case 'provider_quota_exhausted': return 'المزود ' + n + ' خلصت حصته المجانية. هيرجع ' + (a.resets_at ? new Date(a.resets_at).toLocaleString('ar-EG') : 'لما المزود يجدّد الحصة') + '. الطلبات بتروح للمزود اللي بعده والطالب مش بيشوف خطأ.';
      case 'all_providers_exhausted': return 'كل المزودين خلصوا أو واقفين. الطلاب هيشوفوا رسالة "جرّب كمان شوية". أضف مفتاح جديد.';
      case 'no_backup_provider': return 'عندك مزود واحد بس (' + n + '). ضيف مزود احتياطي عشان التبديل التلقائي يشتغل.';
      case 'student_hourly_near_cap': return 'الحساب ' + (a.student || '') + ' قرّب من سقف الساعة: ' + a.requests_last_hour + '/' + a.cap + '.';
      case 'student_hourly_at_cap': return 'الحساب ' + (a.student || '') + ' وصل سقف الساعة (' + a.requests_last_hour + '/' + a.cap + ') — طلباته بترفض لحد ما الساعة تعدي.';
      case 'student_burst': return 'معدل شاذ: الحساب ' + (a.student || '') + ' عمل ' + a.requests_last_minute + ' طلب في دقيقة (الحد ' + a.limit_per_minute + ').';
      default: return 'الصرف اليومي عدى 80% من السقف';
    }
  }
  statusText(s: string) { return ({ ok: 'تمام', warning: 'قرّب يخلص', out: 'خلص', cooling_down: 'واقف مؤقتاً', quota_exhausted: 'خلصت حصته' } as Record<string, string>)[s] ?? s; }
  offs: Record<string, boolean> = {};
  off(t: string) { return !!this.offs[t]; }
  private fail(e: unknown) { this.err.set(e instanceof ApiError ? this.map(e.code) : 'حصل خطأ. جرب تاني.'); }
  private map(c: string) { return ({ name_taken: 'الاسم ده مستخدم.', base_url_must_be_https: 'الرابط لازم يبدأ بـ https.', base_url_required: 'الرابط مطلوب للنوع ده.', secret_key_not_configured: 'مفتاح التشفير الرئيسي مش متظبط على السيرفر.', provider_disabled: 'المزود موقوف.' } as Record<string, string>)[c] ?? 'حصل خطأ: ' + c; }
  preset = signal<PresetView | null>(null); presetMsg = signal('');
  /** Preview first, write on the second press: the admin sees where every task would go before anything changes. */
  async previewPreset() {
    this.presetMsg.set('');
    try { this.preset.set(await this.api.admin<PresetView>('GET', '/ai/preset')); }
    catch { this.presetMsg.set('مقدرناش نجيب التوزيع دلوقتي. جرّب تاني.'); }
  }
  async applyPreset() {
    this.busy.set(true); this.presetMsg.set('');
    try {
      this.preset.set(await this.api.admin<PresetView>('POST', '/ai/preset'));
      this.presetMsg.set('اتطبّق: المهام الكتيرة على الطبقة المجانية أو الموديل المحلي، والشرح والدقة الطبية على المزوّد المدفوع.');
      await this.load();
    } catch (e) {
      this.presetMsg.set(e instanceof ApiError && e.code === 'no_provider' ? 'ضيف مزوّد واحد على الأقل الأول.' : 'معرفناش نطبّق التوزيع.');
    } finally { this.busy.set(false); }
  }
  edit(p: Prov) { this.form = { id: p.id, name: p.name, kind: p.kind, model: p.model, base_url: p.base_url, account_id: p.account_id, api_key: '', enabled: p.enabled, priority: p.priority ?? 100, weight: p.weight ?? 100, daily_requests: p.daily_requests ?? 0, daily_tokens: p.daily_tokens ?? 0 }; }
  async save() {
    this.err.set(''); this.msg.set(''); this.busy.set(true);
    try {
      const f = this.form; const body = { name: f.name, kind: f.kind, model: f.model, base_url: f.base_url, account_id: f.account_id, api_key: f.api_key, enabled: f.enabled, priority: +f.priority || 100, weight: +f.weight || 100, daily_requests: +f.daily_requests || 0, daily_tokens: +f.daily_tokens || 0 };
      if (f.id) await this.api.admin('PUT', `/ai/providers/${f.id}`, body); else await this.api.admin('POST', '/ai/providers', body);
      this.reset(); this.msg.set('اتحفظ.'); await this.load();
    } catch (e) { this.fail(e); } finally { this.busy.set(false); }   // the typed key is dropped from the form either way
  }
  async toggle(p: Prov) { await this.put(p, { ...p, api_key: '', enabled: !p.enabled }); }
  private async put(p: Prov, b: object) { this.err.set(''); try { await this.api.admin('PUT', `/ai/providers/${p.id}`, b); await this.load(); } catch (e) { this.fail(e); } }
  async trains(p: Prov, value: boolean) { this.err.set(''); try { await this.api.admin('PUT', `/ai/providers/${p.id}/trains_on_data`, { trains_on_data: value }); await this.load(); } catch (e) { this.fail(e); } }
  async role(p: Prov, role: string) { this.err.set(''); try { await this.api.admin('PUT', `/ai/providers/${p.id}/role`, { role }); await this.load(); } catch (e) { this.fail(e); } }
  async remove(p: Prov) { if (!confirm('تمسح المزود ' + p.name + '؟')) return; try { await this.api.admin('DELETE', `/ai/providers/${p.id}`); await this.load(); } catch (e) { this.fail(e); } }
  async test(p: Prov) {
    this.err.set(''); this.msg.set('');
    try { const r: any = await this.api.admin('POST', `/ai/providers/${p.id}/test`); this.msg.set(r.ok ? p.name + ': الاتصال شغال.' : p.name + ': فشل (' + r.reason + ').'); await this.load(); } catch (e) { this.fail(e); }
  }
  async setRoute(task: string, provider: unknown, model: string) {
    this.err.set('');
    try { await this.api.admin('PUT', `/ai/routes/${task}`, { provider_id: provider === '' || provider === null ? null : +(provider as string), model: model ?? '' }); await this.load(); } catch (e) { this.fail(e); }
  }
  async switchOff(task: string, on: boolean) { this.err.set(''); try { await this.api.admin('PUT', '/settings', { values: { ['ai_off_' + task]: on ? '1' : '0' } }); await this.load(); } catch (e) { this.fail(e); } }
  async emergency(off: boolean) {
    if (off && !confirm('توقف الـAI لكل الطلبة دلوقتي؟')) return;
    this.err.set(''); this.msg.set('');
    try { await this.api.admin('POST', '/ai/emergency', { off, reason: this.emReason }); this.msg.set(off ? 'الـAI اتوقف مؤقتًا.' : 'الـAI رجع يشتغل.'); this.emReason = ''; await this.load(); } catch (e) { this.fail(e); }
  }
  async saveLimits() {
    this.err.set(''); this.msg.set('');
    try { await this.api.admin('PUT', '/settings', { values: { ai_daily_requests_per_student: String(Math.max(0, +this.limReq || 0)), ai_daily_tokens_per_student: String(Math.max(0, +this.limTok || 0)), ai_hourly_requests_per_student: String(Math.max(0, +this.limHour || 0)), ai_alert_share_pct: String(Math.min(100, Math.max(0, +this.limShare || 0))) } }); this.msg.set('اتحفظت الحدود.'); await this.load(); } catch (e) { this.fail(e); }
  }
}

