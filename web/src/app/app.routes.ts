import { inject } from '@angular/core';
import { Router, Routes } from '@angular/router';
import { Api } from './api';

const authed = () => inject(Api).me() ? true : inject(Router).createUrlTree(['/دخول']);
const guest = () => inject(Api).me() ? inject(Router).createUrlTree(['/']) : true;
const admin = () => inject(Api).me()?.user.role === 'admin' ? true : inject(Router).createUrlTree(['/']);

export const routes: Routes = [
  { path: 'دخول', canActivate: [guest], loadComponent: () => import('./pages/auth').then(m => m.LoginPage) },
  { path: 'نسيت-كلمة-السر', canActivate: [guest], loadComponent: () => import('./pages/auth').then(m => m.ForgotPage) },
  { path: 'تسجيل', canActivate: [guest], loadComponent: () => import('./pages/auth').then(m => m.SignupPage) },
  { path: '', canActivate: [authed], loadComponent: () => import('./pages/home').then(m => m.HomePage) },
  { path: 'محاضرة/:id', canActivate: [authed], loadComponent: () => import('./pages/lecture').then(m => m.LecturePage) },
  { path: 'النوتبوك', canActivate: [authed], loadComponent: () => import('./pages/notebook').then(m => m.NotebookPage) },
  { path: 'الخطة', canActivate: [authed], loadComponent: () => import('./pages/plan').then(m => m.PlanPage) },
  { path: 'التقدم', canActivate: [authed], loadComponent: () => import('./pages/progress').then(m => m.ProgressPage) },
  { path: 'البطاقات', canActivate: [authed], loadComponent: () => import('./pages/flashcards').then(m => m.FlashcardsPage) },
  { path: 'حسابي', canActivate: [authed], loadComponent: () => import('./pages/account').then(m => m.AccountPage) },
  { path: 'الإدارة', canActivate: [authed, admin], loadComponent: () => import('./pages/admin').then(m => m.AdminPage) },
  { path: 'الإدارة/الذكاء', canActivate: [authed, admin], loadComponent: () => import('./pages/ai-admin').then(m => m.AiAdminPage) },
  { path: 'الإدارة/مراجعة-الأجوبة', canActivate: [authed, admin], loadComponent: () => import('./pages/qa').then(m => m.QaReviewPage) },
  { path: 'الإدارة/سجل-المشاكل', canActivate: [authed, admin], loadComponent: () => import('./pages/problems').then(m => m.ProblemsPage) },
  { path: 'الإدارة/اقتراحات', canActivate: [authed, admin], loadComponent: () => import('./pages/suggestions').then(m => m.SuggestionsPage) },
  { path: 'أجوبة-مراجعة', canActivate: [authed], loadComponent: () => import('./pages/qa').then(m => m.SharedAnswersPage) },
  { path: '**', redirectTo: '' },
];
