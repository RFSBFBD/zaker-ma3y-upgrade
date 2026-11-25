import { Component, input } from '@angular/core';

/** Brand mark drawn in code: a lamp flame over an open page. */
@Component({
  selector: 'nb-logo',
  template: `
    <svg [attr.width]="size()" [attr.height]="size()" viewBox="0 0 48 48" role="img" aria-hidden="true">
      <rect width="48" height="48" rx="14" fill="#10202f"/>
      <path d="M8 31c6-3 11-3 16 1 5-4 10-4 16-1v6c-6-3-11-3-16 1-5-4-10-4-16-1z" fill="#0e7c73"/>
      <path d="M24 9c5 6 8 9 8 14a8 8 0 0 1-16 0c0-3 1-5 3-7 0 3 2 4 3 4-1-4 0-7 2-11z" fill="#f0a61f"/>
      <path d="M24 20c2 2 3 3.500 3 5.500a3 3 0 0 1-6 0c0-1 .5-2 1.500-2.500.2 1 .8 1.500 1.500 1.500-.5-1.800-.5-3 0-4.500z" fill="#e2552d"/>
    </svg>`,
})
export class Logo { size = input(40); }
