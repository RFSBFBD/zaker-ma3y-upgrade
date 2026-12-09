import { Injectable, signal } from '@angular/core';

export interface Me {
  csrf: string;
  user: { id: number; name: string; role: string; faculty_id: string; faculty: string; level: number; stage: string };
  // access.service returns 'admin' for an admin account too; leaving it out made the account card label an admin «مقفول».
  access: { state: 'trial' | 'active' | 'locked' | 'admin'; days_left: number | null; reason: string | null };
  storage: { derived_bytes: number; temp_bytes: number; quota_bytes: number };
  whatsapp_number: string;
  capabilities?: { ai: boolean; illustrations: boolean };
}
export interface Card {
  id: number; title: string; subject_id: number; source: string; status: string; duration_min: number;
  error: string | null; error_ar: string | null; bytes: number; created_at: string;
}
export interface Cited { text: string; cites: number[]; weak?: boolean; important?: boolean }
export interface Section { title: string; text: string; cites: number[]; weak?: boolean }
export interface Pack {
  summary: Cited[]; explanation: Section[]; brainstorm: string[]; dropped?: number; lang_sections?: Record<string, Record<string, { text: string; cites: number[] }>>;
  map: { root: string; nodes: { id: string; label: string; parent: string }[] };
}
export interface Msg { id: number; role: string; content: string; cites: number[]; abstained: boolean; source?: string; web_sources?: { title: string; url: string; licence: string }[]; saved?: boolean; cite_refs?: { g: number; lecture_id: number; n: number; title: string }[]; cached?: boolean; reviewed?: boolean; rating?: string | null; label?: string; intent?: string; action?: string; concept?: string; sentences?: SourcedSentence[]; sources?: SourcedRef[]; terms?: SourcedTerm[]; dropped?: number; failed?: boolean }

/** One citable place behind a sourced answer: a segment of the student's own lecture, or a chunk of an approved source. */
export interface SourcedRef { number: number; kind: 'lecture' | 'source'; label: string; title: string; page: string; url: string; licence: string; attribution: string; n: number | null; lecture_id?: number; source_id?: number }
export interface SourcedSentence { text: string; refs: number[]; support: number }
/** A medical term in an answer, with the sentence of the reference that actually contains it. */
export interface SourcedTerm { term: string; sentence: string; ref: number }
/** An answer where every sentence carries the reference it was checked against. */
export interface SourcedAnswer { id: number; content: string; cites: number[]; abstained: boolean; intent?: string; label: string; sentences: SourcedSentence[]; sources: SourcedRef[]; terms?: SourcedTerm[]; dropped: number }
export const INTENT_LABEL: Record<string, string> = { quiz_me: 'اختبار', memorize: 'حفظ', compare: 'مقارنة', simplify: 'تبسيط', example: 'مثال', clinical: 'تطبيق', summarize: 'تلخيص', explain: 'شرح', define: 'تعريف' };
export interface Detail extends Card { pack: Pack | null; transcript: string; keywords?: string[]; segments?: { n: number; text: string; t: number | null }[]; chat: Msg[] }

export interface Progress { total: number; mastered: number; items: { concept: string; box: number; seen: boolean; due: boolean; right: number; wrong: number }[] }

export interface ProgressOverview {
  streak: { current: number; longest: number; active_today: boolean; active_days: number }; due_cards: number;
  subjects: { subject_id: number; name: string; lectures: number; concepts: number; seen: number; coverage: number; readiness: number; band: string;
    weak: { lecture_id: number; concept: string; seen: boolean }[]; strong: { lecture_id: number; concept: string }[] }[];
}
export interface PlanTask { id: number; subject_id: number | null; lecture_id: number | null; title: string; due_date: string; priority: number; minutes: number; kind: string; done: boolean; overdue: boolean; today: boolean }
export interface PlanList { today: string; tasks: PlanTask[]; overdue: number; done: number; total: number }
export interface Quiz { id: number; concept: string; question: string; options: string[]; anchor?: string | null; anchor_kind?: string | null; note?: string | null }
/** The quiz route answers with one item or a batch; the anchor fields sit on the batch, so they are read from either. */
export interface QuizBatch { items: Quiz[]; requested: number; anchor?: string | null; anchor_kind?: string | null; note?: string | null }

export const CALL_TIMEOUT_MS = 90_000;
export const FRIENDLY = 'الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع.';
/** The API answers some refusals as a ready Arabic sentence instead of a code (signup validation, for one).
 *  Those are written for the student, so they are shown as they are; anything else unknown stays behind FRIENDLY. */
