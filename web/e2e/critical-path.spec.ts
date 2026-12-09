// The critical path, in one browser: sign in, add a subject, upload a text lecture, wait for the extraction, ask for
// cards with the concept field empty, then ask a question and read an answer that carries a citation.
// It runs against the real API on a throwaway database with a scripted model (see e2e/run.py).
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const BASE = process.env.E2E_BASE!;
const PHONE = process.env.E2E_PHONE!;
const PASSWORD = process.env.E2E_PASSWORD!;

const LECTURE = `## صفحة 1

الكتلة الخيالية بتتقاس بوحدة اسمها الزورب، والزورب بيتحسب من عدد اللمعان في الثانية.
الجهاز الأزرق بيسجل اللمعان كل دقيقة، والاختبار الأخير بيتم بالجهاز الأزرق مرتين.

## صفحة 2

لما اللمعان يزيد، الزورب بيزيد معاه بنفس النسبة، وده اللي بيخلي الجهاز الأزرق هو المرجع في القياس.
`;

test('critical path: upload, extract, cards, question with a citation', async ({ page, request }) => {
  test.setTimeout(240_000);

  // One API session for the whole test: the request context keeps its cookies, so later calls are authenticated.
  const login = await request.post(BASE + '/api/auth/login', {
    data: { phone: PHONE, password: PASSWORD }, headers: { origin: BASE },
  });
  const csrf = (await login.json()).csrf as string;
  expect(login.ok(), 'the API session opens').toBeTruthy();

  await page.goto(BASE + '/login', { waitUntil: 'domcontentloaded' });
  await page.fill('#p', PHONE);
  await page.fill('#w', PASSWORD);
  await page.locator('button[type=submit]').first().click();
  await expect(page.locator('#new-lecture')).toBeVisible({ timeout: 30_000 });

  // A subject comes first: with none, the home panel only offers the subject form.
  if (await page.locator('#sn').isVisible().catch(() => false)) {
    await page.fill('#sn', 'مادة E2E');
    await page.getByText('إضافة', { exact: true }).first().click();
    await page.waitForTimeout(2500);
  }
  if (!(await page.locator('input[type=file]').count())) {
    await page.click('#new-lecture');
    await page.waitForTimeout(2000);
  }

  const file = path.join(os.tmpdir(), 'e2e-lecture.txt');
  fs.writeFileSync(file, LECTURE, 'utf8');
  await page.locator('input[type=file]').first().setInputFiles(file);

  // Extraction runs in-process (MSP_INLINE_JOBS=1), so the lecture reaches ready without a worker.
  let lecture: { id: number } | undefined;
  for (let i = 0; i < 40 && !lecture; i++) {
    await page.waitForTimeout(2000);
    const r = await request.get(BASE + '/api/lectures');
    const rows: { id: number; source: string; status: string }[] = await r.json();
    lecture = rows.find((l) => l.source === 'text' && l.status === 'ready');
    if (rows.some((l) => l.status === 'failed')) throw new Error('the uploaded lecture failed: ' + JSON.stringify(rows));
  }
  expect(lecture, 'the uploaded lecture is ready').toBeTruthy();

  // Cards with the concept field left empty: the whole-lecture path.
  await page.goto(BASE + '/البطاقات', { waitUntil: 'domcontentloaded' });
  await page.selectOption('#gl', String(lecture!.id));
  await page.fill('#gc', '');
  await page.click('#genbtn');
  await expect(page.locator('#genmsg')).toContainText('بطاق', { timeout: 120_000 });

  // A question about the lecture, answered with a citation.
  const ask = await request.post(`${BASE}/api/lectures/${lecture!.id}/ask`, {
    data: { question: 'الزورب بيتحسب من إيه؟', request_id: 'e2e-' + Date.now() },
    headers: { origin: BASE, 'x-csrf-token': csrf },
  });
  const answer = await ask.json();
  expect(ask.status(), JSON.stringify(answer)).toBe(200);
  expect(answer.abstained, 'the answer is grounded, not an abstain').toBeFalsy();
  expect(Array.isArray(answer.cites) && answer.cites.length > 0, 'the answer cites a segment').toBeTruthy();
  expect(String(answer.answer || '').length).toBeGreaterThan(10);
});
