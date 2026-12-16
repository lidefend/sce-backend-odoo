import assert from 'node:assert/strict';
import { evaluateRelativePerformanceBudget } from './frontend_performance_budget.mjs';

const budgets = {
  detail: { median_ms: 1200, p95_ms: 2500, max_ms: 2500 },
};
const baseline = {
  scenarios: {
    detail: { median_ms: 5000, slowest_ms: 5500 },
  },
};

const improved = evaluateRelativePerformanceBudget({
  scenarios: {
    detail: { median_ms: 2100, p95_ms: 2600, max_ms: 2600 },
  },
  budgets,
  baseline,
  maximumRegressionPercent: 10,
});
assert.equal(improved.relative_budget_pass, true);
assert.ok(improved.metric_regression_percent.detail.p95_ms < 0);
assert.ok(improved.metric_regression_percent.detail.max_ms < 0);

const regressed = evaluateRelativePerformanceBudget({
  scenarios: {
    detail: { median_ms: 5600, p95_ms: 6200, max_ms: 6200 },
  },
  budgets,
  baseline,
  maximumRegressionPercent: 10,
});
assert.equal(regressed.relative_budget_pass, false);

const missingBaseline = evaluateRelativePerformanceBudget({
  scenarios: {
    detail: { median_ms: 2100, p95_ms: 2600, max_ms: 2600 },
  },
  budgets,
  baseline: { scenarios: {} },
  maximumRegressionPercent: 10,
});
assert.equal(missingBaseline.relative_budget_pass, false);

console.log('[frontend_performance_budget.test] PASS relative p95/max baseline is fail-closed');

// Runner facts must not expose arbitrary host/process data or normalize budgets.
const { measureShortVisibilityWait, runnerSnapshot } = await import('./frontend_runtime_performance_sample.mjs');
const fakeSystem = {
  cpus: () => [{model: 'test cpu', speed: 2400,
    times: {user: 12, nice: 0, sys: 3, idle: 85, irq: 0, secret: 'excluded'}}],
  loadavg: () => [1, 2, 3], freemem: () => 1024 * 1024 * 8, uptime: () => 10,
};
const snapshot = runnerSnapshot({system: fakeSystem, readFile: (file, encoding) => {
  assert.equal(file, '/sys/fs/cgroup/cpu.max');
  assert.equal(encoding, 'utf8');
  return '200000 100000\n';
}});
assert.deepEqual(snapshot, {
  cpu_models: ['test cpu'], cpu_speed_mhz: [2400],
  cpu_times_ms: [{user: 12, nice: 0, sys: 3, idle: 85, irq: 0}],
  cgroup_root_cpu_max: '200000 100000', load_average: [1, 2, 3],
  free_memory_mb: 8, uptime_seconds: 10,
});
assert.equal(runnerSnapshot({system: fakeSystem, readFile: () => {throw Error('missing');}}).cgroup_root_cpu_max, null);
assert.equal(runnerSnapshot({system: fakeSystem, readFile: () => 'unexpected host data'}).cgroup_root_cpu_max, null);
assert.equal(runnerSnapshot({system: {cpus: () => {throw Error('unavailable');}}}), null);
console.log('[frontend_runner_diagnostics] PASS hardware/load facts bounded; unavailable facts remain null');

let namePolls = 0;
let submitPolls = 0;
const paired = await measureShortVisibilityWait([
  { isVisible: async () => ++namePolls !== 2 },
  { isVisible: async () => ++submitPolls >= 2 },
], performance.now(), 1000);
assert.equal(paired.status, 'visible');
assert.equal(namePolls, 3);
assert.equal(submitPolls, 3);
assert.deepEqual(await measureShortVisibilityWait([
  { isVisible: async () => false },
], performance.now(), 10), { status: 'timeout', wait_ms: null });
assert.deepEqual(await measureShortVisibilityWait([
  { isVisible: () => new Promise(() => {}) },
], performance.now(), 10), { status: 'timeout', wait_ms: null });
assert.deepEqual(await measureShortVisibilityWait([
  { isVisible: async () => { throw new Error('strict locator error'); } },
], performance.now(), 1000), { status: 'unavailable', wait_ms: null });
console.log('[frontend_readiness_diagnostics] PASS paired poll, timeout and diagnostic error isolation');
