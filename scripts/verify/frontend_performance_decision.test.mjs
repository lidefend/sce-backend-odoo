import assert from 'node:assert/strict';
import test from 'node:test';

import {
  aggregatePerformanceAttempts,
  compareSameEnvironmentPerformance,
  evaluatePerformanceAttempt,
  medianUncertaintyBand,
  PERFORMANCE_RESULT,
  qualifyPerformanceWithControl,
  summarizePerformanceSamples,
  validatePerformanceControl,
} from './frontend_performance_decision.mjs';

const policy = {
  minimum_sample_count: 5,
  percentile_rule: 'nearest-rank-p95',
  company_switch_warmup_runs: 8,
  maximum_attempts: 2,
  maximum_relative_regression_percent: 10,
  measurement_uncertainty: {
    method: 'deterministic-bootstrap-median/v1',
    confidence_level: 0.95,
    iterations: 4000,
    seed_scheme: 'sha256-samples',
  },
  scenarios: {
    login_to_interactive: { median_ms: 3000, p95_ms: 5000, max_ms: 5000 },
    company_switch: { median_ms: 2000, p95_ms: 4000, max_ms: 4000 },
    form_open: { median_ms: 1600, p95_ms: 2500, max_ms: 2500 },
  },
};

function runtimeSample(index, cpuModel = 'CPU-A') {
  const runner = {
    cpu_models: [cpuModel],
    cgroup_root_cpu_max: '400000 100000',
    load_average: [1, 1, 1],
  };
  return {
    sample: { index },
    total_ms: index,
    requests: [],
    runner_diagnostics: { before: runner, after: runner },
  };
}

function report({
  session = 'session-1',
  scenarios,
  cpuModel = 'CPU-A',
  cpuQuota = '400000 100000',
  gitSha = 'a'.repeat(40),
} = {}) {
  return {
    schema_version: 'frontend-performance/v2',
    git_sha: gitSha,
    generated_at: '2026-12-03T00:00:00Z',
    environment: {
      browser: '147.0.7727.15',
      platform: 'linux-x64',
      database: 'sc_frontend_acceptance',
      base_url: 'http://127.0.0.1:5175',
    },
    measurement: {
      session_id: session,
      protocol: 'frontend-performance-protocol/v1',
    },
    budgets: policy.scenarios,
    scenarios: Object.fromEntries(Object.entries(scenarios).map(([name, samples]) => [
      name,
      summarizePerformanceSamples(samples),
    ])),
    runtime_samples: {
      login_to_interactive: [{ ...runtimeSample(1, cpuModel), runner_diagnostics: {
        before: { ...runtimeSample(1, cpuModel).runner_diagnostics.before, cgroup_root_cpu_max: cpuQuota },
        after: { ...runtimeSample(1, cpuModel).runner_diagnostics.after, cgroup_root_cpu_max: cpuQuota },
      } }],
      company_switch: [{ ...runtimeSample(2, cpuModel), runner_diagnostics: {
        before: { ...runtimeSample(2, cpuModel).runner_diagnostics.before, cgroup_root_cpu_max: cpuQuota },
        after: { ...runtimeSample(2, cpuModel).runner_diagnostics.after, cgroup_root_cpu_max: cpuQuota },
      } }],
    },
    result: 'NOT_RUN',
  };
}

function withExecution(value, status) {
  return {
    ...value,
    result: status,
    decision: {
      ...(value.decision || {}),
      status,
    },
    execution: {
      measurement_completed: true,
      probe_exit_code: status === PERFORMANCE_RESULT.PASS ? 0
        : status === PERFORMANCE_RESULT.INCONCLUSIVE ? 75 : 1,
      cleanup_exit_code: 0,
      command_exit_code: status === PERFORMANCE_RESULT.PASS ? 0 : 2,
    },
  };
}

test('summary and median uncertainty preserve every sample', () => {
  const samples = [2947, 2942, 3205, 3004, 3006];
  assert.deepEqual(summarizePerformanceSamples(samples), {
    samples_ms: samples,
    sample_count: 5,
    median_ms: 3004,
    p95_ms: 3205,
    max_ms: 3205,
    slowest_ms: 3205,
  });
  const band = medianUncertaintyBand(samples);
  assert.equal(band.median_ms, 3004);
  assert.ok(band.lower_ms <= 3000);
  assert.equal(samples.length, 5);
});

