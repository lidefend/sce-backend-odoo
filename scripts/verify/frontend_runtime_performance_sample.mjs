// P4 measurement only. Never persist request parameters or response payloads.
import os from 'node:os';
import fs from 'node:fs';

// Observations, not budget normalization. Missing host facts stay unavailable.
export function runnerSnapshot({ system = os, readFile = fs.readFileSync } = {}) {
  try {
    const cpus = system.cpus();
    let quota = null;
    try {
      const raw = String(readFile('/sys/fs/cgroup/cpu.max', 'utf8')).trim();
      if (/^(max|[0-9]+) [0-9]+$/.test(raw)) quota = raw;
    } catch { /* Non-Linux hosts or unavailable cgroup facts. */ }
    return {
      cpu_models: [...new Set(cpus.map(cpu => cpu.model))],
      cpu_speed_mhz: cpus.map(cpu => cpu.speed),
      cpu_times_ms: cpus.map(cpu => Object.fromEntries(
        ['user', 'nice', 'sys', 'idle', 'irq'].map(key => [key, cpu.times[key]]))),
      cgroup_root_cpu_max: quota,
      load_average: system.loadavg(),
      free_memory_mb: Math.round(system.freemem() / 1024 / 1024),
      uptime_seconds: system.uptime(),
    };
  } catch { return null; }
}
const measuredIntents = new Set(['login', 'session.bootstrap', 'system.init']);
function numericMap(value) {
  return Object.fromEntries(Object.entries(value || {}).filter(([key, item]) =>
    /^[a-zA-Z0-9_.:-]{1,120}$/.test(key) && typeof item === 'number' && Number.isFinite(item) && item >= 0));
}
const dispatcherPhases = new Set([
  'request_prepare', 'context_auth', 'permission', 'dispatch', 'response_policy_transaction', 'json_response',
  'dispatch_extension_and_envelope', 'dispatch_environment', 'dispatch_resolve', 'dispatch_prepare_handler', 'dispatch_handler_run',
  'conditional_response', 'contract_authority_and_cache_lookup', 'contract_source_projection',
  'contract_v2_projection_and_seal', 'contract_scene_delivery_binding',
  'contract_v2_source_assembly', 'contract_v2_action_merge',
  'contract_v2_action_binding', 'contract_v2_seal', 'contract_post_runtime_actions',
  'contract_post_modifier_dependencies', 'contract_post_modifier_status', 'contract_post_trim',
  'contract_post_cache_store', 'contract_post_runtime_seal',
  'scene_declaration_registry', 'scene_published_route_authority', 'scene_native_delegate_resolution',
  'scene_native_target_binding',
  'dispatch_onchange_form_authorization', 'dispatch_onchange_native_orm', 'dispatch_onchange_authorized_projection',
]);
export function contractAssemblyPath(header) {
  const metric = (header || '').split(',').map(value => value.trim())
    .find(value => /^contract_assembly;desc="(assembled_hit|fresh_assembly)"$/.test(value));
  return metric ? metric.split('"')[1] : null;
}
const contractCacheBooleanFields = new Set([
  'is_create_request', 'relation_search_projected', 'assembled_cache_written',
  'node_validation_snapshot_ready', 'identity_matched', 'source_version_matched',
  'entry_live', 'assembled_present', 'read_snapshot_ready', 'gate_matched',
]);
const contractCacheReasons = {
  read_reason: new Set([
    'cache_identity_unavailable', 'source_token_unavailable', 'record_bound',
    'entry_missing', 'source_version_mismatch', 'entry_expired', 'source_type_mismatch',
    'assembled_missing', 'validation_snapshot_missing', 'gate_mismatch', 'scene_mismatch', 'reused',
  ]),
  write_reason: new Set([
    'record_bound', 'cache_identity_unavailable', 'source_token_unavailable',
    'relation_search_projected', 'written', 'reused',
  ]),
};
export function contractCacheFacts(header) {
  const facts = {};
  for (const metric of (header || '').split(',')) {
    const entry = /^contract_cache_([a-z_]+);desc="([a-z_]+)"$/.exec(metric.trim());
    if (!entry) continue;
    const [, key, value] = entry;
    if (contractCacheBooleanFields.has(key) && (value === 'true' || value === 'false')) {
      facts[key] = value === 'true';
    } else if (Object.hasOwn(contractCacheReasons, key) && contractCacheReasons[key].has(value)) {
      facts[key] = value;
    }
  }
  return Object.keys(facts).length ? facts : null;
}
export function dispatcherTiming(header) {
  const phases = {};
  for (const row of (header || '').split(',')) {
    const entry = /^([a-z0-9_]+);dur=([0-9]+(?:\.[0-9]+)?)$/.exec(row.trim());
    if (!entry || !dispatcherPhases.has(entry[1])) continue;
    const duration = Number(entry[2]);
    if (Number.isFinite(duration)) phases[entry[1]] = duration;
  }
  return phases;
}
export function startupTiming(value) {
  if (!value || typeof value !== 'object') return null;
  const total = value.total_ms;
  return {
    total_ms: typeof total === 'number' && Number.isFinite(total) && total >= 0 ? total : null,
    timings_ms: numericMap(value.timings_ms),
    subtimings_ms: Object.fromEntries(Object.entries(value.subtimings_ms || {})
      .filter(([key, item]) => /^[a-zA-Z0-9_.:-]{1,120}$/.test(key) && item && typeof item === 'object' && !Array.isArray(item))
      .map(([key, item]) => [key, numericMap(item)])),
  };
}
export async function measureRuntimeSample(page, run, identity, additionalIntents = new Set()) {
  const requests = [];
  const runnerBefore = runnerSnapshot();
  const started = performance.now();
  const capture = request => {
    if (!request.url().includes('/api/v1/intent')) return;
    let payload;
    try { payload = JSON.parse(request.postData() || '{}'); } catch { return; }
    const intent = payload?.intent;
    if (measuredIntents.has(intent) || additionalIntents.has(intent)) {
      requests.push({ request, intent, operation: payload?.params?.op, started_ms: performance.now() - started });
    }
  };
  page.on('request', capture);
  let total;
  try {
    await run();
    total = Math.round(performance.now() - started);
  } finally {
    page.off('request', capture);
  }
  const runnerAfter = runnerSnapshot();
  // Read diagnostics after the original UI-ready measurement ends, so JSON
  // parsing/serialization does not become part of the product timing budget.
  const observations = await Promise.all(requests.map(async ({ request, intent, operation, started_ms }) => {
    const row = { intent, started_ms: Math.round(started_ms), status: null,
      response_end_ms: null, request_duration_ms: null, startup_profile: null, diagnostic: 'unavailable' };
    try {
      const response = await request.response();
      if (!response) return row;
      const failure = await response.finished();
      const timing = request.timing();
      row.status = response.status();
      if (Number.isFinite(timing.responseEnd) && timing.responseEnd >= 0) {
        row.request_duration_ms = timing.responseEnd;
        row.response_end_ms = Math.round(started_ms + timing.responseEnd);
      }
      if (failure) return { ...row, diagnostic: 'request_failed' };
      if (intent === 'system.init') {
        const envelope = await response.json();
        row.startup_profile = startupTiming(envelope?.meta?.startup_profile);
      } else if (additionalIntents.has(intent)) {
        const envelope = await response.json();
        const elapsed = envelope?.meta?.elapsed_ms;
        row.operation = operation === 'default_get' || operation === 'read' ? operation : null;
        row.server_ms = typeof elapsed === 'number' && Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : null;
        row.contract_stages_ms = numericMap(envelope?.meta?.projection_cache?.stages_ms);
        row.dispatcher_stages_ms = dispatcherTiming(response.headers()['server-timing']);
        row.scene_entry_stages_ms = numericMap(envelope?.meta?.scene_entry_timing_ms);
        const handlerDuration = row.dispatcher_stages_ms.dispatch_handler_run;
        if (intent === 'ui.contract.v2' && handlerDuration !== undefined && row.server_ms !== null) {
          row.handler_outside_contract_projection_ms = Math.round(handlerDuration - row.server_ms);
        }
        row.browser_started_epoch_ms = timing.startTime > 0 ? timing.startTime : null;
        row.request_to_first_byte_ms = timing.requestStart >= 0 && timing.responseStart >= timing.requestStart
          ? Math.round(timing.responseStart - timing.requestStart) : null;
        row.first_byte_to_end_ms = timing.responseStart >= 0 && timing.responseEnd >= timing.responseStart
          ? Math.round(timing.responseEnd - timing.responseStart) : null;
      }
      row.diagnostic = intent === 'system.init' && !row.startup_profile ? 'startup_profile_missing' : 'captured';
    } catch { /* Missing diagnostics never fabricate zero server time. */ }
    return row;
  }));
  const ends = observations.map(row => row.response_end_ms).filter(value => value !== null);
  return { sample: identity, total_ms: total, requests: observations,
    runner_diagnostics: { before: runnerBefore, after: runnerAfter },
    first_request_ms: observations.length ? Math.min(...observations.map(row => row.started_ms)) : null,
    ui_after_last_response_ms: ends.length ? total - Math.max(...ends) : null };
}
