import fs from 'node:fs';
import path from 'node:path';
import { launchChromium } from './playwright_runtime.mjs';

const target = JSON.parse(process.env.COLLABORATION_REALTIME_TARGET || '{}');
const messageToken = String(process.env.MESSAGE_TOKEN || '').trim();
const frontendUrl = String(process.env.FRONTEND_URL || '').replace(/\/+$/, '');
const database = String(process.env.DB_NAME || '').trim();
const password = String(process.env.E2E_PASSWORD || '');
const outputDir = path.resolve(
  process.env.COLLABORATION_REALTIME_OUTPUT
    || '.runtime/agent-runs/COLLABORATION-REALTIME-USER-ACCEPTANCE-01/browser_journey',
);
const pollIntervalMs = 15000;

function check(value, message, details) {
  if (!value) throw new Error(`${message}${details === undefined ? '' : ` ${JSON.stringify(details)}`}`);
}

function requestPayload(request) {
  try {
    return JSON.parse(request.postData() || '{}');
  } catch {
    return {};
  }
}

function responseData(payload) {
  return payload?.data && typeof payload.data === 'object' ? payload.data : {};
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function login(page, loginName) {
  await page.goto(`${frontendUrl}/login`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  const inputs = page.locator('input');
  await inputs.nth(0).fill(loginName);
  await inputs.nth(1).fill(password);
  if (await inputs.nth(2).count() && !(await inputs.nth(2).isDisabled())) {
    await inputs.nth(2).fill(database);
  }
  await page.getByRole('button', { name: /^登录$/ }).click();
  await page.waitForURL((url) => !url.pathname.includes('/login'), { timeout: 45000 });
  await page.locator('[data-semantic-component="ProductAppShell"]:visible').first().waitFor({
    timeout: 45000,
  });
}

function attachEvidence(page, name, evidence) {
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().includes('favicon')) {
      evidence.consoleErrors.push(message.text());
    }
  });
  page.on('pageerror', (error) => evidence.pageErrors.push(error.message));
  page.on('request', (request) => {
    if (!request.url().includes('/api/v1/intent') || request.method() !== 'POST') return;
    const payload = requestPayload(request);
    const intent = String(payload.intent || '');
    const params = payload.params && typeof payload.params === 'object' ? payload.params : {};
    const at = Date.now();
    if (intent === 'chatter.events.poll') {
      evidence.pollRequests.push({ at, lastEventId: Number(params.last_event_id || 0) });
    }
    if (intent === 'chatter.timeline') {
      evidence.timelineRequests.push({
        at,
        model: String(params.model || ''),
        recordId: Number(params.res_id || params.record_id || 0),
        scope: String(params.scope || ''),
      });
    }
    if (intent === 'chatter.post') {
      evidence.postRequests.push({ at, model: params.model, recordId: Number(params.res_id || 0) });
    }
  });
  page.on('response', async (response) => {
    if (!response.url().includes('/api/v1/intent')) return;
    const payload = requestPayload(response.request());
    const intent = String(payload.intent || '');
    if (intent === 'collaboration.users.search') {
      let body = {};
      try {
        body = await response.json();
      } catch {
        body = {};
      }
      evidence.userSearches.push({
        at: Date.now(),
        status: response.status(),
        query: String(payload?.params?.query || ''),
        items: Array.isArray(responseData(body).items) ? responseData(body).items : [],
      });
    }
    if (response.status() >= 400) {
      let bodyText = '';
      try {
        bodyText = (await response.text()).slice(0, 800);
      } catch {
        bodyText = '';
      }
      evidence.httpErrors.push({
        at: Date.now(),
        page: name,
        status: response.status(),
        intent,
        url: response.url(),
        params: payload.params,
        context: payload.context,
        body: bodyText,
      });
    }
    if (intent !== 'chatter.events.poll') return;
    let body = {};
    try {
      body = await response.json();
    } catch {
      body = {};
    }
    const data = responseData(body);
    evidence.pollResponses.push({
      at: Date.now(),
      status: response.status(),
      cursor: Number(data.cursor || 0),
      hasMore: data.has_more === true,
      signals: Array.isArray(data.signals) ? data.signals : [],
      page: name,
    });
  });
}

