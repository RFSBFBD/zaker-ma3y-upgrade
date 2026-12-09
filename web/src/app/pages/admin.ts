import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { Api, ApiError, mb } from '../api';
import { Prefs, T } from '../i18n';

const LABELS_EN: Record<string, string> = {
  trial_days: 'Trial days', trial_max_subjects: 'Subjects in trial', trial_total_recording_min: 'Total recording minutes in trial',
  trial_per_recording_min: 'Max recording length in trial (min)', trial_chat_questions: 'Chat questions in trial',
  ai_daily_requests_global: 'Daily AI requests, whole platform (0 = no cap)', ai_daily_requests_per_student: 'Daily AI requests per student (0 = no cap)', ai_daily_tokens_per_student: 'Daily AI tokens per student (0 = no cap)',
  daily_global_budget_usd: 'Daily spend cap, all users ($)', user_daily_budget_usd: 'Daily spend cap per student ($)',
  approval_cost_threshold_usd: 'Any operation costing more waits for approval ($)', max_llm_calls_per_run: 'Max AI calls per run',
  max_steps_per_run: 'Max steps per run', max_upload_mb: 'Max upload size (MB)', default_quota_mb: 'Default storage per student (MB)',
  temp_quota_mb: 'Temporary files storage (MB)', failed_retention_hours: 'Keep failed files (hours)',
  abandoned_upload_hours: 'Keep unfinished uploads (hours)', whatsapp_number: 'WhatsApp number for unlocking', require_phone_verification: 'Require phone confirmation for new signups (1 = yes, 0 = no)',
};
const LABELS: Record<string, string> = {
  trial_days: 'أيام التجربة', trial_max_subjects: 'عدد المواد في التجربة', trial_total_recording_min: 'إجمالي دقائق التسجيل في التجربة',
  trial_per_recording_min: 'أقصى طول للتسجيل في التجربة (دقيقة)', trial_chat_questions: 'أسئلة الشات في التجربة',
  ai_daily_requests_global: 'طلبات الذكاء الاصطناعي اليومية للمنصة كلها (0 = من غير حد)', ai_daily_requests_per_student: 'طلبات الذكاء الاصطناعي اليومية للطالب (0 = من غير حد)', ai_daily_tokens_per_student: 'استهلاك الذكاء الاصطناعي اليومي للطالب بالـ tokens (0 = من غير حد)',
  daily_global_budget_usd: 'سقف الصرف اليومي الكلي ($)', user_daily_budget_usd: 'سقف الصرف اليومي للطالب ($)',
  approval_cost_threshold_usd: 'أي عملية أغلى من ده تستنى موافقتك ($)', max_llm_calls_per_run: 'أقصى نداءات ذكاء اصطناعي في التشغيل',
  max_steps_per_run: 'أقصى خطوات في التشغيل', max_upload_mb: 'أقصى حجم رفع (م.ب)', default_quota_mb: 'المساحة الافتراضية للطالب (م.ب)',
  temp_quota_mb: 'مساحة الملفات المؤقتة (م.ب)', failed_retention_hours: 'مدة الاحتفاظ بملف فشل (ساعة)',
  abandoned_upload_hours: 'مدة الاحتفاظ برفع ناقص (ساعة)', whatsapp_number: 'رقم واتساب لفتح الحساب', require_phone_verification: 'تأكيد رقم الموبايل للتسجيل الجديد (1 = أيوه، 0 = لأ)',
};

