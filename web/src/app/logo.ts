import { Component, input } from '@angular/core';

/**
 * علامة ذاكر معي: الكتاب المفتوح، نفس العلامة اللي على اللاندنج.
 * لون الصفحات بيجي من --brand-mark، وحدّها من --mark-line.
 * الوردي الفاتح لوحده تباينه 2.26 على الورق، فالحدّ (1.25) هو اللي بيمشي معاه على 3:1
 * من غير ما نغيّر لون الهوية نفسه.
 */
@Component({
  selector: 'nb-logo',
  template: `
    <svg [attr.width]="size()" [attr.height]="size()" viewBox="0 0 48 48" role="img" aria-label="ذاكر معي">
      <path d="M23 12c-4-2.6-10-3.6-16.4-3a2 2 0 0 0-1.8 2v22.4c0 1.3 1.1 2.3 2.4 2.2 5.8-.5 11.2.2 15.8 2.3V12z" fill="var(--brand-mark,#E8899B)" stroke="var(--mark-line,#E8899B)" stroke-width="1.25" stroke-linejoin="round"/>
      <path d="M25 12c4-2.6 10-3.6 16.4-3a2 2 0 0 1 1.8 2v22.4c0 1.3-1.1 2.3-2.4 2.2-5.8-.5-11.2.2-15.8 2.3V12z" fill="var(--brand-mark,#E8899B)" stroke="var(--mark-line,#E8899B)" stroke-width="1.25" stroke-linejoin="round"/>
      <path d="M24 11.2v27.6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>
    </svg>`,
})
export class Logo { size = input(40); }