test('a near-budget median is inconclusive and eligible for one retry', () => {
  const decision = evaluatePerformanceAttempt(report({
    scenarios: {
      login_to_interactive: [2947, 2942, 3205, 3004, 3006],
      company_switch: [2219, 2215, 1901, 1903, 2244],
      form_open: [1262, 1278, 1321, 1272, 1207],
    },
  }), { policy, attemptNumber: 1 });
  assert.equal(decision.status, PERFORMANCE_RESULT.INCONCLUSIVE);
  assert.equal(decision.retry_eligible, true);
  assert.equal(decision.scenario_decisions.login_to_interactive.status, PERFORMANCE_RESULT.INCONCLUSIVE);
  assert.equal(decision.scenario_decisions.company_switch.status, PERFORMANCE_RESULT.INCONCLUSIVE);
  assert.equal(decision.scenario_decisions.form_open.status, PERFORMANCE_RESULT.PASS);
});

test('retest aggregates both same-session batches instead of selecting the better one', () => {
  const first = withExecution(report({
    scenarios: {
      login_to_interactive: [2947, 2942, 3205, 3004, 3006],
      company_switch: [2219, 2215, 1901, 1903, 2244],
      form_open: [1262, 1278, 1321, 1272, 1207],
    },
  }), PERFORMANCE_RESULT.INCONCLUSIVE);
  const second = withExecution(report({
    scenarios: {
      login_to_interactive: [2602, 2313, 2257, 2311, 2337],
      company_switch: [1750, 1987, 1728, 1457, 1724],
      form_open: [912, 1221, 1005, 933, 922],
    },
  }), PERFORMANCE_RESULT.PASS);
  const result = aggregatePerformanceAttempts([first, second], { policy });
  assert.equal(result.result, PERFORMANCE_RESULT.PASS);
  assert.equal(result.decision.retry_count, 1);
  assert.equal(result.attempts.length, 2);
  assert.equal(result.scenarios.login_to_interactive.sample_count, 10);
  assert.deepEqual(result.scenarios.login_to_interactive.samples_ms, [
    2947, 2942, 3205, 3004, 3006,
    2602, 2313, 2257, 2311, 2337,
  ]);
});

test('a command failure after a PASS report cannot be aggregated into success', () => {
  const passing = withExecution(report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), PERFORMANCE_RESULT.PASS);
  passing.execution.command_exit_code = 23;
  const result = aggregatePerformanceAttempts([passing], { policy });
  assert.equal(result.result, PERFORMANCE_RESULT.FAIL);
  assert.equal(result.decision.reason, 'PERFORMANCE_ATTEMPT_EXECUTION_FAILED');
});

test('a failed second attempt cannot borrow a missing scenario from the first batch', () => {
  const first = withExecution(report({
    scenarios: {
      login_to_interactive: [2947, 2942, 3205, 3004, 3006],
      company_switch: [2219, 2215, 1901, 1903, 2244],
      form_open: [1262, 1278, 1321, 1272, 1207],
    },
  }), PERFORMANCE_RESULT.INCONCLUSIVE);
  const second = withExecution(report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), PERFORMANCE_RESULT.FAIL);
  second.result = PERFORMANCE_RESULT.FAIL;
  const result = aggregatePerformanceAttempts([first, second], { policy });
  assert.equal(result.result, PERFORMANCE_RESULT.FAIL);
  assert.equal(result.decision.attempts[1].decision.status, PERFORMANCE_RESULT.FAIL);
});

test('cleanup failure keeps a completed measurement non-successful', () => {
  const passing = withExecution(report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), PERFORMANCE_RESULT.PASS);
  passing.execution.cleanup_exit_code = 9;
  const result = aggregatePerformanceAttempts([passing], { policy });
  assert.equal(result.result, PERFORMANCE_RESULT.FAIL);
});