async function openRecord(page, record, label) {
  await page.goto(`${frontendUrl}/f/${record.model}/${record.id}`, {
    waitUntil: 'domcontentloaded',
    timeout: 45000,
  });
  try {
    await page.locator('[data-professional-collaboration-component="panel"]:visible').first().waitFor({
      timeout: 30000,
    });
  } catch (error) {
    const screenshot = path.join(outputDir, `${label}-missing-collaboration-panel.png`);
    await page.screenshot({ path: screenshot, fullPage: true }).catch(() => {});
    const text = await page.locator('body').innerText().catch(() => '');
    throw new Error(
      `${label} record did not expose the collaboration panel at ${page.url()}: ${text.slice(0, 1200)}`,
      { cause: error },
    );
  }
  await page.locator('[data-professional-collaboration-component="timeline"]:visible').first().waitFor({
    timeout: 45000,
  });
}

async function waitUntil(predicate, timeoutMs, message) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() <= deadline) {
    if (predicate()) return;
    await sleep(250);
  }
  throw new Error(message);
}

function pollHasTargetSignal(response, record) {
  return response.signals.some(
    (signal) => signal.kind === 'timeline_refresh'
      && signal.model === record.model
      && Number(signal.res_id) === Number(record.id),
  );
}

function timelineRequestCount(evidence, record, afterMs = 0) {
  return evidence.timelineRequests.filter(
    (row) => row.model === record.model
      && row.recordId === Number(record.id)
      && row.at >= afterMs,
  ).length;
}

check(frontendUrl && database && password, 'realtime collaboration browser identity is incomplete');
check(messageToken.startsWith('codex-collaboration-realtime-'), 'realtime collaboration token is missing');
check(target?.sender?.login && target?.recipient?.login, 'realtime collaboration users are missing', target);
check(target?.record?.id > 0 && target?.unrelated_record?.id > 0, 'realtime collaboration records are missing', target);
fs.mkdirSync(outputDir, { recursive: true });

const browser = await launchChromium({ headless: true });
const report = {
  schemaVersion: 'local_dev_collaboration_realtime_user_journey.v1',
  candidateHead: process.env.CANDIDATE_HEAD || '',
  pollIntervalMs,
  messageToken,
  target,
  sender: { consoleErrors: [], pageErrors: [], httpErrors: [], pollRequests: [], pollResponses: [], timelineRequests: [], postRequests: [], userSearches: [] },
  recipient: {
    sameRecord: { consoleErrors: [], pageErrors: [], httpErrors: [], pollRequests: [], pollResponses: [], timelineRequests: [], postRequests: [], userSearches: [] },
    unrelatedRecord: { consoleErrors: [], pageErrors: [], httpErrors: [], pollRequests: [], pollResponses: [], timelineRequests: [], postRequests: [], userSearches: [] },
  },
  pass: false,
};

