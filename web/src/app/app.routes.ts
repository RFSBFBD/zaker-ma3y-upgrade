import { inject } from '@angular/core';
import { Router, Routes } from '@angular/router';
import { Api } from './api';

const authed = () => inject(Api).me() ? true : inject(Router).createUrlTree(['/login']);
const guest = () => inject(Api).me() ? inject(Router).createUrlTree(['/الرئيسية']) : true;
const admin = () => inject(Api).me()?.user.role === 'admin' ? true : inject(Router).createUrlTree(['/الرئيسية']);
/** The old notes workspace is off by default. With the switch off its route lands on the notebook list instead. */
const oldNotes = async () => {
  const api = inject(Api); const router = inject(Router);
  const f = await api.features();
  return f.old_notes ? true : router.createUrlTree(['/notebooks']);
};

export const routes: Routes = [
  { path: 'login', canActivate: [guest], loadComponent: () => import('./pages/auth').then(m => m.LoginPage) },
  { path: 'forgot-password', canActivate: [guest], loadComponent: () => import('./pages/auth').then(m => m.ForgotPage) },
  { path: 'signup', canActivate: [guest], loadComponent: () => import('./pages/auth').then(m => m.SignupPage) },
  // The old Arabic links keep working: every one of them redirects to its English route, so no saved link or message breaks.
  { path: 'دخول', redirectTo: 'login' },
  { path: 'نسيت-كلمة-السر', redirectTo: 'forgot-password' },
  { path: 'تسجيل', redirectTo: 'signup' },
  { path: '', loadComponent: () => import('./pages/landing').then(m => m.LandingPage) },
  { path: 'الرئيسية', canActivate: [authed], loadComponent: () => import('./pages/home').then(m => m.HomePage) },
  { path: 'app', redirectTo: 'الرئيسية' },
  { path: 'محاضرة/:id', canActivate: [authed], loadComponent: () => import('./pages/lecture').then(m => m.LecturePage) },
  { path: 'notebooks', canActivate: [authed], loadComponent: () => import('./pages/notebooks-list').then(m => m.NotebooksList) },
  { path: 'النوتبوك', canActivate: [authed], loadComponent: () => import('./pages/notebooks-list').then(m => m.NotebooksList) },
  // The old notes workspace, kept whole behind a switch that is off: no release needed to bring it back if something
  // turns out to be missing from the notebook, and no student sees two note surfaces at once.
  { path: 'ملاحظات-قديمة', canActivate: [authed, oldNotes], loadComponent: () => import('./pages/notebook').then(m => m.NotebookPage) },
  { path: 'notebook/:id', canActivate: [authed], loadComponent: () => import('./pages/notebook-editor').then(m => m.NotebookEditor) },
  { path: 'الخطة', canActivate: [authed], loadComponent: () => import('./pages/plan').then(m => m.PlanPage) },
  { path: 'التقدم', canActivate: [authed], loadComponent: () => import('./pages/progress').then(m => m.ProgressPage) },
  { path: 'البطاقات', canActivate: [authed], loadComponent: () => import('./pages/flashcards').then(m => m.FlashcardsPage) },
  { path: 'حسابي', canActivate: [authed], loadComponent: () => import('./pages/account').then(m => m.AccountPage) },
  { path: 'الإدارة', canActivate: [authed, admin], loadComponent: () => import('./pages/admin').then(m => m.AdminPage) },
  { path: 'الإدارة/الذكاء', canActivate: [authed, admin], loadComponent: () => import('./pages/ai-admin').then(m => m.AiAdminPage) },
  { path: 'الإدارة/مراجعة-الأجوبة', canActivate: [authed, admin], loadComponent: () => import('./pages/qa').then(m => m.QaReviewPage) },
  { path: 'الإدارة/المكتبة-الطبية', canActivate: [authed, admin], loadComponent: () => import('./pages/knowledge').then(m => m.KnowledgeAdminPage) },
  { path: 'الإدارة/سجل-المشاكل', canActivate: [authed, admin], loadComponent: () => import('./pages/problems').then(m => m.ProblemsPage) },
  { path: 'الإدارة/اقتراحات', canActivate: [authed, admin], loadComponent: () => import('./pages/suggestions').then(m => m.SuggestionsPage) },
  { path: 'أجوبة-مراجعة', canActivate: [authed], loadComponent: () => import('./pages/qa').then(m => m.SharedAnswersPage) },
  { path: '**', redirectTo: '' },
];