test('tail/max and stable median regressions fail without retry', () => {
  const tail = evaluatePerformanceAttempt(report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 5200],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), { policy, attemptNumber: 1 });
  assert.equal(tail.status, PERFORMANCE_RESULT.FAIL);
  assert.equal(tail.retry_eligible, false);

  const stable = evaluatePerformanceAttempt(report({
    scenarios: {
      login_to_interactive: [3200, 3210, 3190, 3205, 3195],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), { policy, attemptNumber: 1 });
  assert.equal(stable.status, PERFORMANCE_RESULT.FAIL);
  assert.equal(stable.scenario_decisions.login_to_interactive.reason, 'MEDIAN_BUDGET_EXCEEDED');
});

test('different session, runner, or harness identities cannot be combined', () => {
  const passing = () => withExecution(report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), PERFORMANCE_RESULT.PASS);
  const differentSession = aggregatePerformanceAttempts([
    passing(),
    withExecution(report({
      session: 'session-2',
      scenarios: {
        login_to_interactive: [1000, 1000, 1000, 1000, 1000],
        company_switch: [1000, 1000, 1000, 1000, 1000],
        form_open: [1000, 1000, 1000, 1000, 1000],
      },
    }), PERFORMANCE_RESULT.PASS),
  ], { policy });
  assert.equal(differentSession.result, PERFORMANCE_RESULT.INCONCLUSIVE);
  assert.equal(differentSession.decision.reason, 'PERFORMANCE_ATTEMPT_IDENTITY_MISMATCH');

  const differentRunner = aggregatePerformanceAttempts([
    passing(),
    withExecution(report({
      cpuModel: 'CPU-B',
      scenarios: {
        login_to_interactive: [1000, 1000, 1000, 1000, 1000],
        company_switch: [1000, 1000, 1000, 1000, 1000],
        form_open: [1000, 1000, 1000, 1000, 1000],
      },
    }), PERFORMANCE_RESULT.PASS),
  ], { policy });
  assert.equal(differentRunner.result, PERFORMANCE_RESULT.INCONCLUSIVE);

  const changedHarness = passing();
  changedHarness.measurement.harness_sha256 = 'b'.repeat(64);
  const differentHarness = aggregatePerformanceAttempts([passing(), changedHarness], { policy });
  assert.equal(differentHarness.decision.reason, 'PERFORMANCE_ATTEMPT_IDENTITY_MISMATCH');
});

test('retry limit is enforced and same-environment comparison requires one session', () => {
  const passing = withExecution(report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), PERFORMANCE_RESULT.PASS);
  assert.throws(
    () => aggregatePerformanceAttempts([passing, passing, passing], { policy }),
    /attempt limit exceeded/,
  );
  assert.equal(
    compareSameEnvironmentPerformance({
      control: { ...passing, git_sha: 'b'.repeat(40) },
      candidate: passing,
      maximumRegressionPercent: 10,
    }).status,
    PERFORMANCE_RESULT.PASS,
  );
  assert.equal(
    compareSameEnvironmentPerformance({
      control: passing,
      candidate: { ...passing, measurement: { session_id: 'session-2' } },
      maximumRegressionPercent: 10,
    }).status,
    PERFORMANCE_RESULT.INCONCLUSIVE,
  );
});

test('same-environment comparison rejects empty and insufficient control samples', () => {
  const candidate = report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  });
  const emptyControl = {
    ...candidate,
    git_sha: 'b'.repeat(40),
    scenarios: Object.fromEntries(Object.keys(candidate.scenarios).map((name) => [
      name,
      summarizePerformanceSamples([]),
    ])),
  };
  assert.equal(
    compareSameEnvironmentPerformance({
      control: emptyControl,
      candidate,
      maximumRegressionPercent: 10,
      minimumSampleCount: 5,
    }).status,
    PERFORMANCE_RESULT.INCONCLUSIVE,
  );
  const shortControl = {
    ...candidate,
    scenarios: Object.fromEntries(Object.entries(candidate.scenarios).map(([name, metrics]) => [
      name,
      summarizePerformanceSamples(metrics.samples_ms.slice(0, 4)),
    ])),
  };
  assert.equal(
    compareSameEnvironmentPerformance({
      control: shortControl,
      candidate,
      maximumRegressionPercent: 10,
      minimumSampleCount: 5,
    }).status,
    PERFORMANCE_RESULT.INCONCLUSIVE,
  );
});

