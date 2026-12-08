import { Injectable, inject } from '@angular/core';
import { NavigationEnd, Router } from '@angular/router';
import { filter } from 'rxjs';
import { Prefs } from './i18n';

/**
 * Page analytics from the browser side: a page view on every navigation, plus named events for the few things
 * worth counting (signup done, login done, lecture opened, AI asked...). The admin reads them on the analytics page.
 *
 * Nothing here can break a screen: every call is wrapped, the queue is flushed best-effort with sendBeacon, and a
 * failed send is simply dropped. The payload carries a random visitor id this browser made, a random session id,
 * the path, the referrer and campaign tags, a coarse device word and the UI language/mode. It never carries the
 * student's name, phone, lecture text or anything they typed - the server links the account from the session
 * cookie when there is one.
 */
const VID = 'nb.vid';
const SID = 'nb.sid';
const UTM = 'nb.utm';

export type TrackEvent = {
  visitor_id: string;
  session_id: string;
  kind: 'pageview' | 'event';
  name?: string;
  path: string;
  referrer?: string;
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  device: string;
  lang: string;
  mode: string;
  ms?: number;
};

@Injectable({ providedIn: 'root' })
export class Tracker {
  private prefs = inject(Prefs);
  private queue: TrackEvent[] = [];
  private timer: ReturnType<typeof setTimeout> | null = null;
  private startedAt = Date.now();
  private lastPath = '';
  private started = false;

  /** Called once by the app shell: tracks the page the browser landed on and every navigation after it. */
  start(router: Router) {
    if (this.started) return;
    this.started = true;
    router.events.pipe(filter(e => e instanceof NavigationEnd)).subscribe(e => {
      const path = this.clean((e as NavigationEnd).urlAfterRedirects || (e as NavigationEnd).url);
      this.leave();
      this.lastPath = path;
      this.startedAt = Date.now();
      this.push({ kind: 'pageview', path });
    });
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'hidden') { this.leave(); this.flush(true); }
      });
    }
  }

  /** A named event. Keep the names short and stable: the admin report groups by them. */
  event(name: string, path?: string) {
    try { this.push({ kind: 'event', name, path: path ?? this.lastPath }); } catch { /* never break a screen */ }
  }

  private leave() {
    if (!this.lastPath) return;
    const ms = Date.now() - this.startedAt;
    if (ms > 900) this.push({ kind: 'pageview', path: this.lastPath, ms });   // time on the page we just left
  }

  private push(e: Partial<TrackEvent> & { kind: 'pageview' | 'event'; path: string }) {
    const utm = this.campaign();
    this.queue.push({
      visitor_id: this.id(VID, true), session_id: this.id(SID, false),
      referrer: this.referrer(), device: this.device(),
      lang: this.prefs.lang(), mode: this.prefs.mode(),
      ...utm,
      ...e,
    } as TrackEvent);
    if (this.queue.length >= 10) this.flush();
    else if (!this.timer) this.timer = setTimeout(() => this.flush(), 1200);
  }

  flush(beacon = false) {
    if (this.timer) { clearTimeout(this.timer); this.timer = null; }
    const events = this.queue.splice(0, 25);
    if (!events.length) return;
    const body = JSON.stringify({ events });
    try {
      if (beacon && typeof navigator !== 'undefined' && navigator.sendBeacon) {
        navigator.sendBeacon('/api/track', new Blob([body], { type: 'application/json' }));
        return;
      }
      void fetch('/api/track', { method: 'POST', headers: { 'content-type': 'application/json' }, body, keepalive: true })
        .catch(() => undefined);
    } catch { /* analytics is never worth an error on the page */ }
  }

  private clean(url: string) { return (url || '/').split('?')[0].split('#')[0] || '/'; }

  /** Only an external referrer is interesting; the app's own internal navigation is not a source. */
  private referrer() {
    try {
      const r = document.referrer || '';
      if (!r) return '';
      const here = location.host;
      return r.includes('//' + here) ? '' : r.slice(0, 300);
    } catch { return ''; }
  }

  /** Campaign tags, remembered for the session so a later page view keeps the source that brought the visitor. */
  private campaign(): { utm_source?: string; utm_medium?: string; utm_campaign?: string } {
    try {
      const q = new URLSearchParams(location.search);
      const now = { utm_source: q.get('utm_source') || '', utm_medium: q.get('utm_medium') || '', utm_campaign: q.get('utm_campaign') || '' };
      if (now.utm_source || now.utm_medium || now.utm_campaign) {
        sessionStorage.setItem(UTM, JSON.stringify(now));
        return now;
      }
      const saved = sessionStorage.getItem(UTM);
      return saved ? JSON.parse(saved) : {};
    } catch { return {}; }
  }

  private device() {
    try {
      const w = Math.min(innerWidth || 0, innerHeight || 0);
      const ua = navigator.userAgent || '';
      if (/iPad|Tablet/i.test(ua) || (w >= 600 && w < 900)) return 'tablet';
      return w && w < 600 ? 'mobile' : 'desktop';
    } catch { return ''; }
  }

  private id(key: string, persistent: boolean) {
    try {
      const store = persistent ? localStorage : sessionStorage;
      let v = store.getItem(key);
      if (!v) { v = rand(); store.setItem(key, v); }
      return v;
    } catch { return rand(); }
  }
}

function rand() {
  try { return crypto.randomUUID().replace(/-/g, '').slice(0, 24); }
  catch { return Math.random().toString(36).slice(2) + Date.now().toString(36); }
}