export const ARABIC_TEXT = /[\u0600-\u06FF]/;
/** A 5xx is our fault, not the student's, and the line he reads has to say so. */
export const SERVER_DOWN = 'فيه مشكلة عندنا احنا مش عندك. جرّب تاني بعد شوية، ولو كمّلت كلّمنا وإحنا بنتابعها.';
/** FastAPI answers a bad payload with an array of {loc, msg}: the student gets the field name, not a dead end. */
export const FIELD_LABELS: Record<string, string> = {
  name: 'الاسم', phone: 'رقم الموبايل', password: 'كلمة السر', new_password: 'كلمة السر الجديدة',
  current_password: 'كلمة السر الحالية', code: 'الكود', faculty_id: 'الكلية', faculty_other: 'الكلية',
  level: 'الفرقة', stage: 'المرحلة', title: 'العنوان', body: 'النص', days: 'عدد الأيام', mb: 'الحصة',
};
export function fieldMessage(d: unknown): string {
  const first = Array.isArray(d) ? (d[0] as { loc?: unknown[] } | undefined) : undefined;
  const last = first && Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1] ?? '') : '';
  const label = FIELD_LABELS[last] ?? '';
  return label ? `البيانات مش مظبوطة: خانة «${label}» محتاجة مراجعة.` : 'راجع البيانات المدخلة وجرّب تاني.';
}
/** One place that turns any refusal body into the line a student reads. */
export function shownMessage(status: number, d: unknown): string {
  if (Array.isArray(d)) return fieldMessage(d);
  const obj = d as { message?: unknown } | null;
  if (obj && typeof obj === 'object' && typeof obj.message === 'string') return obj.message;
  if (typeof d === 'string') {
    if (MESSAGES[d]) return MESSAGES[d];
    if (ARABIC_TEXT.test(d)) return d;
  }
  if (status >= 500) return SERVER_DOWN;
  return FRIENDLY;
}
export const RETRY_DELAYS_MS = { v: [1500, 4000, 9000] };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public detail?: unknown) { super(message); }
}

@Injectable({ providedIn: 'root' })
export class Api {
  me = signal<Me | null>(null);
  ready = signal(false);

  /** Upload with a real progress bar. A network drop or a server hiccup is retried by itself (3 times, growing pauses); a clear
   *  refusal (wrong file type, quota...) is not retried. After the last try the problem is reported to the admin and the student gets a calm line. */
  async sendForm<T>(url: string, form: FormData, onProgress?: (pct: number, attempt: number) => void): Promise<T> {
    const delays = RETRY_DELAYS_MS.v;
    let last = '';
    for (let attempt = 0; attempt <= delays.length; attempt++) {
      if (attempt > 0) await new Promise(r => setTimeout(r, delays[attempt - 1]));
      onProgress?.(0, attempt);
      const r = await this.xhrOnce(url, form, p => onProgress?.(p, attempt));
      if (r.status >= 200 && r.status < 300) return r.data as T;
      const d = (r.data as { detail?: unknown } | null)?.detail as { code?: string; message?: string } | string | undefined;
      const code = typeof d === 'string' ? d : d?.code ?? (r.status === 0 ? 'network' : 'error');
      const retryable = r.status === 0 || r.status >= 500 || r.status === 429 || code === 'provider_error';
      if (!retryable) throw new ApiError(r.status, code, shownMessage(r.status, d));
      last = `${r.status || 'no response'} ${code}`;
    }
    void this.reportClientError(last.includes('no response') ? 'network' : 'upload_failed', `upload gave up after ${delays.length + 1} tries: ${last}`);
    throw new ApiError(0, 'upload_failed', 'الرفع مكملش دلوقتي. جرّب كمان شوية، وبلّغنا الإدارة وهنقولك أول ما يتحل.');
  }

  private xhrOnce(url: string, form: FormData, onPct: (p: number) => void): Promise<{ status: number; data: unknown }> {
    return new Promise(resolve => {
      const x = new XMLHttpRequest();
      x.open('POST', url);
      const m = this.me();
      if (m) x.setRequestHeader('x-csrf-token', m.csrf);
      x.upload.onprogress = e => { if (e.lengthComputable) onPct(Math.round((100 * e.loaded) / e.total)); };
      x.onload = () => { let data: unknown = null; try { data = JSON.parse(x.responseText); } catch { /* not JSON */ } resolve({ status: x.status, data }); };
      x.onerror = x.ontimeout = x.onabort = () => resolve({ status: 0, data: null });
      x.send(form);
    });
  }

