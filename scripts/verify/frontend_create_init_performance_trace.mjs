// PERF-06 diagnostic. Retain numeric observations and correlation IDs only.
function duration(start, end, unavailable = 'timestamps_unavailable') {
  if (!Number.isFinite(start) || !Number.isFinite(end)) return { ms: null, reason: unavailable };
  if (end < start) return { ms: null, reason: 'observed_in_reverse_order' };
  return { ms: Math.round((end - start) * 1000) / 1000 };
}

function serverStages(raw = '') {
  return Object.fromEntries(raw.split(',').flatMap(item => {
    const metric = /^((?:perf06_b0[1-9]|[a-z_]+));dur=(\d+(?:\.\d+)?)$/.exec(item.trim());
    return metric ? [[metric[1], Number(metric[2])]] : [];
  }));
}

function payloadShape(contract) {
  const fields = new Set();
  let widgets = 0;
  function visit(value) {
    if (!value || typeof value !== 'object') return;
    if (typeof value.fieldCode === 'string' && value.fieldDescriptor) fields.add(value.fieldCode);
    if (Array.isArray(value.widgetList)) widgets += value.widgetList.length;
    for (const child of Object.values(value)) visit(child);
  }
  const layout = contract?.layoutContract?.containerTree;
  const patch = contract?.createInitialization?.onchange?.unified_page_patch_v2;
  visit(layout);
  return {
    field_count: Array.isArray(layout) ? fields.size : null,
    widget_count: Array.isArray(layout) ? widgets : null,
    // The wire is a single compressed body, so the nested patch's size is
    // expressed as compact JSON bytes, without attributing wire compression.
    patch_compact_json_bytes: patch ? Buffer.byteLength(JSON.stringify(patch), 'utf8') : null,
  };
}

export async function armCreateInitTrace(page, actionId) {
  const before = performance.timeOrigin + performance.now();
  const browserClock = await page.evaluate((action) => {
    const trace = { marks: {}, clockOrigin: performance.timeOrigin };
    window.__SC_PERF06_TRACE__ = trace;
    const formSelector = '[data-semantic-component="ContractFormPage"][data-form-model="payment.request"]'
      + `[data-form-record="new"][data-form-action-id="${action}"][data-state="ok"]`;
    const capture = (event) => {
      const button = event.target instanceof Element ? event.target.closest('button') : null;
      if (!button?.closest('[data-semantic-component="ActionView"]')
        || (button.getAttribute('aria-label') || button.textContent).trim() !== '新建') return;
      document.removeEventListener('click', capture, true);
      trace.clicked = performance.now();
      const deadline = trace.clicked + 45000;
      const observe = (frame) => {
        if (window.__SC_PERF06_TRACE__ !== trace || frame >= deadline) return;
        const control = [...document.querySelectorAll(`${formSelector} [data-field-name="amount"] input:not([type="hidden"])`)]
          .filter(input => {
            const rect = input.getBoundingClientRect();
            return rect.width > 0 && rect.height > 0 && getComputedStyle(input).visibility === 'visible'
              && !input.readOnly && !input.matches(':disabled, [aria-disabled="true"]');
          });
        if (control.length === 1) trace.amountUsable = performance.now();
        else requestAnimationFrame(observe);
      };
      requestAnimationFrame(observe);
    };
    document.addEventListener('click', capture, { capture: true });
    trace.stop = () => document.removeEventListener('click', capture, true);
    return performance.timeOrigin + performance.now();
  }, Number(actionId));
  const after = performance.timeOrigin + performance.now();
  return {
    startEpoch: null,
    readyEpoch: null,
    clocksAligned: browserClock >= before && browserClock <= after,
    clockExchangeMs: Math.round((after - before) * 1000) / 1000,
  };
}

async function readBrowserTrace(page) {
  return page.evaluate(async () => {
    const trace = window.__SC_PERF06_TRACE__;
    if (!trace) return null;
    if (trace.amountUsable === undefined) {
      await new Promise(resolve => setTimeout(resolve, 45));
    }
    trace.stop();
    delete window.__SC_PERF06_TRACE__;
    const { marks, clockOrigin, clicked, amountUsable, traceId } = trace;
    return { marks, clockOrigin, clicked, amountUsable, traceId };
  });
}