test('valid same-environment control distinguishes pass from regression', () => {
  const samples = {
    login_to_interactive: [1000, 1000, 1000, 1000, 1000],
    company_switch: [1000, 1000, 1000, 1000, 1000],
    form_open: [1000, 1000, 1000, 1000, 1000],
  };
  const control = report({ scenarios: samples, gitSha: 'b'.repeat(40) });
  const passing = report({ scenarios: samples });
  assert.equal(
    compareSameEnvironmentPerformance({
      control,
      candidate: passing,
      maximumRegressionPercent: 10,
      minimumSampleCount: 5,
    }).status,
    PERFORMANCE_RESULT.PASS,
  );
  const regressed = report({
    scenarios: {
      login_to_interactive: [1200, 1200, 1200, 1200, 1200],
      company_switch: samples.company_switch,
      form_open: samples.form_open,
    },
  });
  assert.equal(
    compareSameEnvironmentPerformance({
      control,
      candidate: regressed,
      maximumRegressionPercent: 10,
      minimumSampleCount: 5,
    }).status,
    PERFORMANCE_RESULT.FAIL,
  );
});

test('same-environment comparison requires the same driver readiness protocol', () => {
  const samples = {
    login_to_interactive: [1000, 1000, 1000, 1000, 1000],
    company_switch: [1000, 1000, 1000, 1000, 1000],
    form_open: [1000, 1000, 1000, 1000, 1000],
  };
  const control = report({ scenarios: samples, gitSha: 'b'.repeat(40) });
  const candidate = report({ scenarios: samples });
  const compare = () => compareSameEnvironmentPerformance({
    control, candidate, maximumRegressionPercent: 10,
  });
  assert.equal(compare().status, PERFORMANCE_RESULT.PASS, 'historical locator replay');
  candidate.measurement.readiness_protocol = 'playwright-bounded-visibility-v1';
  assert.equal(compare().reason, 'READINESS_PROTOCOL_MISMATCH');
  control.measurement.readiness_protocol = candidate.measurement.readiness_protocol;
  assert.equal(compare().reason, 'MEASUREMENT_HARNESS_MISMATCH', 'both current digests absent');
  candidate.measurement.harness_sha256 = 'a'.repeat(64);
  assert.equal(compare().reason, 'MEASUREMENT_HARNESS_MISMATCH');
  control.measurement.harness_sha256 = 'b'.repeat(64);
  assert.equal(compare().reason, 'MEASUREMENT_HARNESS_MISMATCH');
  control.measurement.harness_sha256 = candidate.measurement.harness_sha256;
  assert.equal(compare().status, PERFORMANCE_RESULT.PASS);
});

