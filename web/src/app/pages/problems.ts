import { Component, inject, OnInit, signal } from '@angular/core';
import { Api } from '../api';
import { T } from '../i18n';

interface Row { id: number; account: string; phone: string; source: string; code: string; detail: string; count: number; status: string; last_at: string }

/** Admin-only problem log: the real technical reason per account, with a "solved" button that tells the student. No lecture or chat content is ever stored here. */
@Component({
  selector: 'problems-page',
  imports: [T],
  template: `
  <h1>{{ 'سجل المشاكل' | t:'Problem log' }}</h1>
  <p class="row"><button class="btn small" [class.teal]="tab() === 'open'" (click)="show('open')" id="tab-open">{{ 'مفتوحة' | t:'Open' }}</button>
    <button class="btn small" [class.teal]="tab() === 'resolved'" (click)="show('resolved')" id="tab-resolved">{{ 'اتحلت' | t:'Solved' }}</button></p>
  @if (rows().length === 0) { <p class="muted" id="empty">{{ 'مفيش مشاكل.' | t:'No problems.' }}</p> }
  @for (r of rows(); track r.id) {
    <section class="card" [attr.data-err]="r.id">
      <b>{{ r.account }}</b> <span class="small muted" dir="ltr">{{ r.phone }}</span>
      <p class="small" dir="ltr">{{ r.source }} / {{ r.code }} x{{ r.count }}</p>
      <p class="small" dir="ltr">{{ r.detail }}</p>
      <p class="small muted" dir="ltr">{{ r.last_at }}</p>
      @if (r.status === 'open') { <button class="btn teal small resolve" (click)="resolve(r)">{{ 'تم الحل' | t:'Solved' }}</button> }
    </section>
  }`,
})
export class ProblemsPage implements OnInit {
  private api = inject(Api);
  rows = signal<Row[]>([]); tab = signal('open');
  ngOnInit() { void this.show('open'); }
  async show(s: string) { this.tab.set(s); try { this.rows.set(await this.api.adminErrors(s)); } catch { this.rows.set([]); } }
  async resolve(r: Row) { await this.api.resolveError(r.id); await this.show(this.tab()); }
}