export async function collectCreateInitTrace(page, driver, requests) {
  const browser = await readBrowserTrace(page).catch(() => null);
  const initializationRequests = requests.filter(row => row.initialization);
  const primary = initializationRequests.length === 1 ? initializationRequests[0].request : null;
  const response = await primary?.response().catch(() => null);
  const finished = Boolean(response && !(await response.finished().catch(() => 'unavailable')));
  const timing = finished ? primary.timing() : null;
  const headers = response?.headers() || {};
  const serverTraceId = headers['x-trace-id'] || null;
  const requestTraceId = primary?.headers()['x-trace-id'] || null;
  const browserTraceId = browser?.traceId || null;
  const correlated = Boolean(requestTraceId && serverTraceId === requestTraceId && browserTraceId === requestTraceId);
  const marks = correlated ? browser?.marks || {} : {};
  const frontendUnavailable = correlated ? 'frontend_marks_not_observed' : 'trace_not_correlated';
  const clickedEpoch = browser?.clockOrigin + browser?.clicked;
  const firstStart = requests.map(({ request }) => request.timing())
    .filter(row => row.startTime > 0 && row.requestStart >= 0)
    .map(row => row.startTime + row.requestStart)
    .filter(epoch => epoch >= clickedEpoch)
    .sort((left, right) => left - right)[0];
  const frameEpoch = browser?.clockOrigin + browser?.amountUsable;
  const alignedFrame = driver.clocksAligned ? frameEpoch : null;
  const driverBeforeFrame = Number.isFinite(alignedFrame) && Number.isFinite(driver.readyEpoch)
    && driver.readyEpoch < alignedFrame;
  const responseEndEpoch = timing?.startTime > 0 && timing.responseEnd >= 0 ? timing.startTime + timing.responseEnd : null;
  const parsedEpoch = browser?.clockOrigin + marks.jsonParsed;
  const result = {
    request_count: requests.length,
    initialized_contract_request_count: initializationRequests.length,
    default_get_request_count: requests.filter(row => row.intent === 'api.data' && row.operation === 'default_get').length,
    onchange_request_count: requests.filter(row => row.intent === 'api.onchange').length,
    trace: { request: requestTraceId, response: serverTraceId, frontend: browserTraceId, correlated },
    status: response?.status() ?? null,
    clock_alignment: { driver_and_browser_aligned: driver.clocksAligned, exchange_ms: driver.clockExchangeMs },
    server_timing_ms: serverStages(headers['server-timing']),
    phases: {
      F01: duration(driver.startEpoch, driver.clocksAligned ? clickedEpoch : null, driver.clocksAligned ? 'click_not_observed' : 'driver_browser_clock_domain_unavailable'),
      F02: duration(clickedEpoch, firstStart, 'first_request_not_observed'),
      F03: duration(timing?.requestStart >= 0 ? timing.requestStart : null, timing?.responseStart >= 0 ? timing.responseStart : null, 'request_or_headers_not_observed'),
      F04: duration(timing?.responseStart >= 0 ? timing.responseStart : null, timing?.responseEnd >= 0 ? timing.responseEnd : null, 'headers_or_body_end_not_observed'),
      F05: duration(responseEndEpoch, correlated ? parsedEpoch : null, correlated ? 'body_end_or_parse_not_observed' : 'trace_not_correlated'),
      F06: duration(marks.decodeStart, marks.decodeEnd, frontendUnavailable),
      F07: duration(marks.storeStart, marks.storeEnd, frontendUnavailable),
      F08: duration(marks.fieldsStart, marks.fieldsEnd, frontendUnavailable),
      F09: duration(marks.onchangeStart, marks.onchangeEnd, frontendUnavailable),
      F10: duration(marks.vueUpdated, browser?.amountUsable, correlated ? 'vue_update_or_usable_frame_not_observed' : frontendUnavailable),
      F11: driverBeforeFrame ? { ms: null, reason: 'driver_confirmed_before_observed_usable_frame' }
        : duration(alignedFrame, driver.readyEpoch, driver.clocksAligned ? 'usable_frame_or_driver_confirmation_not_observed' : 'driver_browser_clock_domain_unavailable'),
    },
    pipeline_gaps: {
      json_parsed_to_decode_start: duration(marks.jsonParsed, marks.decodeStart),
      store_built_to_form_fields_start: duration(marks.storeEnd, marks.fieldsStart),
      onchange_applied_to_vue_update: duration(marks.onchangeEnd, marks.vueUpdated),
    },
    payload: {
      content_encoding: headers['content-encoding'] || null,
      encoded_body_bytes: null,
      decoded_body_bytes: null,
      field_count: null,
      widget_count: null,
      patch_compact_json_bytes: null,
      unavailable: 'completed_initialization_response_not_observed',
    },
  };
  if (finished && response.status() === 200) {
    try {
      const body = await response.body();
      const encoding = await primary.sizes();
      // Playwright reports responseBodySize as encoded body bytes.
      const encoded = encoding.responseBodySize > 0 ? encoding.responseBodySize : null;
      Object.assign(result.payload, {
        encoded_body_bytes: encoded,
        decoded_body_bytes: body.length,
        ...payloadShape(JSON.parse(body.toString('utf8'))?.data),
        unavailable: encoded === null ? 'encoded_body_size_not_reported' : null,
      });
    } catch {
      result.payload.unavailable = 'body_or_resource_size_unavailable';
    }
  }
  return result;
}