test('same-environment control qualifies hosted hardware without hiding a regression', () => {
  const samples = {
    login_to_interactive: [4000, 4000, 4000, 4000, 4000],
    company_switch: [1000, 1000, 1000, 1000, 1000],
    form_open: [1000, 1000, 1000, 1000, 1000],
  };
  const control = withExecution(report({
    scenarios: {
      login_to_interactive: [4000, 4000, 4000, 4000, 4000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
    gitSha: 'b'.repeat(40),
  }), PERFORMANCE_RESULT.FAIL);
  const candidate = withExecution(report({ scenarios: samples }), PERFORMANCE_RESULT.FAIL);
  const qualified = qualifyPerformanceWithControl({
    control,
    candidate,
    policy,
    controlSha: 'b'.repeat(40),
  });
  assert.equal(qualified.absolute_result, PERFORMANCE_RESULT.FAIL);
  assert.equal(qualified.result, PERFORMANCE_RESULT.PASS);
  assert.equal(qualified.decision.qualification_basis, 'same_environment_control');

  const regressed = withExecution(report({
    scenarios: {
      ...samples,
      login_to_interactive: [4401, 4401, 4401, 4401, 4401],
    },
  }), PERFORMANCE_RESULT.FAIL);
  const rejected = qualifyPerformanceWithControl({
    control,
    candidate: regressed,
    policy,
    controlSha: 'b'.repeat(40),
  });
  assert.equal(rejected.result, PERFORMANCE_RESULT.FAIL);
  assert.equal(rejected.same_environment_regression.reason, 'SAME_ENVIRONMENT_MEDIAN_REGRESSION');
});

test('control evidence fails closed on identity, environment and sample gaps', () => {
  const control = withExecution(report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
    gitSha: 'b'.repeat(40),
  }), PERFORMANCE_RESULT.PASS);
  assert.equal(
    validatePerformanceControl(control, {
      policy,
      expectedSha: 'b'.repeat(40),
      expectedSessionId: 'session-1',
    }).status,
    PERFORMANCE_RESULT.PASS,
  );
  const aggregatedControl = {
    ...control,
    execution: undefined,
    decision: {
      ...control.decision,
      attempts: [{
        execution: {
          status: 'completed',
          valid: true,
          reason: 'EXECUTION_COMPLETED',
        },
      }],
    },
  };
  assert.equal(
    validatePerformanceControl(aggregatedControl, {
      policy,
      expectedSha: 'b'.repeat(40),
      expectedSessionId: 'session-1',
    }).status,
    PERFORMANCE_RESULT.PASS,
  );
  assert.equal(
    validatePerformanceControl(control, {
      policy,
      expectedSha: 'c'.repeat(40),
      expectedSessionId: 'session-1',
    }).status,
    PERFORMANCE_RESULT.FAIL,
  );
  const differentRunner = report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
    cpuModel: 'CPU-B',
  });
  assert.equal(
    compareSameEnvironmentPerformance({
      control,
      candidate: differentRunner,
      maximumRegressionPercent: 10,
    }).status,
    PERFORMANCE_RESULT.INCONCLUSIVE,
  );
  const incomplete = {
    ...control,
    scenarios: {
      ...control.scenarios,
      company_switch: summarizePerformanceSamples([1000, 1000]),
    },
  };
  assert.equal(
    validatePerformanceControl(incomplete, {
      policy,
      expectedSha: 'b'.repeat(40),
      expectedSessionId: 'session-1',
    }).status,
    PERFORMANCE_RESULT.FAIL,
  );
});

test('missing measurement environment is never reported as PASS', () => {
  const decision = evaluatePerformanceAttempt({
    ...report({
      scenarios: {
        login_to_interactive: [1000, 1000, 1000, 1000, 1000],
        company_switch: [1000, 1000, 1000, 1000, 1000],
        form_open: [1000, 1000, 1000, 1000, 1000],
      },
    }),
    runtime_samples: {},
  }, { policy, attemptNumber: 1 });
  assert.equal(decision.status, PERFORMANCE_RESULT.INCONCLUSIVE);
  assert.equal(decision.reason, 'MEASUREMENT_ENVIRONMENT_UNVERIFIED');
});

test('an unavailable cgroup quota remains a stable environment identity', () => {
  const decision = evaluatePerformanceAttempt(report({
    cpuQuota: null,
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1000, 1000, 1000, 1000, 1000],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  }), { policy, attemptNumber: 1 });
  assert.equal(decision.status, PERFORMANCE_RESULT.PASS);
  assert.equal(decision.environment.verified, true);
  assert.equal(decision.environment.facts.cgroup_root_cpu_max, 'unavailable_or_not_exposed');
});

test('company-switch direction samples remain traceable', () => {
  const sample = report({
    scenarios: {
      login_to_interactive: [1000, 1000, 1000, 1000, 1000],
      company_switch: [1900, 2000, 2100, 2200, 2300],
      form_open: [1000, 1000, 1000, 1000, 1000],
    },
  });
  sample.runtime_samples.company_switch = [
    { ...runtimeSample(1), sample: { index: 1, target_company: 'a' } },
    { ...runtimeSample(2), sample: { index: 2, target_company: 'b' } },
  ];
  const decision = evaluatePerformanceAttempt(sample, { policy, attemptNumber: 1 });
  assert.equal(decision.status, PERFORMANCE_RESULT.INCONCLUSIVE);
  assert.equal(sample.runtime_samples.company_switch[0].sample.target_company, 'a');
  assert.equal(sample.runtime_samples.company_switch[1].sample.target_company, 'b');
});