  private async call<T>(method: string, url: string, body?: unknown, form?: FormData, timeoutMs = CALL_TIMEOUT_MS): Promise<T> {
    const headers: Record<string, string> = {};
    const m = this.me();
    if (m && method !== 'GET') headers['x-csrf-token'] = m.csrf;
    if (body !== undefined) headers['content-type'] = 'application/json';
    // A deadline on every JSON call. Without one a stuck request left the control disabled with no message at all.
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), timeoutMs);
    let r: Response;
    try {
      r = await fetch(url, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined), credentials: 'same-origin', signal: ctl.signal });
    } catch {
      throw ctl.signal.aborted ? new ApiError(0, 'timeout', MESSAGES['timeout']) : new ApiError(0, 'network', FRIENDLY);
    } finally { clearTimeout(timer); }
    if (r.status === 204) return undefined as T;
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const d = data?.detail;
      const code = typeof d === 'string' ? d : d?.code ?? 'error';
      // A raw server string ("boom", a Python exception, an English 500 body) is a diagnostic, not a message for a
      // student: it goes to the console and the admin log, and the student sees the Arabic line for that code.
      const raw = typeof d === 'string' && !MESSAGES[d] ? d : '';
      if (raw) console.warn('[api]', r.status, method, url, raw);
      const shown = shownMessage(r.status, d);
      throw new ApiError(r.status, code, shown, d);
    }
    return data as T;
  }

  async boot() {
    try { this.me.set(await this.call<Me>('GET', '/api/me')); } catch { this.me.set(null); }
    this.ready.set(true);
  }
  meta() { return this.call<{ faculties: { id: string; name: string; free_text: boolean }[]; stages: { id: string; name: string }[]; levels: number[] }>('GET', '/api/meta'); }
  /** Signup answers 202 for every attempt (a new number and a registered one look identical) and returns no
   *  session: the page signs in right after with the same number and password. */
  async signup(b: object) { return await this.call<{ status: string; message?: string }>('POST', '/api/auth/signup', b); }
  async resetPassword(b: object) { await this.call<unknown>('POST', '/api/auth/reset', b); }
  async login(b: object) { this.me.set(await this.call<Me>('POST', '/api/auth/login', b)); }
  async updateProfile(b: object) { this.me.set(await this.call<Me>('PATCH', '/api/me/profile', b)); }
  changePassword(current_password: string, new_password: string) { return this.call('POST', '/api/me/password', { current_password, new_password }); }
  async deleteAccount(password: string, confirm: string) { await this.call('POST', '/api/me/delete', { password, confirm }); this.me.set(null); }
  async logout() { await this.call('POST', '/api/auth/logout'); this.me.set(null); }
  async verifyPhone(code: string) { await this.call<unknown>('POST', '/api/me/verify', { code }); }
  async refresh() { this.me.set(await this.call<Me>('GET', '/api/me')); }
  subjects() { return this.call<{ id: number; name: string }[]>('GET', '/api/subjects'); }
  addSubject(name: string) { return this.call<{ id: number; name: string }>('POST', '/api/subjects', { name }); }
  lectures() { return this.call<Card[]>('GET', '/api/lectures'); }
  chats(id: number) { return this.call<ChatList>('GET', `/api/lectures/${id}/chats`); }
  newChat(id: number, title: string) { return this.call<ChatList>('POST', `/api/lectures/${id}/chats`, { title }); }
  openChat(id: number, chat: number) { return this.call<ChatList>('PUT', `/api/lectures/${id}/chats/${chat}/activate`); }
  renameChat(id: number, chat: number, title: string) { return this.call<ChatList>('PATCH', `/api/lectures/${id}/chats/${chat}`, { title }); }
  deleteChat(id: number, chat: number) { return this.call<ChatList>('DELETE', `/api/lectures/${id}/chats/${chat}`); }
  chatMessages(id: number, chat: number) { return this.call<{ chat: Msg[] }>('GET', `/api/lectures/${id}/chats/${chat}/messages`); }
  chatExportUrl(id: number, chat: number) { return `/api/lectures/${id}/chats/${chat}/export`; }
  lecture(id: number) { return this.call<Detail>('GET', `/api/lectures/${id}`); }
  uploadImages(f: FormData, onProgress?: (pct: number, attempt: number) => void) { return this.sendForm<Card & { new: boolean; duplicate?: boolean; duplicate_ar?: string }>('/api/lectures/images', f, onProgress); }
  adminErrors(status: string) { return this.call<{ id: number; account: string; phone: string; source: string; code: string; detail: string; count: number; status: string; last_at: string }[]>('GET', '/api/admin/errors?status=' + status); }
  resolveError(id: number) { return this.call<unknown>('POST', `/api/admin/errors/${id}/resolve`); }
  pushKey() { return this.call<{ public_key: string | null }>('GET', '/api/push/key'); }
  pushSubscribe(sub: PushSubscriptionJSON) { return this.call<unknown>('POST', '/api/push/subscribe', { endpoint: sub.endpoint, keys: sub.keys }); }
  pushUnsubscribe(endpoint: string) { return this.call<unknown>('POST', '/api/push/unsubscribe', { endpoint }); }
  notifications() { return this.call<{ id: number; text: string }[]>('GET', '/api/notifications'); }
  readNotifications() { return this.call<void>('POST', '/api/notifications/read'); }
  reportClientError(code: string, detail: string, source = 'upload') { return this.call<void>('POST', '/api/client-errors', { source, code, detail: detail.slice(0, 300) }).catch(() => undefined); }
  upload(f: FormData, onProgress?: (pct: number, attempt: number) => void) { return this.sendForm<Card & { new: boolean; duplicate?: boolean; duplicate_ar?: string }>('/api/lectures', f, onProgress); }
  retry(id: number, acceptLoss = false) { return this.call('POST', `/api/lectures/${id}/retry${acceptLoss ? '?accept_loss=true' : ''}`); }
  remove(id: number) { return this.call('DELETE', `/api/lectures/${id}`); }
  sharedAnswers() { return this.call<{ id: number; question: string; answer: string; license: string; attribution: string; source_url: string }[]>('GET', '/api/shared-answers'); }
  rate(messageId: number, rating: string, reason = '') { return this.call<{ ok: boolean }>('POST', `/api/messages/${messageId}/feedback`, { rating, reason }); }
  /** Every sentence checked against its own reference; abstains in plain words when nothing supports the question. */
  askSourced(id: number, question: string, lang = '', depth: 'beginner' | 'normal' | 'advanced' = 'normal') { return this.call<SourcedAnswer>('POST', `/api/lectures/${id}/ask-sourced`, { question, lang: lang || null, depth, request_id: crypto.randomUUID() }); }
  /** «بسّطها أكتر»: the same answer in plainer words, over the same references, checked again sentence by sentence. */
  simplifySourced(id: number, messageId: number, lang = '') { return this.call<SourcedAnswer>('POST', `/api/lectures/${id}/messages/${messageId}/simplify${lang ? `?lang=${encodeURIComponent(lang)}` : ''}`); }
  askExternal(id: number, question: string) { return this.call<Msg>('POST', `/api/lectures/${id}/ask-external`, { question, request_id: crypto.randomUUID() }); }
  ask(id: number, question: string, lang = '', mode: 'auto' | 'sources' | 'web' = 'auto', lectureIds: number[] = []) { return this.call<Msg>('POST', `/api/lectures/${id}/ask`, { question, lang: lang || null, mode, lecture_ids: lectureIds, request_id: crypto.randomUUID() }); }
  explain(id: number, section: number, lang: string) { return this.call<Msg & { cached: boolean; lang: string }>('POST', `/api/lectures/${id}/explain`, { section, lang, request_id: crypto.randomUUID() }); }
  next(id: number) { return this.call<{ next: { concept: string; reason: string; level: string; box: number } | null }>('GET', `/api/lectures/${id}/next`); }
  clarify(id: number, section: number, lang = '') { return this.call<Msg & { concept: string | null }>('POST', `/api/lectures/${id}/clarify`, { section, lang: lang || null, request_id: crypto.randomUUID() }); }
  exams() { return this.call<ExamCard[]>('GET', '/api/exams'); }
  addExam(b: { subject_id: number; title: string; lecturer: string; body: string }) { return this.call<ExamCard>('POST', '/api/exams', b); }
  deleteExam(id: number) { return this.call('DELETE', `/api/exams/${id}`); }
  emphasis(id: number) { return this.call<Emphasis>('GET', `/api/lectures/${id}/emphasis`); }
  progress(id: number) { return this.call<Progress>('GET', `/api/lectures/${id}/progress`); }
  mark(id: number, concept: string, correct: boolean) { return this.call<Progress>('POST', `/api/lectures/${id}/progress`, { concept, correct }); }
  quiz(id: number, concept: string, opts: { qtype?: string; difficulty?: string | null; count?: number } = {}) { return this.call<Quiz | QuizBatch>('POST', `/api/lectures/${id}/quiz`, { concept, request_id: crypto.randomUUID(), qtype: opts.qtype ?? 'mcq', difficulty: opts.difficulty || null, count: opts.count ?? 1 }); }
  summary(id: number, mode: string, depth: string, lang = '') { return this.call<{ content: string; cites: number[]; abstained: boolean; mode: string; depth: string }>('POST', `/api/lectures/${id}/summary`, { mode, depth, lang, request_id: crypto.randomUUID() }); }
  answerQuiz(qid: number, choice: number) { return this.call<{ correct: boolean; answer_idx: number; explanation: string; cites: number[] }>('POST', `/api/quiz/${qid}/answer`, { choice }); }
  aiUsage() { return this.call<AiUsage>('GET', '/api/ai-usage'); }
  storage() { return this.call<any>('GET', '/api/storage'); }
  notes(f: { q?: string; tag?: string } = {}) { const p = new URLSearchParams(); if (f.q) p.set('q', f.q); if (f.tag) p.set('tag', f.tag); const qs = p.toString(); return this.call<NoteCard[]>('GET', '/api/notes' + (qs ? '?' + qs : '')); }
  noteTags() { return this.call<{ tag: string; count: number }[]>('GET', '/api/notes/tags'); }
  reviewFileUrl(f: { q?: string; tag?: string } = {}) { const p = new URLSearchParams(); if (f.q) p.set('q', f.q); if (f.tag) p.set('tag', f.tag); const qs = p.toString(); return '/api/notes/review-file' + (qs ? '?' + qs : ''); }
  createNote(title: string, body: string, lecture_id: number | null = null) { return this.call<NoteCard>('POST', '/api/notes', { title, body, lecture_id }); }
  saveNote(id: number, title: string, body: string, lecture_id: number | null = null, tags?: string[]) { return this.call<NoteCard>('PUT', `/api/notes/${id}`, { title, body, lecture_id, ...(tags ? { tags } : {}) }); }
  deleteNote(id: number) { return this.call('DELETE', `/api/notes/${id}`); }
  addNoteImage(id: number, kind: 'drawing' | 'image' | 'sticker', file: Blob, name: string) {
    const f = new FormData(); f.append('kind', kind); f.append('file', file, name);
    return this.call<NoteCard>('POST', `/api/notes/${id}/images`, undefined, f);
  }
  library(subject = '', mine = false) { return this.call<LibItem[]>('GET', '/api/library' + (subject ? '?subject=' + encodeURIComponent(subject) : mine ? '?mine=1' : '')); }
  cards() { return this.call<FlashCard[]>('GET', '/api/flashcards'); }
  dueCards() { return this.call<FlashCard[]>('GET', '/api/flashcards/due?limit=20'); }
  cardStats() { return this.call<{ total: number; due: number; reviewed_today: number }>('GET', '/api/flashcards/stats'); }
  addCard(front: string, back: string) { return this.call<FlashCard>('POST', '/api/flashcards', { front, back }); }
  genCards(lectureId: number, concept: string) { return this.call<{ saved: number; anchor?: string | null; anchor_kind?: string | null; note?: string | null }>('POST', `/api/lectures/${lectureId}/flashcards/generate`, { concept, request_id: crypto.randomUUID() }); }
  progressOverview() { return this.call<ProgressOverview>('GET', '/api/progress/overview'); }
  progressHistory(days = 14) { return this.call<{ date: string; answered: number; correct: number; cards: number }[]>('GET', `/api/progress/history?days=${days}`); }
  planExams() { return this.call<{ subject_id: number; exam_date: string }[]>('GET', '/api/plan/exams'); }
  setExam(subjectId: number, date: string) { return this.call('PUT', `/api/plan/exams/${subjectId}`, { exam_date: date }); }
  reminders() { return this.call<{ today: number; overdue: number; cards_due: number; titles: string[] }>('GET', '/api/plan/reminders'); }
  planTasks() { return this.call<PlanList>('GET', '/api/plan/tasks'); }
  planGenerate() { return this.call<{ created: number }>('POST', '/api/plan/generate'); }
  addTask(title: string, due: string, subjectId: number | null = null) { return this.call<PlanTask>('POST', '/api/plan/tasks', { title, due_date: due, subject_id: subjectId }); }
  markTask(id: number, done: boolean) { return this.call<PlanTask>('PATCH', `/api/plan/tasks/${id}`, { done }); }
  deleteTask(id: number) { return this.call<void>('DELETE', `/api/plan/tasks/${id}`); }
  deleteCard(id: number) { return this.call<void>('DELETE', `/api/flashcards/${id}`); }
  reviewCard(id: number, grade: number) { return this.call<FlashCard>('POST', `/api/flashcards/${id}/review`, { grade }); }
  quotaRequest() { return this.call<{ status: string | null }>('GET', '/api/quota-request'); }
  askQuota(note = '') { return this.call<{ status: string }>('POST', '/api/quota-request', { note }); }
  mySubjects() { return this.call<MySubjectsState>('GET', '/api/my-subjects'); }
  setMySubjects(subjects: string[]) { return this.call<MySubjectsState>('PUT', '/api/my-subjects', { subjects }); }
  addSnapshot(noteId: number, itemId: number, blob: Blob) { const f = new FormData(); f.append('file', blob, 'model.png'); return this.call<NoteCard>('POST', `/api/notes/${noteId}/library/${itemId}/snapshot`, undefined, f); }
  saveScene(noteId: number, objects: SceneObj[]) { return this.call<{ id: number; scene: SceneObj[] }>('PUT', `/api/notes/${noteId}/scene`, { objects }); }
  addSticker(noteId: number, itemId: number) { return this.call<NoteCard>('POST', `/api/notes/${noteId}/library/${itemId}`); }
  myStickers() { return this.call<MySticker[]>('GET', '/api/my-stickers'); }
  reuseSticker(noteId: number, imageId: number) { return this.call<NoteCard>('POST', `/api/notes/${noteId}/stickers/${imageId}`); }
  setImageKind(noteId: number, imageId: number, kind: 'drawing' | 'image' | 'sticker') { return this.call<NoteCard>('PATCH', `/api/notes/${noteId}/images/${imageId}/kind`, { kind }); }
  reviewNote(id: number, requestId = crypto.randomUUID()) { return this.call<NoteReview>('POST', `/api/notes/${id}/review`, { request_id: requestId }); }
  setLayout(noteId: number, imageId: number, l: Layout) { return this.call<NoteCard>('PATCH', `/api/notes/${noteId}/images/${imageId}/layout`, l); }
  setLabels(noteId: number, imageId: number, regions: Region[]) { return this.call<NoteCard>('PUT', `/api/notes/${noteId}/images/${imageId}/labels`, { regions }); }

  // ---- notebook documents (nibras.notebook/v1) ----
  /** Which surfaces the server allows. Cached for the session: a switch is not a per-request question. */
  private featuresCache: Promise<{ old_notes: boolean; notebook_pdf: string }> | null = null;
  features() {
    return (this.featuresCache ??= this.call<{ old_notes: boolean; notebook_pdf: string }>('GET', '/api/features'));
  }
  notebooks(limit = 50, cursor?: string) {
    const p = new URLSearchParams({ limit: String(limit) });
    if (cursor) p.set('cursor', cursor);
    return this.call<{ items: NbCard[]; next_cursor: string | null }>('GET', '/api/notebooks?' + p.toString());
  }
  notebook(id: number) { return this.call<NbCard>('GET', `/api/notebooks/${id}`); }
  createNotebook(b: { title?: string; subject_id?: number | null; lecture_id?: number | null; mode?: 'canvas' | 'page'; document?: NbDocument }) {
    return this.call<NbCard>('POST', '/api/notebooks', b);
  }
  /** Versioned save: `baseVersion` is the revision the editor holds. A 409 carries the server's own copy. */
  saveNotebook(id: number, baseVersion: number, requestId: string, document: NbDocument) {
    return this.call<NbCard>('PUT', `/api/notebooks/${id}`, { base_version: baseVersion, request_id: requestId, document });
  }
  notebookVersions(id: number, limit = 50) { return this.call<{ items: NbVersion[] }>('GET', `/api/notebooks/${id}/versions?limit=${limit}`); }
  notebookVersion(id: number, version: number) { return this.call<{ version: number; created_at: string; document: NbDocument }>('GET', `/api/notebooks/${id}/versions/${version}`); }
  restoreNotebook(id: number, version: number, baseVersion: number) {
    return this.call<NbCard>('POST', `/api/notebooks/${id}/restore`, { version, base_version: baseVersion, request_id: crypto.randomUUID() });
  }
  deleteNotebook(id: number) { return this.call<void>('DELETE', `/api/notebooks/${id}`); }

  // ---- assets: bytes behind the boundary, the document only stores id + version + checksum ----
  uploadAsset(file: File) {
    const fd = new FormData();
    fd.append('file', file, file.name);
    return this.sendForm<NbAsset>('/api/assets', fd);
  }
  stickerLibrary(subject = '') {
    return this.call<{ categories: { key: string; count: number }[]; items: NbStickerItem[]; interactive_count: number }>(
      'GET', `/api/stickers${subject ? `?subject=${encodeURIComponent(subject)}` : ''}`);
  }
  useSticker(id: number) { return this.call<NbStickerUse>('POST', `/api/stickers/${id}/use`); }
  modelLibrary(subject = '') {
    return this.call<{ categories: { key: string; count: number }[]; items: NbModelItem[]; mapped_count: number }>(
      'GET', `/api/models${subject ? `?subject=${encodeURIComponent(subject)}` : ''}`);
  }
  atlasAsset(assetId: number) {
    return this.call<{ asset_id: number; mapped: boolean; mesh_count: number;
      structures: { key: string; name_ar: string; name_en: string; meshes: string[] }[] }>(
      'GET', `/api/atlas/assets/${assetId}`);
  }
  atlasTree(organism = 'human') {
    return this.call<{ organism: { key: string; name_ar: string; name_en: string; domain: string } | null;
      systems: { key: string; name_ar: string; name_en: string;
        structures: { key: string; name_ar: string; name_en: string; latin: string; children: any[] }[] }[] }>(
      'GET', `/api/atlas/tree?organism=${encodeURIComponent(organism)}`);
  }
  atlasOrganisms() {
    return this.call<{ items: { key: string; name_ar: string; name_en: string; domain: string;
      variant_of: string | null; systems: number; structures: number }[] }>('GET', '/api/atlas/organisms');
  }
  atlasAnchor(structure: string, assetId: number) {
    return this.call<{ key: string; name_ar: string; name_en: string; meshes: string[] }>(
      'GET', `/api/atlas/anchor?structure=${encodeURIComponent(structure)}&asset_id=${assetId}`);
  }
  atlasLookup(assetId: number, mesh: string) {
    return this.call<{ structure_id: string | null; mesh: string; name_ar?: string; name_en?: string }>(
      'GET', `/api/atlas/lookup?asset_id=${assetId}&mesh=${encodeURIComponent(mesh)}`);
  }
  notebookExport() { return this.call<{ pdf: 'raster' | 'off'; selectable_text: boolean }>('GET', '/api/notebooks/export'); }
  assets() { return this.call<{ items: NbAsset[]; count: number }>('GET', '/api/assets'); }
  assetMeta(id: number) { return this.call<NbAsset>('GET', `/api/assets/${id}/meta`); }
  deleteAsset(id: number) { return this.call<void>('DELETE', `/api/assets/${id}`); }
  /** Same-origin, cookie-authenticated: an <image> in the board can point straight at it. */
  assetUrl(id: number) { return `/api/assets/${id}`; }
  deleteNoteImage(id: number, imageId: number) { return this.call('DELETE', `/api/notes/${id}/images/${imageId}`); }
  adminForm<T>(path: string, form: FormData) { return this.call<T>('POST', '/api/admin' + path, undefined, form); }
  admin<T>(method: string, path: string, body?: unknown) { return this.call<T>(method, '/api/admin' + path, body); }
}