try {
  const senderContext = await browser.newContext({
    viewport: { width: 1440, height: 960 },
    locale: 'zh-CN',
  });
  const recipientContext = await browser.newContext({
    viewport: { width: 1440, height: 960 },
    locale: 'zh-CN',
  });
  await recipientContext.addInitScript(() => {
    window.__scCollaborationVisibility = 'visible';
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => window.__scCollaborationVisibility,
    });
    Object.defineProperty(document, 'hidden', {
      configurable: true,
      get: () => window.__scCollaborationVisibility === 'hidden',
    });
  });

  const senderPage = await senderContext.newPage();
  const recipientPage = await recipientContext.newPage();
  const unrelatedPage = await recipientContext.newPage();
  attachEvidence(senderPage, 'sender', report.sender);
  attachEvidence(recipientPage, 'recipient_same_record', report.recipient.sameRecord);
  attachEvidence(unrelatedPage, 'recipient_unrelated_record', report.recipient.unrelatedRecord);

  await login(senderPage, target.sender.login);
  await login(recipientPage, target.recipient.login);
  await login(unrelatedPage, target.recipient.login);
  await openRecord(senderPage, target.record, 'sender');
  await openRecord(recipientPage, target.record, 'recipient-same-record');
  await openRecord(unrelatedPage, target.unrelated_record, 'recipient-unrelated-record');

  await waitUntil(
    () => timelineRequestCount(report.recipient.sameRecord, target.record) > 0
      && timelineRequestCount(report.recipient.unrelatedRecord, target.unrelated_record) > 0,
    45000,
    'recipient timelines did not complete their initial authoritative loads',
  );
  await sleep(1500);
  const postStartedAt = Date.now();
  const unrelatedInitialTimelineRequests = timelineRequestCount(
    report.recipient.unrelatedRecord,
    target.unrelated_record,
  );

  const panel = senderPage.locator('[data-professional-collaboration-component="panel"]:visible').first();
  const messageAction = panel.getByRole('button', { name: /^(记录沟通|发送消息)$/ }).first();
  await messageAction.waitFor({ timeout: 15000 });
  await messageAction.click();
  const composer = panel.locator('[data-professional-collaboration-component="composer"]:visible').first();
  await composer.waitFor({ timeout: 15000 });
  const recipientInput = composer.getByPlaceholder('搜索姓名或账号');
  await recipientInput.fill(target.recipient.name);
  const recipientChoice = composer
    .locator('.native-collab-options button')
    .filter({ hasText: target.recipient.name })
    .first();
  try {
    await recipientChoice.waitFor({ timeout: 15000 });
  } catch (error) {
    throw new Error(
      `recipient option did not render for ${target.recipient.name}: ${(await composer.innerText()).slice(0, 1600)}`,
      { cause: error },
    );
  }
  await recipientChoice.click();
  const textarea = composer.locator('textarea').first();
  await textarea.fill(`消息到达验证 ${messageToken}`);
  const submit = composer.getByRole('button', { name: /^(记录沟通|发送消息)$/ }).first();
  await submit.click();

  await waitUntil(
    () => report.sender.postRequests.some((row) => row.at >= postStartedAt),
    15000,
    'sender did not issue chatter.post',
  );
  await recipientPage.getByText(messageToken, { exact: false }).first().waitFor({
    timeout: pollIntervalMs + 15000,
  });
  await waitUntil(
    () => report.recipient.sameRecord.pollResponses.some(
      (response) => response.at >= postStartedAt && pollHasTargetSignal(response, target.record),
    ),
    pollIntervalMs + 15000,
    'matching recipient never received the target poll signal',
  );
  await waitUntil(
    () => report.recipient.sameRecord.timelineRequests.some(
      (row) => row.at >= postStartedAt
        && row.model === target.record.model
        && row.recordId === Number(target.record.id),
    ),
    pollIntervalMs + 15000,
    'matching recipient did not reread chatter.timeline after the poll signal',
  );

  await waitUntil(
    () => report.recipient.unrelatedRecord.pollResponses.some(
      (response) => response.at >= postStartedAt && pollHasTargetSignal(response, target.record),
    ),
    pollIntervalMs + 15000,
    'unrelated recipient page never observed the shared partner-channel signal',
  );
  await sleep(1000);
  const unrelatedFinalTimelineRequests = timelineRequestCount(
    report.recipient.unrelatedRecord,
    target.unrelated_record,
  );
  check(
    unrelatedFinalTimelineRequests === unrelatedInitialTimelineRequests,
    'unrelated record reloaded its timeline after another record signal',
    {
      initial: unrelatedInitialTimelineRequests,
      final: unrelatedFinalTimelineRequests,
    },
  );
  check(
    !(await unrelatedPage.getByText(messageToken, { exact: false }).count()),
    'unrelated record displayed another record collaboration message',
  );

  await recipientPage.screenshot({
    path: path.join(outputDir, 'same-record-after-poll.png'),
    fullPage: true,
  });
  await unrelatedPage.screenshot({
    path: path.join(outputDir, 'unrelated-record-isolated.png'),
    fullPage: true,
  });

  await sleep(1000);
  const beforeHiddenPollCount = report.recipient.sameRecord.pollRequests.length;
  await recipientPage.evaluate(() => {
    window.__scCollaborationVisibility = 'hidden';
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await sleep(pollIntervalMs + 5000);
  check(
    report.recipient.sameRecord.pollRequests.length === beforeHiddenPollCount,
    'hidden matching page continued polling',
    {
      before: beforeHiddenPollCount,
      after: report.recipient.sameRecord.pollRequests.length,
    },
  );
  const hiddenWindowPollRequests = report.recipient.sameRecord.pollRequests.length
    - beforeHiddenPollCount;

  await recipientPage.evaluate(() => {
    window.__scCollaborationVisibility = 'visible';
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await waitUntil(
    () => report.recipient.sameRecord.pollRequests.length > beforeHiddenPollCount,
    6000,
    'visible matching page did not resume polling',
  );
  const afterResumePollCount = report.recipient.sameRecord.pollRequests.length;

  await recipientPage.goto(`${frontendUrl}/`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await sleep(1500);
  const afterRoutePollCount = report.recipient.sameRecord.pollRequests.length;
  await sleep(pollIntervalMs + 5000);
  check(
    report.recipient.sameRecord.pollRequests.length === afterRoutePollCount,
    'left route continued polling the collaboration adapter',
    {
      before: afterRoutePollCount,
      after: report.recipient.sameRecord.pollRequests.length,
    },
  );

  const unrelatedPollTimes = report.recipient.unrelatedRecord.pollRequests
    .map((row) => row.at)
    .filter((at) => at >= postStartedAt)
    .sort((left, right) => left - right);
  const unrelatedPollGaps = unrelatedPollTimes.slice(1).map(
    (value, index) => value - unrelatedPollTimes[index],
  );
  check(unrelatedPollTimes.length >= 3, 'sustained poll observation was too short', unrelatedPollTimes);
  check(
    unrelatedPollGaps.every((gap) => gap >= 10000 && gap <= 25000),
    'unrelated record poll cadence did not follow the declared interval',
    unrelatedPollGaps,
  );

  for (const [label, evidence] of [
    ['sender', report.sender],
    ['matching recipient', report.recipient.sameRecord],
    ['unrelated recipient', report.recipient.unrelatedRecord],
  ]) {
    check(evidence.pageErrors.length === 0, `${label} page reported uncaught browser errors`, evidence.pageErrors);
    const collaborationHttpErrors = evidence.httpErrors.filter(
      (row) => row.intent === 'chatter.events.poll'
        || row.intent === 'chatter.timeline'
        || row.intent === 'chatter.post',
    );
    check(
      collaborationHttpErrors.length === 0,
      `${label} reported collaboration HTTP errors`,
      collaborationHttpErrors,
    );
  }

  report.result = {
    messageVisibleOnMatchingRecord: true,
    matchingPollSignals: report.recipient.sameRecord.pollResponses.filter(
      (response) => pollHasTargetSignal(response, target.record),
    ).length,
    matchingTimelineRereads: timelineRequestCount(
      report.recipient.sameRecord,
      target.record,
      postStartedAt,
    ),
    unrelatedTimelineRereads: unrelatedFinalTimelineRequests - unrelatedInitialTimelineRequests,
    hiddenWindowPollRequests,
    resumePollRequests: afterResumePollCount - beforeHiddenPollCount - hiddenWindowPollRequests,
    sustainedPollGapsMs: unrelatedPollGaps,
    nonCollaborationHttpErrors: [
      ...report.sender.httpErrors,
      ...report.recipient.sameRecord.httpErrors,
      ...report.recipient.unrelatedRecord.httpErrors,
    ],
  };
  report.pass = true;
} finally {
  fs.writeFileSync(path.join(outputDir, 'summary.json'), `${JSON.stringify(report, null, 2)}\n`);
  await browser.close();
}

console.log(JSON.stringify({ pass: report.pass, result: report.result }, null, 2));
