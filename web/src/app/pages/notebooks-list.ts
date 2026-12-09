import { Component, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Api, NbCard } from '../api';
import { T } from '../i18n';

/** The notebook is the only notes surface: this page is where a student lands, picks up a notebook, or starts one. */
@Component({
  selector: 'nb-notebooks-list',
  imports: [RouterLink, T],
  template: `
    <div class="row">
      <h1 class="grow">{{ 'النوتبوك' | t:'Notebooks' }}</h1>
      <button class="btn" type="button" (click)="create()" [disabled]="busy()" data-act="new-notebook">
        {{ busy() ? '…' : ('نوتبوك جديد' | t:'New notebook') }}
      </button>
    </div>

    @if (error()) { <p class="err" role="alert">{{ error() }}</p> }

    @if (loading()) {
      <p class="muted">{{ 'بنحمّل نوتبوكاتك…' | t:'Loading your notebooks…' }}</p>
    } @else if (!items().length) {
      <p class="muted">{{ 'مفيش نوتبوكات لسه. دوس «نوتبوك جديد» وابدأ تكتب أو تحط مجسم من المكتبة.' | t:'No notebooks yet. Start one and write, or place a model from the library.' }}</p>
    } @else {
      <div class="nb-list">
        @for (n of items(); track n.id) {
          <a class="nb-item" [routerLink]="['/notebook', n.id]">
            <b dir="auto">{{ n.title || ('نوتبوك' | t:'Notebook') }}</b>
            <small>{{ n.element_count }} {{ 'عنصر' | t:'elements' }} · {{ n.updated_at.slice(0, 10) }}</small>
          </a>
        }
      </div>
    }
  `,
  styles: [`
    .nb-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px; margin-top: 14px; }
    .nb-item { display: flex; flex-direction: column; gap: 4px; padding: 12px; border: 1px solid var(--line, #E7DFD3);
      border-radius: 12px; background: var(--card, #FFFDF8); text-decoration: none; color: inherit; }
    .nb-item small { color: var(--muted, #6B6560); }
    .muted { color: var(--muted, #6B6560); }
    .err { color: #8C2B1E; }
  `],
})
export class NotebooksList implements OnInit {
  private api = inject(Api);
  private router = inject(Router);
  readonly items = signal<NbCard[]>([]);
  readonly loading = signal(true);
  readonly busy = signal(false);
  readonly error = signal('');

  async ngOnInit() { await this.load(); }

  async load() {
    this.loading.set(true);
    try {
      const r = await this.api.notebooks();
      this.items.set(r.items);
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : String(e));
    } finally {
      this.loading.set(false);
    }
  }

  async create() {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const card = await this.api.createNotebook({ title: 'نوتبوك جديد', mode: 'page' });
      await this.router.navigate(['/notebook', card.id]);
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : String(e));
    } finally {
      this.busy.set(false);
    }
  }
}