const MESSAGES: Record<string, string> = {
  current_password_wrong: 'كلمة السر الحالية غلط.', confirm_phrase: 'اكتب «احذف حسابي» بالظبط للتأكيد.', admin_cannot_self_delete: 'حساب الأدمن مش بيتمسح من هنا.',
  whatsapp_number_invalid: 'رقم واتساب لازم يكون أرقام بس مع كود الدولة، من غير + أو مسافات.', bad_origin: 'الطلب جه من مصدر مش مسموح. حدّث الصفحة وجرب تاني.', not_ready: 'المحاضرة لسه مخلصتش. استنى لما تجهز.',
  reset_code_invalid: 'الكود غلط أو منتهي أو اتستخدم قبل كده. اطلب كود جديد.',
  reset_code_active: 'فيه كود لسه شغال للطالب ده. استنى لحد ما يتستخدم أو ينتهي (30 دقيقة).',
  account_deleted_restorable: 'الحساب ده اتمسح وبيتحفظ 15 يوم. كلّم الإدارة لو عايز ترجّعه.',
  not_restorable: 'الحساب ده مش قابل للاسترجاع (اتمسح نهائيًا أو مش محذوف).',
  account_deleted: 'الحساب ده محذوف. رجّعه الأول.',
  verify_code_invalid: 'الكود غلط أو منتهي أو اتستخدم. اطلب كود جديد من الإدارة.',
  verify_code_active: 'فيه كود لسه شغال للطالب ده. استنى لحد ما يتستخدم أو ينتهي (30 دقيقة).',
  not_pending: 'الحساب ده مش مستني تأكيد.',
  invalid_credentials: 'رقم الموبايل أو كلمة السر غلط.',
  rate_limited: 'محاولات كتير. استنى شوية وجرب تاني.',
  unauthenticated: 'سجل دخول الأول.',
  csrf: 'الجلسة محتاجة تحديث. اعمل ريفريش.',
  admin_only: 'الصفحة دي للإدارة بس.',
  not_found: 'مش موجود.',
  mb: 'الحصة لازم تكون رقم من 1 لـ5000 م.ب.',
  days: 'عدد الأيام لازم يكون من 1 لـ400.',
  choice: 'اختيار غير صالح.',
  question_length: 'السؤال لازم يكون من حرفين لـ600 حرف.',
  cannot_retry: 'المحاضرة دي مش ممكن تتعاد.',
  not_awaiting_approval: 'التشغيل ده مش مستني موافقة.',
  already_answered: 'السؤال ده اتجاوب قبل كده.',
  note_not_found: 'الملاحظة مش موجودة.', note_too_long: 'الملاحظة أطول من الحد المسموح.', too_many_notes: 'وصلت للحد الأقصى من الملاحظات.',
  too_many_images: 'الملاحظة دي وصلت للحد الأقصى من الصور (10).', image_too_large: 'الصورة أكبر من 1.5 م.ب.', unsupported_image: 'المدعوم صور PNG أو JPEG أو WebP بس.',
  attribution_required: 'الترخيص ده محتاج سطر نسب (credit).', attribution_too_long: 'سطر النسب طويل.', author_required: 'اسم المؤلف مطلوب.', bad_faculty: 'اختار كلية أو «كل الكليات».', bad_subjects: 'المواد بالإنجليزي صغير وبينها فاصلة، بحد أقصى ٨.', unknown_subject: 'المادة دي مش موجودة في مكتبة كليتك.', bad_title: 'العنوان فاضي أو طويل.', item_not_found: 'العنصر مش موجود.', license_not_allowed: 'الترخيص ده مش مسموح. المسموح تراخيص مفتوحة بس.', model_too_large: 'ملف المجسم كبير.', preview_too_large: 'الصورة المصغّرة كبيرة.', source_url_must_be_https: 'رابط المصدر لازم يبدأ بـ https.', unsupported_model: 'ملف المجسم لازم يكون GLB سليم.',
  quota_exceeded: 'مساحتك مش مكفية. امسح حاجة قديمة.', bad_kind: 'نوع غير صالح.',
  exam_title: 'عنوان الامتحان لازم يكون من حرفين لـ120 حرف.', exam_body_size: 'نص الامتحان لازم يكون من 20 لـ60 ألف حرف.', too_many_exams: 'وصلت للحد الأقصى من الامتحانات (20).', exam_not_found: 'الامتحان مش موجود.', subject_not_found: 'المادة مش موجودة.', unknown_section: 'الجزء ده مش موجود.', unknown_language: 'اللغة دي مش متاحة.',
  unknown_concept: 'المفهوم ده مش في خريطة المحاضرة.',
  account_locked: 'حسابك مقفول دلوقتي، فمش هينفع أشغّل الذكاء الاصطناعي. المحتوى المحفوظ لسه متاح للقراءة.',
  timeout: 'الطلب خد وقت أطول من المتوقع. جرّب تاني.',
  network: 'النت قطع شوية. اتأكد من الاتصال وجرّب تاني.',
  ai_not_connected: 'الذكاء الاصطناعي لسه مش متوصّل. الإدارة بتضيف المفتاح دلوقتي.',
  ai_disabled: 'خدمة الذكاء الاصطناعي متوقفة حاليًا من الإدارة.',
  provider_error: 'مزوّد الذكاء الاصطناعي مردّش. جرّب تاني بعد شوية.',
  no_grounded_question: 'مقدرتش أطلع سؤال مدعوم بنص المحاضرة للمفهوم ده.',
  no_grounded_cards: 'مقدرتش أطلع بطاقات مدعومة بنص المحاضرة للمفهوم ده.',
  bad_quiz_options: 'اختيارات السؤال مش مظبوطة. رجّعها زي ما كانت وجرّب تاني.',
};

