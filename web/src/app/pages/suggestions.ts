import { Component, inject, OnInit, signal } from '@angular/core';
import { Api } from '../api';
import { T } from '../i18n';

interface Sug { code: string; level: string; text: string; action: { type: string; provider_id?: number; label: string } | null }

/** Admin-only: what the system noticed about itself. Nothing changes until the admin presses a button. Built from counts, never student text. */
@Component({
  selector: 'suggestions-page',
  imports: [T],
  template: `
  <h1>{{ 'اقتراحات النظام' | t:'System suggestions' }}</h1>
  <p class="muted small">{{ 'النظام بيراقب نفسه وبيقترح. مفيش حاجة بتتغير من غير ما تدوس على الزرار.' | t:'The system watches itself and suggests. Nothing changes unless you press the button.' }}</p>
  @if (done()) { <p class="ok" role="status" id="sg-done">{{ done() }}</p> }
  @if (rows().length === 0) { <p class="muted" id="sg-empty">{{ 'مفيش اقتراحات دلوقتي.' | t:'No suggestions right now.' }}</p> }
  @for (r of rows(); track $index) {
    <section class="card" [attr.data-sg]="r.code"><p [class.warn]="r.level === 'warn'">{{ r.text }}</p>
      @if (r.action) { <button class="btn teal small apply" (click)="apply(r)">{{ r.action.label }}</button> }
    </section>
  }`,
})
export class SuggestionsPage implements OnInit {
  private api = inject(Api);
  rows = signal<Sug[]>([]); done = signal('');
  async ngOnInit() { await this.load(); }
  async load() { try { this.rows.set(await this.api.admin('GET', '/suggestions') as Sug[]); } catch { this.rows.set([]); } }
  async apply(r: Sug) {
    if (!r.action) return;
    try { await this.api.admin('POST', '/suggestions/apply', { action: r.action.type, provider_id: r.action.provider_id }); this.done.set('اتنفّذ.'); } catch { this.done.set('معرفناش ننفّذ دلوقتي. جرّب كمان شوية.'); }
    await this.load();
  }
}
