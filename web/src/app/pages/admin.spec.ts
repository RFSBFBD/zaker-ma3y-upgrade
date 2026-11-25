import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { AdminPage } from './admin';

describe('Admin run status', () => {
  const a = () => TestBed.runInInjectionContext(() => new AdminPage());
  it('never shows awaiting approval together with an approved run', () => {
    expect(a().runStatus({ status: 'awaiting_approval', approved: true })).toBe('موافق عليه، مستني الـworker');
    expect(a().runStatus({ status: 'awaiting_approval', approved: false })).toBe('مستني موافقة');
  });
  it('translates final statuses', () => {
    expect(a().runStatus({ status: 'done' })).toBe('خلص');
    expect(a().runStatus({ status: 'failed' })).toBe('فشل');
  });
});