export const STATUS: Record<string, { label: string; tone: string; busy: boolean }> = {
  queued: { label: 'في الدور', tone: 'info', busy: true },
  transcribing: { label: 'بيتفرّغ الصوت', tone: 'info', busy: true },
  converting: { label: 'بيتحول لنص', tone: 'info', busy: true },
  processing: { label: 'بيتذاكر', tone: 'info', busy: true },
  awaiting_approval: { label: 'مستني موافقة الإدارة', tone: 'warn', busy: false },
  ready: { label: 'جاهز', tone: 'ok', busy: false },
  failed: { label: 'فشل', tone: 'bad', busy: false },
  needs_ai: { label: 'مستني الذكاء الاصطناعي', tone: 'warn', busy: false },
};

export function mb(n: number) { const en = typeof document !== 'undefined' && document.documentElement.lang === 'en'; return n < 1048576 ? (n / 1024).toFixed(0) + (en ? ' KB' : ' ك.ب') : (n / 1048576).toFixed(n < 1048576 * 10 ? 1 : 0) + (en ? ' MB' : ' م.ب'); }

export interface Layout { x: number; y: number; scale: number; rot: number }
export interface MySticker { id: number; note_id: number; bytes: number; url: string }
/** What the AI review of one note returns: nothing is stored, it is shown and then gone. */
export interface NoteReview { summary: string; strengths: string[]; gaps: string[]; corrections: { text: string; issue: string; fix: string }[]; questions: string[]; flagged: string[]; chunks: number; truncated: boolean; provider?: string }
export interface NoteImg { id: number; kind: 'drawing' | 'image' | 'sticker'; bytes: number; url: string; attribution?: string | null; layout?: Layout | null; labels?: Region[] }
export interface Region { x: number; y: number; w: number; h: number; text: string }
export interface MySubjectsState { chosen: string[]; available: string[] }
export interface LibItem { id: number; title: string; title_en: string; kind: 'image' | 'model3d'; subjects: string[]; topic: string; preview_url: string; model_url: string | null; model_bytes: number; attribution: string; license_name: string }
export interface FlashCard { id: number; front: string; back: string; lecture_id: number | null; source: string; reps: number; interval_days: number; due_at: string }
export interface SceneObj { id: string; type: 'stroke' | 'marker' | 'arrow' | 'rect' | 'ellipse' | 'text' | 'frame' | 'comment' | 'model3d' | 'image'; x: number; y: number; w: number; h: number; color: string; text?: string; points?: number[][]; item_id?: number | null; image_id?: number | null; z?: 'above' | 'below'; replies?: Reply[]; resolved?: boolean; width?: number; alpha?: number }
export interface Reply { id: string; text: string; at: string }
export interface AiUsage { requests_used: number; requests_limit: number | null; tokens_used: number; tokens_limit: number | null; blocked: boolean; trial_questions_left: number | null; answers_from_cache_today: number; resets_at: string; ai_enabled: boolean }
export interface ChatList { active: number; chats: { id: number; title: string; count: number }[] }
export interface NoteCard { scene?: SceneObj[]; id: number; title: string; body: string; tags?: string[]; lecture_id: number | null; updated_at: string; images: NoteImg[] }