@Component({
  selector: 'admin-page',
  imports: [FormsModule, RouterLink, RouterLinkActive, T],
  styles: [`
    .item{display:grid;gap:.35rem;padding:.85rem 0;border-top:1px solid var(--line)} .item:first-of-type{border-top:0}
    .nm{font-weight:700} label.chk{display:flex;align-items:center;gap:.4rem} label.chk input{width:1.1rem;height:1.1rem} .acts{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center}
    input.q{width:6.5rem;border:1px solid var(--line);background:var(--card);border-radius:8px;padding:.4rem;min-height:36px}
    .set{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.5rem 1.2rem;align-items:start}
    .pair{display:grid;grid-template-columns:minmax(0,1fr) 7rem;gap:.6rem;align-items:center;cursor:text}
    .set input{border:1px solid var(--line);background:var(--card);border-radius:8px;padding:.4rem .55rem;min-height:40px}
    @media (max-width:860px){.set{grid-template-columns:minmax(0,1fr)}}
    .sw{display:flex;align-items:center;gap:.6rem;min-height:44px}
    .sw input{width:1.4rem;height:1.4rem}
    .key{color:var(--mute);font-size:.75rem}
    .admin-tabs{display:flex;gap:.4rem;flex-wrap:wrap;margin:.2rem 0 1rem}
    .admin-tabs a{display:inline-flex;align-items:center;text-decoration:none;font-size:.9rem;font-weight:600;color:var(--ink2);border:1px solid var(--line);border-radius:8px;padding:.4rem .8rem;background:var(--card)}
    .admin-tabs a.on{background:var(--teal);border-color:var(--teal);color:var(--btn-fg)}
    .item{padding:.7rem 0}
    .nm{font-size:.95rem}
  `],
  template: `
  <h1>{{ 'الإدارة' | t:'Admin' }}</h1>
  <nav class="admin-tabs"><a routerLink="/الإدارة/اقتراحات" routerLinkActive="on" class="small" id="suggestions-link">{{ 'اقتراحات النظام' | t:'Suggestions' }}</a> <a routerLink="/الإدارة/سجل-المشاكل" routerLinkActive="on" class="small" id="problems-link">{{ 'سجل المشاكل' | t:'Problem log' }}</a> <a routerLink="/الإدارة/الذكاء" routerLinkActive="on" class="small" id="ai-link">{{ 'إدارة الذكاء الاصطناعي' | t:'AI Management' }}</a> <a routerLink="/الإدارة/مراجعة-الأجوبة" routerLinkActive="on" class="small" id="qa-link">{{ 'مراجعة الأجوبة' | t:'Answer review' }}</a> <a routerLink="/الإدارة/المكتبة-الطبية" routerLinkActive="on" class="small" id="kb-link">{{ 'المكتبة الطبية' | t:'Medical library' }}</a></nav>
  @if (ov(); as o) {
    <section class="card" style="margin-bottom:1rem">
      <div class="row"><h2 class="grow" style="margin:0">{{ 'الذكاء الاصطناعي' | t:'Artificial intelligence' }}</h2>
        <span class="pill" [class]="'pill ' + (o.ai.connected ? 'ok' : 'warn')">{{ o.ai.connected ? (('متوصل: ' | t:'Connected: ') + o.ai.model) : ('مش متوصل (مفيش مفتاح)' | t:'Not connected (no key)') }}</span></div>
      @if (!o.ai.connected) { <p class="muted">{{ 'من غير مفتاح، التحويل والتخزين والحسابات شغالة، لكن الملخص والشرح والأسئلة والإجابات مش هتتولد.' | t:'Without a key, conversion, storage and accounts work, but summaries, explanations, questions and answers are not generated.' }}</p> }
      @if (o.ai.privacy_note) { <div class="note">{{ o.ai.privacy_note }}</div> }
      <label class="sw switch"><input type="checkbox" [(ngModel)]="aiOn" id="kill"> <span><b>{{ 'تشغيل الذكاء الاصطناعي' | t:'AI enabled' }}</b><br><span class="small muted">{{ 'لو قفلته، أي عملية ذكاء اصطناعي جديدة بتترفض فورًا.' | t:'If you turn it off, any new AI operation is refused immediately.' }}</span></span></label>
      <p class="small">{{ 'صُرف النهارده:' | t:'Spent today:' }} <b>\${{ o.spent_today_usd }}</b> · {{ 'عدد الحسابات:' | t:'Accounts:' }} {{ o.users }}</p>
    </section>
    <section class="card" style="margin-bottom:1rem"><h2>{{ 'الحدود' | t:'Limits' }}</h2>
      <div class="set">@for (k of keys(o); track k) {
        <label class="pair" [for]="k"><span>{{ label(k) }}<br><span class="key" dir="ltr">{{ k }}</span></span><input [id]="k" [(ngModel)]="vals[k]" dir="ltr"></label> }</div>
      <div class="row" style="margin-top:.8rem"><button class="btn teal" id="save" (click)="save()">{{ 'حفظ' | t:'Save' }}</button>@if (msg()) { <span class="small" role="status">{{ msg() }}</span> }</div>
    </section>
  }
  @if (qreqs().length) {
  <section class="card" id="qreqs" style="margin-bottom:1rem"><h2>{{ 'طلبات زيادة المساحة' | t:'Storage requests' }}</h2>
    @for (r of qreqs(); track r.id) {
      <div class="item"><b dir="auto">{{ r.name }}</b> <span class="muted small" dir="ltr">{{ r.phone }}</span> <span dir="auto">{{ r.note }}</span>
        <button class="btn small ghost" (click)="resolveReq(r.id, 'done')">{{ 'تم' | t:'Done' }}</button>
        <button class="btn small ghost" (click)="resolveReq(r.id, 'dismissed')">{{ 'تجاهل' | t:'Dismiss' }}</button></div>
    }
  </section>}
  <section class="card"><h2>{{ 'الطلبة' | t:'Students' }}</h2>
    @for (u of users(); track u.id) {
      <div class="item">
        <div class="nm">{{ u.name }} <span class="pill" [class]="'pill ' + (u.access === 'locked' ? 'bad' : u.access === 'active' ? 'ok' : 'warn')">{{ u.access }}</span></div>
        <div class="small muted" dir="ltr" style="text-align:start">{{ u.phone }}</div>
        <div class="small">{{ 'المساحة:' | t:'Storage:' }} {{ mbv(u.derived_bytes) }} {{ 'من' | t:'of' }} {{ mbv(u.quota_bytes) }}</div>
        <div class="acts">
          @if (u.access === 'locked' && !u.phone_pending) {
            <button class="btn small teal" [attr.data-unlock]="u.id" (click)="act(u.id,'activate',{days:30})" [title]="'يفتح الحساب بتفعيل 30 يوم' | t:'Unlocks the account by activating it for 30 days'">{{ 'فتح' | t:'Unlock' }}</button>
          } @else {
            <button class="btn small teal" (click)="act(u.id,'activate',{days:30})">{{ 'تفعيل 30 يوم' | t:'Activate 30 days' }}</button>
            <button class="btn small ghost" [attr.data-lock]="u.id" (click)="act(u.id,'lock')">{{ 'قفل' | t:'Lock' }}</button>
          }
          <input class="q" type="number" min="1" max="5000" [(ngModel)]="quota[u.id]" [placeholder]="'م.ب' | t:'MB'" [attr.aria-label]="'الحصة بالميجا' | t:'Quota in MB'" dir="ltr">
          <button class="btn small ghost" (click)="setQuota(u.id)">{{ 'حفظ الحصة' | t:'Save quota' }}</button>
          @if (!u.deleted_at) { <button class="btn small ghost" [attr.data-del]="u.id" (click)="delUser(u.id, u.name)">{{ 'حذف الحساب' | t:'Delete account' }}</button> }
        </div>
        @if (u.phone_pending && !u.deleted_at) { <div class="note" [attr.data-pending]="u.id">{{ 'تسجيل جديد مستني تأكيد الرقم. اسمح له يدخل، أو انسخ الكود وابعته بنفسك على واتساب على نفس الرقم.' | t:'New signup waiting for number confirmation. Allow him in, or copy the code and send it yourself on WhatsApp to this same number.' }}
          <div class="acts"><button class="btn small teal" [attr.data-allow]="u.id" (click)="act(u.id,'phone-allow')">{{ 'سماح' | t:'Allow' }}</button>
            <button class="btn small ghost" [attr.data-vcode]="u.id" [disabled]="!!u.verify_active_until || !!vcodes[u.id]" (click)="verifyCode(u.id)">{{ 'كود تأكيد' | t:'Confirmation code' }}</button>
            @if (vcodes[u.id]) { <b dir="ltr" class="pill ok" [attr.data-vshown]="u.id">{{ vcodes[u.id] }}</b> <span class="small muted">{{ 'صالح 30 دقيقة، مرة واحدة. بيظهر مرة واحدة بس.' | t:'Valid 30 minutes, single use. Shown only once.' }}</span> }
            @else if (u.verify_active_until) { <span class="small muted">{{ 'فيه كود شغال لحد' | t:'An active code exists until' }} {{ u.verify_active_until.slice(11,16) }} UTC.</span> }</div></div> }
        @if (u.deleted_at) { <div class="note" [attr.data-deleted]="u.id">{{ 'الطالب مسح حسابه. هيتمسح نهائيًا يوم' | t:'The student deleted this account. It will be erased for good on' }} <b dir="ltr">{{ u.purge_at.slice(0,10) }}</b>.
          <button class="btn small teal" [attr.data-restore]="u.id" (click)="act(u.id,'restore')">{{ 'استرجاع الحساب' | t:'Restore account' }}</button></div> }
        @if (u.same_network_signups > 2) { <div class="small muted" [attr.data-samenet]="u.id">{{ 'اتسجل من نفس الشبكة مع' | t:'Signed up from the same network as' }} {{ u.same_network_signups - 1 }} {{ 'حسابات تانية. مجرد إشارة، ممكن يكون واي فاي مشترك.' | t:'other accounts. A signal only, it may be shared Wi-Fi.' }}</div> }
        <div class="acts"><button class="btn small ghost" [attr.data-reset]="u.id" [disabled]="!!u.reset_active_until || !!codes[u.id]" (click)="resetCode(u.id)">{{ 'كود استرجاع كلمة السر' | t:'Password recovery code' }}</button>
          @if (u.reset_active_until && !codes[u.id]) { <span class="small muted" [attr.data-resetactive]="u.id">{{ 'فيه كود شغال لحد' | t:'An active code exists until' }} {{ u.reset_active_until.slice(11,16) }} UTC. {{ 'الكود بيظهر مرة واحدة بس.' | t:'The code is shown only once.' }}</span> }
          @if (codes[u.id]) { <b dir="ltr" class="pill ok" [attr.data-code]="u.id">{{ codes[u.id] }}</b> <span class="small muted">{{ 'صالح 30 دقيقة، مرة واحدة. كلّم الطالب وادّيه الكود بنفسك.' | t:'Valid 30 minutes, single use. Contact the student and give it yourself.' }}</span> }</div>
        <details class="small" [attr.data-ailim]="u.id" style="margin-top:.4rem"><summary>{{ 'حدود الذكاء الاصطناعي للطالب ده' | t:'AI limits for this student' }}@if (u.ai_limits) { <span class="pill warn">{{ u.ai_limits.blocked ? ('موقوف' | t:'Blocked') : ('مخصص' | t:'Custom') }}</span> }</summary>
          <p class="muted">{{ 'الخانة الفاضية = الحد العام. الحد ده بيمشي على الطالب ده بس.' | t:'Empty = the global default. Applies to this student only.' }}</p>
          <div class="acts">
            <label>{{ 'طلبات في اليوم' | t:'Requests per day' }} <input class="q" type="number" min="0" max="100000" [(ngModel)]="lim[u.id].requests" dir="ltr"></label>
            <label>{{ 'توكن في اليوم' | t:'Tokens per day' }} <input class="q" type="number" min="0" max="100000000" [(ngModel)]="lim[u.id].tokens" dir="ltr"></label>
            <label class="chk"><input type="checkbox" [(ngModel)]="lim[u.id].blocked"> {{ 'وقف الـ AI لهذا الطالب' | t:'Block AI for this student' }}</label>
            <button class="btn small teal" (click)="saveLim(u.id)">{{ 'حفظ الحدود' | t:'Save limits' }}</button>
          </div></details>
      </div>
    }
  </section>
  <section class="card" style="margin-top:1rem"><h2>{{ 'تشغيلات الوكيل' | t:'Agent runs' }}</h2>
    <p class="small muted">{{ 'بنعرض الأداة والحالة والتكلفة والوقت بس. محتوى المحاضرات مش بيظهر للإدارة.' | t:'We show only the tool, status, cost and time. Lecture content is never shown to admins.' }}</p>
    @for (r of runs(); track r.id) {
      <div class="item">
        <div class="nm">#{{ r.id }} · {{ r.goal }}</div>
        <div class="small">{{ 'الحالة:' | t:'Status:' }} <b>{{ runStatus(r) }}</b>{{ r.error ? ' (' + runError(r.error) + ')' : '' }} · {{ 'نداءات:' | t:'Calls:' }} {{ r.llm_calls }} · {{ 'التكلفة:' | t:'Cost:' }} <span dir="ltr">\${{ r.cost_usd }}</span></div>
        <div class="acts"><button class="btn small ghost" (click)="trace(r.id)">{{ 'الخطوات' | t:'Steps' }}</button>
          @if (r.status === 'awaiting_approval' && r.approved) { <span class="pill ok">{{ 'تمت الموافقة' | t:'Approved' }}</span> }
          @if (r.status === 'awaiting_approval' && !r.approved) { <button class="btn small coral" (click)="approve(r.id)">{{ 'موافقة' | t:'Approve' }}</button> }</div>
      </div>
    }
    @if (!runs().length) { <p class="muted">{{ 'مفيش تشغيلات لسه.' | t:'No runs yet.' }}</p> }
    @if (steps(); as st) { <h3 style="margin-top:1rem">{{ 'خطوات التشغيل' | t:'Run steps' }} {{ st.id }}</h3>
      @for (x of st.steps; track x.idx) { <div class="small">{{ x.idx }}. {{ x.tool }} · {{ x.status }} · {{ x.duration_ms }}ms · \${{ x.cost_usd }}{{ x.error ? ' · ' + x.error : '' }}</div> }
      @if (!st.steps.length) { <p class="small muted">{{ 'مفيش خطوات اتسجلت للتشغيل ده.' | t:'No steps were recorded for this run.' }}</p> } }
  </section>
  <section class="card" style="margin-top:1rem" id="lib"><h2>{{ 'مكتبة الصور والمجسمات' | t:'Image and 3D library' }}</h2>
    <p class="small muted">{{ 'تراخيص مفتوحة بس. الطلبة مش بيشوفوا حاجة إلا بعد ما تنشرها. المراجعة الطبية مسؤوليتك.' | t:'Open licences only. Students see nothing until you publish it. Medical review is your responsibility.' }}</p>
    <form class="set" id="commons-form" (submit)="$event.preventDefault(); importCommons()" style="grid-template-columns:minmax(0,1fr)">
      <label for="cm">{{ 'استيراد من Wikimedia Commons (رابط الصفحة أو File:اسم.jpg)' | t:'Import from Wikimedia Commons (page URL or File:Name.jpg)' }}</label>
      <input id="cm" name="cm" dir="ltr" [(ngModel)]="commonsTitle" placeholder="https://commons.wikimedia.org/wiki/File:...">
      <button class="btn teal small" type="submit" [disabled]="commonsTitle.trim().length < 6">{{ 'استورد كمسودة' | t:'Import as draft' }}</button>
      <span class="small muted">{{ 'الترخيص والمؤلف والرابط بيتسحبوا من Commons. التراخيص غير التجارية بتترفض. بتتنشر بعد مراجعتك بس.' | t:'Licence, author and link come from Commons. Non-commercial licences are refused. Published only after your review.' }}</span>
    </form>
    <form class="set" id="aiimg-form" (submit)="$event.preventDefault(); drawAi()" style="grid-template-columns:minmax(0,1fr)">
      <label for="ai1">{{ 'ارسم صورة بالذكاء الاصطناعي (مسودة، بتتراجع قبل النشر)' | t:'Draw an image with AI (draft, you review before publishing)' }}</label>
      <input id="ai1" name="ai1" [(ngModel)]="aiTitle" placeholder="{{ 'العنوان' | t:'Title' }}">
      <input id="ai2" name="ai2" dir="ltr" [(ngModel)]="aiPrompt" placeholder="a stylised four-chamber heart">
      <button class="btn teal small" type="submit" [disabled]="aiTitle.trim().length < 2 || aiPrompt.trim().length < 8">{{ 'ارسم كمسودة' | t:'Draw as draft' }}</button>
      <span class="small muted">{{ 'بيتكتب عليها "مرسومة بالذكاء الاصطناعي، مش دقيقة طبيًا". حد أقصى 5 في اليوم. وصف عام بس، من غير بيانات مرضى.' | t:'Labelled "AI-generated, not medically accurate". Up to 5 a day. Generic subjects only, no patient data.' }}</span>
    </form>
    <form class="set" (submit)="$event.preventDefault(); addItem()" style="grid-template-columns:minmax(0,1fr)">
      <label for="lt">{{ 'العنوان' | t:'Title' }}</label><input id="lt" name="lt" [(ngModel)]="lib.title">
      <fieldset style="border:0;padding:0;margin:0"><legend class="small">{{ 'الكليات (فاضي = اختار)' | t:'Faculties' }}</legend>
        <label class="sw"><input type="checkbox" name="all" [(ngModel)]="lib.all"> {{ 'كل الكليات' | t:'All faculties' }}</label>
        @if (!lib.all) { @for (f of facs(); track f.id) { <label class="sw"><input type="checkbox" [name]="'f' + f.id" [ngModel]="lib.facs[f.id]" (ngModelChange)="lib.facs[f.id] = $event"> {{ f.name }}</label> } }</fieldset>
      <label for="ls">{{ 'المواد (بالإنجليزي، بفاصلة)' | t:'Subjects (comma separated)' }}</label><input id="ls" name="ls" [(ngModel)]="lib.subjects" dir="ltr" placeholder="anatomy,histology">
      <label for="la">{{ 'المؤلف' | t:'Author' }}</label><input id="la" name="la" [(ngModel)]="lib.author">
      <label for="lu">{{ 'رابط المصدر (https)' | t:'Source URL (https)' }}</label><input id="lu" name="lu" [(ngModel)]="lib.source_url" dir="ltr">
      <label for="ll">{{ 'الترخيص' | t:'Licence' }}</label>
      <select id="ll" name="ll" [(ngModel)]="lib.license">@for (l of licences; track l[0]) { <option [value]="l[0]">{{ l[1] }}</option> }</select>
      <label for="lc">{{ 'سطر النسب (credit)' | t:'Credit line' }}</label><input id="lc" name="lc" [(ngModel)]="lib.attribution">
      <label for="lp">{{ 'صورة مصغّرة (PNG/JPEG/WebP)' | t:'Preview image (PNG/JPEG/WebP)' }}</label><input id="lp" type="file" accept="image/png,image/jpeg,image/webp" (change)="pick($event, 'preview')">
      <label for="lm">{{ 'مجسم GLB (اختياري)' | t:'GLB model (optional)' }}</label><input id="lm" type="file" accept=".glb,model/gltf-binary" (change)="pick($event, 'model')">
      <div class="row"><button class="btn teal" id="addlib" type="submit">{{ 'إضافة كمسودة' | t:'Add as draft' }}</button>@if (libMsg()) { <span class="small" role="status">{{ libMsg() }}</span> }</div>
    </form>
    @for (i of items(); track i.id) {
      <div class="item">
        <div class="nm">{{ i.title }} <span class="pill" [class]="'pill ' + (i.status === 'published' ? 'ok' : i.status === 'draft' ? 'warn' : 'bad')">{{ itemStatus(i.status) }}</span>@if (i.builtin) { <span class="pill">{{ 'من حزمة المنصة' | t:'Built-in pack' }}</span> }</div>
        <div class="small muted">{{ i.faculties.join(', ') }} · {{ i.subjects.join(', ') }} · {{ i.license_name }} · {{ i.kind }}</div>
        <div class="acts">
          @if (i.status !== 'published') { <button class="btn small teal" (click)="libAct(i.id, 'publish')">{{ 'نشر' | t:'Publish' }}</button> }
          @if (i.status === 'published') { <button class="btn small ghost" (click)="libAct(i.id, 'retire')">{{ 'سحب' | t:'Retire' }}</button> }
          <button class="btn small ghost" (click)="libDel(i.id)">{{ 'مسح' | t:'Delete' }}</button>
        </div>
      </div>
    }
    @if (!items().length) { <p class="muted">{{ 'المكتبة فاضية.' | t:'The library is empty.' }}</p> }
  </section>
  @if (err()) { <div class="err" role="alert">{{ err() }}</div> }`,
})
export class AdminPage implements OnInit {
  private api = inject(Api);
  private prefs = inject(Prefs);
  ov = signal<any>(null); runs = signal<any[]>([]); steps = signal<any>(null); users = signal<any[]>([]);
  items = signal<any[]>([]); facs = signal<{ id: string; name: string }[]>([]); libMsg = signal(''); commonsTitle = ''; aiTitle = ''; aiPrompt = '';
  licences: [string, string][] = [['CC0-1.0', 'CC0 1.0'], ['PD', 'Public domain'], ['CC-BY-4.0', 'CC BY 4.0'], ['CC-BY-3.0', 'CC BY 3.0'], ['CC-BY-SA-4.0', 'CC BY-SA 4.0'], ['CC-BY-SA-3.0', 'CC BY-SA 3.0'], ['CC-BY-SA-2.1-JP', 'CC BY-SA 2.1 Japan']];
  lib: any = { title: '', all: false, facs: {}, subjects: '', author: '', source_url: '', license: 'CC-BY-SA-4.0', attribution: '' }; files: { preview?: File; model?: File } = {};
  err = signal(''); msg = signal(''); vals: Record<string, string> = {}; quota: Record<number, number | null> = {}; codes: Record<number, string> = {}; vcodes: Record<number, string> = {}; lim: Record<number, { requests: number | null; tokens: number | null; blocked: boolean }> = {}; aiOn = true; mbv = mb;
  keys(o: any) { return Object.keys(o.setting_defaults).filter(k => k !== 'ai_enabled' && !k.startsWith('ai_off_') && !k.startsWith('ai_daily_')); }
  label(k: string) { return (this.prefs.lang() === 'en' ? LABELS_EN[k] : undefined) ?? LABELS[k] ?? k; }
  qreqs = signal<{ id: number; name: string; phone: string; note: string }[]>([]);
  async loadReqs() { try { this.qreqs.set(await this.api.admin('GET', '/quota-requests')); } catch { /* keep */ } }
  async resolveReq(id: number, a: string) { try { await this.api.admin('POST', `/quota-requests/${id}/${a}`); } catch { /* ignore */ } await this.loadReqs(); }
  async ngOnInit() { await this.load(); await this.loadReqs(); }
  async load() {
    try {
      const o: any = await this.api.admin('GET', '/overview'); this.ov.set(o);
      this.vals = Object.fromEntries(Object.keys(o.setting_defaults).map(k => [k, String(o.settings[k] ?? o.setting_defaults[k])]));
      this.aiOn = this.vals['ai_enabled'] !== '0';
      const us = await this.api.admin<any[]>('GET', '/users');
      this.lim = Object.fromEntries(us.map(u => [u.id, { requests: u.ai_limits?.requests ?? null, tokens: u.ai_limits?.tokens ?? null, blocked: !!u.ai_limits?.blocked }]));
      this.users.set(us);
      this.runs.set(await this.api.admin<any[]>('GET', '/runs'));
      this.items.set(await this.api.admin<any[]>('GET', '/library'));
      this.facs.set((await this.api.meta()).faculties.filter(f => !f.free_text));
    } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); }
  }
  async save() {
    this.err.set('');
    try { await this.api.admin('PUT', '/settings', { values: { ...Object.fromEntries(Object.entries(this.vals).filter(([k]) => !k.startsWith('ai_off_') && !k.startsWith('ai_daily_'))), ai_enabled: this.aiOn ? '1' : '0' } }); this.msg.set('اتحفظ'); }
    catch (e) { this.msg.set(''); this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); }
  }
  async saveLim(id: number) { this.err.set(''); const l = this.lim[id]; try { await this.api.admin('PUT', `/ai/students/${id}/limits`, { requests: l.requests || null, tokens: l.tokens || null, blocked: !!l.blocked }); this.msg.set('اتحفظت حدود الـ AI.'); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); } }
  async setQuota(id: number) { this.err.set(''); try { await this.api.admin('POST', `/users/${id}/quota`, { mb: this.quota[id] ?? null }); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'القيمة مش مقبولة'); } }
  async trace(id: number) { this.err.set(''); try { this.steps.set(await this.api.admin('GET', `/runs/${id}`)); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); } }
  async approve(id: number) { this.err.set(''); try { await this.api.admin('POST', `/runs/${id}/approve`); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مش ممكن الموافقة على التشغيل ده'); } }
  async resetCode(id: number) { this.err.set(''); try { const r = await this.api.admin<{ code: string }>('POST', `/users/${id}/reset-code`, {}); this.codes[id] = r.code; this.msg.set('اتعمل كود استرجاع.'); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); } }
  async verifyCode(id: number) { this.err.set(''); try { const r = await this.api.admin<{ code: string }>('POST', `/users/${id}/verify-code`, {}); this.vcodes[id] = r.code; this.msg.set('اتعمل كود تأكيد.'); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); } }
  /** Remove an account from the panel. Confirmed first; the server refuses the admin's own row. */
  async delUser(id: number, name: string) {
    this.err.set(''); this.msg.set('');
    if (!confirm(`حذف حساب «${name}»؟ الحساب هيتقفل حالًا، وممكن استرجاعه خلال 15 يوم.`)) return;
    try { await this.api.admin('POST', `/users/${id}/delete`); this.msg.set('اتمسح الحساب. قابل للاسترجاع 15 يوم.'); await this.load(); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'مش قادر أمسح الحساب ده'); }
  }
  async act(id: number, a: string, b?: object) { this.err.set(''); try { await this.api.admin('POST', `/users/${id}/${a}`, b ?? {}); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); } }

  pick(e: Event, k: 'preview' | 'model') { this.files[k] = (e.target as HTMLInputElement).files?.[0]; }
  itemStatus(s: string) { const en = this.prefs.lang() === 'en'; return ({ draft: en ? 'Draft' : 'مسودة', published: en ? 'Published' : 'منشور', retired: en ? 'Retired' : 'مسحوب' } as Record<string, string>)[s] ?? s; }
  async addItem() {
    this.err.set(''); this.libMsg.set('');
    const l = this.lib; const f = new FormData();
    const facs = l.all ? '*' : Object.keys(l.facs).filter(k => l.facs[k]).join(',');
    for (const [k, v] of Object.entries({ faculties: facs, subjects: l.subjects, title: l.title, author: l.author, source_url: l.source_url, license: l.license, attribution: l.attribution })) f.append(k, String(v));
    if (this.files.preview) f.append('preview', this.files.preview);
    if (this.files.model) f.append('model', this.files.model);
    try { await this.api.adminForm('/library', f); this.libMsg.set(this.prefs.lang() === 'en' ? 'Saved as a draft' : 'اتحفظ كمسودة'); await this.load(); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); }
  }
  async importCommons() {
    this.err.set('');
    try { await this.api.admin('POST', '/library/commons', { title: this.commonsTitle.trim(), faculties: '*', subjects: '', topic: '' }); this.commonsTitle = ''; this.libMsg.set(this.prefs.lang() === 'en' ? 'Imported as a draft' : 'اتستورد كمسودة'); await this.load(); }
    catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); }
  }
  async drawAi() {
    this.err.set(''); this.libMsg.set(this.prefs.lang() === 'en' ? 'Drawing…' : 'بترسم…');
    try { await this.api.admin('POST', '/library/ai-image', { prompt: this.aiPrompt.trim(), title: this.aiTitle.trim(), faculties: '*', subjects: '', topic: '' }); this.aiTitle = ''; this.aiPrompt = ''; this.libMsg.set(this.prefs.lang() === 'en' ? 'Drawn as a draft' : 'اتحفظت كمسودة'); await this.load(); }
    catch (e) { this.libMsg.set(''); this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); }
  }
  async libAct(id: number, a: 'publish' | 'retire') { this.err.set(''); try { await this.api.admin('POST', `/library/${id}/${a}`); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); } }
  async libDel(id: number) { this.err.set(''); try { await this.api.admin('DELETE', `/library/${id}`); await this.load(); } catch (e) { this.err.set(e instanceof ApiError ? e.message : 'حصلت مشكلة مش متوقعة. جرّب تاني، ولو اتكررت بص على «سجل المشاكل».'); } }

  runError(code: string): string {
    // A wallet is not a fault: the admin reads «الرصيد خلص» instead of a code that looks like a network problem.
    const en = this.prefs.lang() === 'en';
    const m: Record<string, string> = en
      ? { insufficient_credit: 'Out of credit' }
      : { insufficient_credit: 'الرصيد خلص' };
    return m[code] ?? code;
  }

  runStatus(r: { status: string; approved?: boolean }): string {
    const en = this.prefs.lang() === 'en';
    const m: Record<string, string> = en
      ? { running: 'Running', done: 'Done', failed: 'Failed', abstained: 'Declined to answer', awaiting_approval: 'Awaiting approval' }
      : { running: 'شغّال', done: 'خلص', failed: 'فشل', abstained: 'امتنع', awaiting_approval: 'مستني موافقة' };
    if (r.status === 'awaiting_approval' && r.approved) return en ? 'Approved, waiting for the worker' : 'موافق عليه، مستني الـworker';
    return m[r.status] ?? r.status;
  }
}