// ---- notebook documents (nibras.notebook/v1), see docs/NOTEBOOK_DOCUMENT_SCHEMA.md ----
export type NbElementType = 'text' | 'heading' | 'paragraph' | 'list' | 'stroke' | 'highlighter' | 'image' | 'sticker' | 'sticker3d' | 'model3d' | 'annotation'
  | 'model_scene' | 'arrow' | 'line' | 'shape' | 'table' | 'sticky' | 'card' | 'reference' | 'lecture_excerpt';
/** Position and size as fractions of the board/page, so a notebook opens the same on any screen. */
export interface NbGeometry { x: number; y: number; w: number; h: number; rotation?: number; scale?: number }
export interface NbStructureNote {
  id: string; text: string; structure_id?: string; mesh?: string;
  /** The spot on the model, in the model's own coordinate space. */
  point?: number[]; at?: string;
}
export interface NbContent {
  text?: string; points?: number[][]; color?: string; width?: number; alpha?: number;
  asset_id?: number; asset_version?: number; camera?: { position?: number[]; target?: number[]; zoom?: number };
  structure?: string; structure_id?: string; systems?: string[]; annotations?: NbStructureNote[]; hidden?: string[]; isolated?: string[]; meta?: Record<string, string | number | boolean>;
}
export interface NbStyle {
  font_size?: number; font_weight?: number; align?: 'start' | 'center' | 'end' | 'justify';
  color?: string; background?: string; opacity?: number; stroke_dash?: 'solid' | 'dashed' | 'dotted';
  font_style?: 'normal' | 'italic'; underline?: boolean; strike?: boolean; line_height?: number; dir?: 'auto' | 'rtl' | 'ltr';
}
export interface NbRef { kind: 'library_asset' | 'note_image' | 'lecture' | 'medical_source' | 'upload'; id: number; version?: number | null }
export interface NbElement {
  id: string; type: NbElementType; geometry: NbGeometry; z: number; locked?: boolean; group_id?: string | null;
  content: NbContent; style?: NbStyle; refs?: NbRef[]; created_at?: string; updated_at?: string; owner_id?: number | null;
}
export interface NbPage { size: string; width_pt: number; height_pt: number; background: string; margin_pt: number }
export interface NbPageBlock {
  id: string; size: 'canvas' | 'a4' | 'a5' | 'letter' | 'custom';
  width_pt: number; height_pt: number; background: string; margin_pt: number; elements: NbElement[];
}
export interface NbDocument {
  schema: string; schema_version: number; mode: 'canvas' | 'page'; page?: NbPage | null;
  elements: NbElement[]; assets?: { kind: string; id: number; version: number }[]; meta?: Record<string, string | number | boolean>;
  /** Version 2 documents carry one block per page and leave `elements` empty. */
  pages?: NbPageBlock[] | null;
}
export interface NbAsset {
  id: number; kind: 'image' | 'model3d'; mime: string; byte_size: number; sha256: string; version: number;
  width: number | null; height: number | null; created_at: string; url: string;
}
export interface NbStickerItem {
  library_id: number; title: string; title_en: string; topic: string; kind: 'image' | 'model3d';
  interactive: boolean; categories: string[]; attribution: string; thumb: string;
}

export interface NbModelItem extends NbStickerItem {
  source_url: string; license: string;
  /** What the atlas knows about this model's meshes: an unmapped model says so before it is placed. */
  atlas: { mapped: boolean; structures: number };
}
export interface NbStickerUse {
  asset_id: number; asset_version: number; kind: string; interactive: boolean;
  attribution: string; title: string; library_id: number;
}
export interface NbCard {
  id: number; title: string; subject_id: number | null; lecture_id: number | null; mode: string; version: number; schema_version: number;
  faculty_id: string; doc_bytes: number; element_count: number; created_at: string; updated_at: string; document?: NbDocument;
}
export interface NbVersion { version: number; doc_bytes: number; element_count: number; request_id: string | null; created_at: string; created_by: number | null }

export interface ExamCard { id: number; subject_id: number; title: string; lecturer: string; chars: number; questions: number }
export interface Emphasis { exams: number; total_questions: number; small_sample: boolean; concepts: { concept: string; questions: number; examples: { exam: string; text: string }[] }[]; no_match: string[] }
