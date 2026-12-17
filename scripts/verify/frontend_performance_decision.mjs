#!/usr/bin/env node

import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

export const PERFORMANCE_ATTEMPT_SCHEMA = 'frontend-performance-attempt/v1';
export const PERFORMANCE_DECISION_SCHEMA = 'frontend-performance-decision/v1';
export const PERFORMANCE_RESULT = Object.freeze({
  PASS: 'PASS',
  FAIL: 'FAIL',
  INCONCLUSIVE: 'INCONCLUSIVE',
});

function fullCommitSha(value) {
  return typeof value === 'string' && /^[0-9a-f]{40}$/.test(value);
}

function finiteNonNegative(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0;
}

export function summarizePerformanceSamples(samples) {
  if (!Array.isArray(samples) || samples.length === 0 || !samples.every(finiteNonNegative)) return null;
  const ordered = [...samples].sort((left, right) => left - right);
  const p95Index = Math.max(0, Math.ceil(ordered.length * 0.95) - 1);
  return {
    samples_ms: [...samples],
    sample_count: samples.length,
    median_ms: ordered[Math.floor(ordered.length / 2)],
    p95_ms: ordered[p95Index],
    max_ms: ordered.at(-1),
    slowest_ms: ordered.at(-1),
  };
}

export function medianUncertaintyBand(samples, {
  confidenceLevel = 0.95,
  iterations = 10000,
  seed = '',
} = {}) {
  if (!Array.isArray(samples) || samples.length < 2 || !samples.every(finiteNonNegative)) return null;
  const normalizedIterations = Math.max(200, Math.min(20000, Math.trunc(Number(iterations) || 10000)));
  const digest = crypto.createHash('sha256')
    .update(`${seed}|${JSON.stringify(samples)}`)
    .digest();
  let state = digest.readUInt32LE(0) || 1;
  const random = () => {
    state ^= state << 13;
    state ^= state >>> 17;
    state ^= state << 5;
    return (state >>> 0) / 0x100000000;
  };
  const medians = [];
  for (let iteration = 0; iteration < normalizedIterations; iteration += 1) {
    const resample = Array.from({ length: samples.length }, () => (
      samples[Math.floor(random() * samples.length)]
    ));
    medians.push(summarizePerformanceSamples(resample).median_ms);
  }
  medians.sort((left, right) => left - right);
  const alpha = Math.max(0, Math.min(0.5, (1 - Number(confidenceLevel)) / 2));
  const lower = medians[Math.floor(alpha * (medians.length - 1))];
  const upper = medians[Math.ceil((1 - alpha) * (medians.length - 1))];
  return {
    method: 'deterministic-bootstrap-median/v1',
    confidence_level: Number(confidenceLevel),
    iterations: normalizedIterations,
    seed_scheme: 'sha256-samples',
    median_ms: summarizePerformanceSamples(samples).median_ms,
    lower_ms: lower,
    upper_ms: upper,
  };
}

function runtimeSamples(report) {
  return Object.values(report?.runtime_samples || {}).flat().filter((row) => row && typeof row === 'object');
}

export function performanceEnvironment(report) {
  const environment = report?.environment || {};
  const runnerFacts = runtimeSamples(report)
    .flatMap((sample) => [sample.runner_diagnostics?.before, sample.runner_diagnostics?.after])
    .filter((value) => value && typeof value === 'object');
  const cpuModels = [...new Set(runnerFacts.flatMap((value) => value.cpu_models || []))].sort();
  const cpuQuotas = [...new Set(runnerFacts.map((value) => (
    typeof value.cgroup_root_cpu_max === 'string' && value.cgroup_root_cpu_max
      ? value.cgroup_root_cpu_max
      : 'unavailable_or_not_exposed'
  )))].sort();
  const facts = {
    browser: String(environment.browser || ''),
    platform: String(environment.platform || ''),
    database: String(environment.database || report?.database || ''),
    base_url: String(environment.base_url || report?.base_url || ''),
    cpu_models: cpuModels,
    cgroup_root_cpu_max: cpuQuotas.length === 1 ? cpuQuotas[0] : cpuQuotas,
  };
  const verified = Boolean(
    facts.browser
    && facts.platform
    && facts.database
    && facts.base_url
    && cpuModels.length > 0
    && cpuQuotas.length === 1
    && runnerFacts.length >= 2
  );
  const fingerprint = crypto.createHash('sha256')
    .update(JSON.stringify(facts))
    .digest('hex');
  return { verified, fingerprint, facts };
}

export function performanceProtocol(report, policy) {
  return {
    schema: PERFORMANCE_ATTEMPT_SCHEMA,
    report_schema: String(report?.schema_version || ''),
    sample_count: Number(policy?.minimum_sample_count || 0),
    percentile_rule: String(policy?.percentile_rule || ''),
    company_switch_warmup_runs: Number(policy?.company_switch_warmup_runs || 0),
    uncertainty_method: String(
      policy?.measurement_uncertainty?.method || 'deterministic-bootstrap-median/v1',
    ),
    uncertainty_confidence_level: Number(
      policy?.measurement_uncertainty?.confidence_level || 0.95,
    ),
    uncertainty_iterations: Number(policy?.measurement_uncertainty?.iterations || 10000),
  };
}

export function performanceExecution(report) {
  const decisionStatus = report?.decision?.status;
  const expectedProbeExitCode = decisionStatus === PERFORMANCE_RESULT.PASS
    ? 0
    : decisionStatus === PERFORMANCE_RESULT.INCONCLUSIVE
      ? 75
      : decisionStatus === PERFORMANCE_RESULT.FAIL
        ? 1
        : report?.result === PERFORMANCE_RESULT.FAIL ? 1 : null;
  const expectedCommandExitCode = expectedProbeExitCode === null
    ? null
    : expectedProbeExitCode === 0 ? 0 : 2;
  const execution = report?.execution;
  const actual = {
    measurement_completed: execution?.measurement_completed === true,
    probe_exit_code: execution?.probe_exit_code,
    cleanup_exit_code: execution?.cleanup_exit_code,
    command_exit_code: execution?.command_exit_code,
  };
  const valid = Boolean(
    expectedProbeExitCode !== null
    && actual.measurement_completed
    && Number.isInteger(actual.probe_exit_code)
    && actual.probe_exit_code === expectedProbeExitCode
    && Number.isInteger(actual.cleanup_exit_code)
    && actual.cleanup_exit_code === 0
    && Number.isInteger(actual.command_exit_code)
    && actual.command_exit_code === expectedCommandExitCode
  );
  return {
    status: valid ? 'completed' : 'failed',
    valid,
    reason: valid ? 'EXECUTION_COMPLETED' : 'EXECUTION_EVIDENCE_INVALID',
    expected_probe_exit_code: expectedProbeExitCode,
    expected_command_exit_code: expectedCommandExitCode,
    ...actual,
  };
}

export function stampPerformanceExecution(report, {
  commandExitCode,
  executionEvidence = {},
} = {}) {
  return {
    ...report,
    execution: {
      measurement_completed: true,
      probe_exit_code: executionEvidence.probe_exit_code ?? null,
      cleanup_exit_code: executionEvidence.cleanup_exit_code ?? null,
      command_exit_code: Number(commandExitCode),
    },
  };
}

function scenarioClassification(name, metrics, budget, policy, report) {
  const minimumSamples = Number(policy?.minimum_sample_count || 5);
  const samples = metrics?.samples_ms;
  if (!Array.isArray(samples) || samples.length < minimumSamples || !samples.every(finiteNonNegative)) {
    return {
      scenario: name,
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'PERFORMANCE_SAMPLES_INCOMPLETE',
      sample_count: Array.isArray(samples) ? samples.length : 0,
    };
  }
  const calculated = summarizePerformanceSamples(samples);
  if (!calculated) {
    return {
      scenario: name,
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'PERFORMANCE_SAMPLES_INVALID',
      sample_count: samples.length,
    };
  }
  for (const key of ['median_ms', 'p95_ms', 'max_ms']) {
    if (metrics?.[key] !== calculated[key]) {
      return {
        scenario: name,
        status: PERFORMANCE_RESULT.FAIL,
        reason: 'PERFORMANCE_SUMMARY_MISMATCH',
        metric: key,
        observed: calculated[key],
        reported: metrics?.[key] ?? null,
      };
    }
  }
  const uncertainty = medianUncertaintyBand(
    samples,
    {
      confidenceLevel: Number(policy?.measurement_uncertainty?.confidence_level || 0.95),
      iterations: Number(policy?.measurement_uncertainty?.iterations || 10000),
      seed: `${report?.git_sha || ''}:${report?.measurement?.session_id || ''}:${name}`,
    },
  );
  const pointPass = (
    calculated.median_ms <= Number(budget?.median_ms)
    && calculated.p95_ms <= Number(budget?.p95_ms)
    && calculated.max_ms <= Number(budget?.max_ms)
  );
  if (pointPass) {
    return {
      scenario: name,
      status: PERFORMANCE_RESULT.PASS,
      reason: 'WITHIN_ABSOLUTE_BUDGET',
      metrics: calculated,
      median_uncertainty: uncertainty,
    };
  }
  if (
    calculated.p95_ms > Number(budget?.p95_ms)
    || calculated.max_ms > Number(budget?.max_ms)
  ) {
    return {
      scenario: name,
      status: PERFORMANCE_RESULT.FAIL,
      reason: 'TAIL_OR_MAX_BUDGET_EXCEEDED',
      metrics: calculated,
      budget,
      median_uncertainty: uncertainty,
    };
  }
  if (
    calculated.median_ms > Number(budget?.median_ms)
    && uncertainty
    && uncertainty.lower_ms <= Number(budget?.median_ms)
  ) {
    return {
      scenario: name,
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'MEDIAN_BUDGET_UNCERTAIN',
      metrics: calculated,
      budget,
      median_uncertainty: uncertainty,
    };
  }
  return {
    scenario: name,
    status: PERFORMANCE_RESULT.FAIL,
    reason: 'MEDIAN_BUDGET_EXCEEDED',
    metrics: calculated,
    budget,
    median_uncertainty: uncertainty,
  };
}

export function evaluatePerformanceAttempt(report, {
  policy,
  attemptNumber = 1,
  maximumAttempts = Number(policy?.maximum_attempts || 2),
} = {}) {
  const budgets = report?.budgets || policy?.scenarios || {};
  const skipped = report?.skipped_scenarios || {};
  const scenarioDecisions = {};
  for (const [name, budget] of Object.entries(budgets)) {
    if (skipped[name]) {
      scenarioDecisions[name] = {
        scenario: name,
        status: PERFORMANCE_RESULT.PASS,
        reason: 'DECLARED_SCENARIO_SKIP',
        detail: String(skipped[name]),
      };
      continue;
    }
    scenarioDecisions[name] = scenarioClassification(
      name,
      report?.scenarios?.[name],
      budget,
      policy,
      report,
    );
  }
  const environment = performanceEnvironment(report);
  const statuses = Object.values(scenarioDecisions).map((row) => row.status);
  let status = PERFORMANCE_RESULT.PASS;
  if (statuses.includes(PERFORMANCE_RESULT.FAIL)) status = PERFORMANCE_RESULT.FAIL;
  else if (statuses.includes(PERFORMANCE_RESULT.INCONCLUSIVE)) status = PERFORMANCE_RESULT.INCONCLUSIVE;
  const execution = report?.execution ? performanceExecution(report) : null;
  if (report?.result === PERFORMANCE_RESULT.FAIL || (execution && !execution.valid)) {
    status = PERFORMANCE_RESULT.FAIL;
  } else if (!environment.verified && status === PERFORMANCE_RESULT.PASS) {
    status = PERFORMANCE_RESULT.INCONCLUSIVE;
  }
  const inconclusiveReasons = Object.values(scenarioDecisions)
    .filter((row) => row.status === PERFORMANCE_RESULT.INCONCLUSIVE)
    .map((row) => row.reason);
  const measurementUncertain = Boolean(
    status === PERFORMANCE_RESULT.INCONCLUSIVE
    && environment.verified
    && inconclusiveReasons.length > 0
    && inconclusiveReasons.every((reason) => reason === 'MEDIAN_BUDGET_UNCERTAIN')
  );
  const reason = execution && !execution.valid
    ? 'PERFORMANCE_EXECUTION_INVALID'
    : report?.result === PERFORMANCE_RESULT.FAIL
      ? 'PERFORMANCE_REPORT_FAILED'
      : status === PERFORMANCE_RESULT.PASS
        ? 'ALL_SCENARIOS_WITHIN_BUDGET'
        : status === PERFORMANCE_RESULT.FAIL
          ? 'DEFINITIVE_BUDGET_REGRESSION'
          : !environment.verified
            ? 'MEASUREMENT_ENVIRONMENT_UNVERIFIED'
            : measurementUncertain
              ? 'MEASUREMENT_UNCERTAIN'
              : 'MEASUREMENT_EVIDENCE_INCOMPLETE';
  return {
    schema: PERFORMANCE_DECISION_SCHEMA,
    attempt_number: Number(attemptNumber),
    maximum_attempts: Number(maximumAttempts),
    status,
    reason,
    retry_eligible: measurementUncertain
      && Number(attemptNumber) < Number(maximumAttempts),
    environment,
    protocol: performanceProtocol(report, policy),
    scenario_decisions: scenarioDecisions,
  };
}

export function aggregatePerformanceAttempts(reports, {
  policy,
  maximumAttempts = Number(policy?.maximum_attempts || 2),
} = {}) {
  if (!Array.isArray(reports) || reports.length < 1) {
    throw new Error('at least one performance attempt is required');
  }
  if (reports.length > maximumAttempts) {
    throw new Error(`performance attempt limit exceeded: ${reports.length} > ${maximumAttempts}`);
  }
  const attempts = reports.map((report, index) => ({
    attempt: index + 1,
    git_sha: String(report.git_sha || ''),
    generated_at: String(report.generated_at || ''),
    result: String(report.result || ''),
    execution: performanceExecution(report),
    decision: evaluatePerformanceAttempt(report, {
      policy,
      attemptNumber: index + 1,
      maximumAttempts,
    }),
  }));
  const first = reports[0];
  const identities = new Set(reports.map((report) => JSON.stringify([
    report.git_sha ?? '',
    performanceEnvironment(report).fingerprint,
    report.measurement?.session_id ?? '',
    report.measurement?.readiness_protocol ?? 'playwright-locator-wait-v1',
    report.measurement?.harness_sha256 ?? '',
  ])));
  const hasDefinitiveFailure = attempts.some((row) => row.decision.status === PERFORMANCE_RESULT.FAIL);
  const hasInvalidExecution = attempts.some((row) => !row.execution.valid);
  const hasInvalidEvidence = attempts.some((row) => (
    row.decision.status === PERFORMANCE_RESULT.INCONCLUSIVE
    && row.decision.reason !== 'MEASUREMENT_UNCERTAIN'
  ));
  if (hasInvalidExecution) {
    return {
      ...first,
      result: PERFORMANCE_RESULT.FAIL,
      decision: {
        schema: PERFORMANCE_DECISION_SCHEMA,
        status: PERFORMANCE_RESULT.FAIL,
        reason: 'PERFORMANCE_ATTEMPT_EXECUTION_FAILED',
        retry_eligible: false,
        attempts,
        maximum_attempts: maximumAttempts,
      },
    };
  }
  if (identities.size !== 1) {
    return {
      ...first,
      result: PERFORMANCE_RESULT.INCONCLUSIVE,
      decision: {
        schema: PERFORMANCE_DECISION_SCHEMA,
        status: PERFORMANCE_RESULT.INCONCLUSIVE,
        reason: 'PERFORMANCE_ATTEMPT_IDENTITY_MISMATCH',
        retry_eligible: false,
        attempts,
        maximum_attempts: maximumAttempts,
      },
    };
  }
  if (hasDefinitiveFailure) {
    const failed = attempts.find((row) => row.decision.status === PERFORMANCE_RESULT.FAIL);
    return {
      ...first,
      result: PERFORMANCE_RESULT.FAIL,
      decision: {
        ...failed.decision,
        attempts,
        retry_eligible: false,
        maximum_attempts: maximumAttempts,
      },
    };
  }
  if (hasInvalidEvidence) {
    return {
      ...first,
      result: PERFORMANCE_RESULT.INCONCLUSIVE,
      decision: {
        schema: PERFORMANCE_DECISION_SCHEMA,
        status: PERFORMANCE_RESULT.INCONCLUSIVE,
        reason: 'PERFORMANCE_ATTEMPT_EVIDENCE_INCOMPLETE',
        retry_eligible: false,
        attempts,
        maximum_attempts: maximumAttempts,
      },
    };
  }
  const scenarios = {};
  for (const name of Object.keys(first?.budgets || policy?.scenarios || {})) {
    const samples = reports.flatMap((report) => report?.scenarios?.[name]?.samples_ms || []);
    scenarios[name] = summarizePerformanceSamples(samples) || {
      samples_ms: samples,
      sample_count: samples.length,
      median_ms: null,
      p95_ms: null,
      max_ms: null,
      slowest_ms: null,
    };
  }
  const combined = {
    ...first,
    result: PERFORMANCE_RESULT.INCONCLUSIVE,
    execution: undefined,
    scenarios,
    runtime_samples: Object.fromEntries(Object.keys(first.runtime_samples || {}).map((name) => [
      name,
      reports.flatMap((report) => report?.runtime_samples?.[name] || []),
    ])),
  };
  const combinedDecision = evaluatePerformanceAttempt(combined, {
    policy,
    attemptNumber: reports.length,
    maximumAttempts,
  });
  return {
    ...combined,
    attempts,
    result: combinedDecision.status,
    absolute_budget_pass: combinedDecision.status === PERFORMANCE_RESULT.PASS,
    absolute_scenario_pass: Object.fromEntries(Object.entries(combinedDecision.scenario_decisions)
      .map(([name, row]) => [name, row.status === PERFORMANCE_RESULT.PASS])),
    decision: {
      ...combinedDecision,
      attempts,
      retry_count: reports.length - 1,
      combined_sample_sets: reports.length,
    },
  };
}

export function compareSameEnvironmentPerformance({
  control,
  candidate,
  maximumRegressionPercent,
  minimumSampleCount = 5,
}) {
  const controlEnvironment = performanceEnvironment(control);
  const candidateEnvironment = performanceEnvironment(candidate);
  const controlSha = String(control?.git_sha || '');
  const candidateSha = String(candidate?.git_sha || '');
  const sameSession = (
    control?.measurement?.session_id
    && control.measurement.session_id === candidate?.measurement?.session_id
  );
  if (
    !fullCommitSha(controlSha)
    || !fullCommitSha(candidateSha)
    || controlSha === candidateSha
  ) {
    return {
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'SAME_ENVIRONMENT_COMMIT_IDENTITY_NOT_PROVEN',
      control_sha: controlSha || null,
      candidate_sha: candidateSha || null,
    };
  }
  if (
    !controlEnvironment.verified
    || !candidateEnvironment.verified
    || controlEnvironment.fingerprint !== candidateEnvironment.fingerprint
    || !sameSession
  ) {
    return {
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'SAME_ENVIRONMENT_IDENTITY_NOT_PROVEN',
      control_environment: controlEnvironment,
      candidate_environment: candidateEnvironment,
    };
  }
  if ([control, candidate].some(report => (
    report?.decision?.reason === 'PERFORMANCE_ATTEMPT_IDENTITY_MISMATCH'
  ))) {
    return {
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'PERFORMANCE_ATTEMPT_IDENTITY_MISMATCH',
    };
  }
  const controlReadiness = control?.measurement?.readiness_protocol ?? 'playwright-locator-wait-v1';
  const candidateReadiness = candidate?.measurement?.readiness_protocol ?? 'playwright-locator-wait-v1';
  if (controlReadiness !== candidateReadiness) {
    return {
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'READINESS_PROTOCOL_MISMATCH',
      control_readiness_protocol: controlReadiness,
      candidate_readiness_protocol: candidateReadiness,
    };
  }
  const controlHarness = control?.measurement?.harness_sha256;
  const candidateHarness = candidate?.measurement?.harness_sha256;
  const historicalLocatorReplay = candidateReadiness === 'playwright-locator-wait-v1'
    && controlHarness === undefined && candidateHarness === undefined;
  if (!historicalLocatorReplay
      && (typeof candidateHarness !== 'string' || !/^[a-f0-9]{64}$/.test(candidateHarness)
        || controlHarness !== candidateHarness)) {
    return {
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'MEASUREMENT_HARNESS_MISMATCH',
      control_harness_sha256: controlHarness ?? null,
      candidate_harness_sha256: candidateHarness ?? null,
    };
  }
  const regressionLimit = Number(maximumRegressionPercent);
  if (!Number.isFinite(regressionLimit) || regressionLimit < 0) {
    return {
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'SAME_ENVIRONMENT_REGRESSION_THRESHOLD_INVALID',
    };
  }
  const scenarioNames = Object.keys(candidate?.budgets || {});
  if (!scenarioNames.length) {
    return {
      status: PERFORMANCE_RESULT.INCONCLUSIVE,
      reason: 'SAME_ENVIRONMENT_SCENARIOS_MISSING',
    };
  }
  const scenarios = {};
  let status = PERFORMANCE_RESULT.PASS;
  for (const name of scenarioNames) {
    const controlSkipped = Boolean(control?.skipped_scenarios?.[name]);
    const candidateSkipped = Boolean(candidate?.skipped_scenarios?.[name]);
    if (controlSkipped || candidateSkipped) {
      if (controlSkipped && candidateSkipped) {
        scenarios[name] = {
          status: PERFORMANCE_RESULT.PASS,
          reason: 'DECLARED_SCENARIO_SKIP_IN_BOTH_GROUPS',
        };
        continue;
      }
      scenarios[name] = {
        status: PERFORMANCE_RESULT.INCONCLUSIVE,
        reason: 'COMPARISON_SCENARIO_SKIP_MISMATCH',
      };
      status = PERFORMANCE_RESULT.INCONCLUSIVE;
      continue;
    }
    const controlSamples = control?.scenarios?.[name]?.samples_ms;
    const candidateSamples = candidate?.scenarios?.[name]?.samples_ms;
    if (
      !Array.isArray(controlSamples)
      || controlSamples.length < Number(minimumSampleCount)
      || !Array.isArray(candidateSamples)
      || candidateSamples.length < Number(minimumSampleCount)
    ) {
      scenarios[name] = {
        status: PERFORMANCE_RESULT.INCONCLUSIVE,
        reason: 'COMPARISON_SAMPLES_INCOMPLETE',
      };
      status = PERFORMANCE_RESULT.INCONCLUSIVE;
      continue;
    }
    const controlMetrics = summarizePerformanceSamples(control?.scenarios?.[name]?.samples_ms);
    const candidateMetrics = summarizePerformanceSamples(candidate?.scenarios?.[name]?.samples_ms);
    if (
      !controlMetrics
      || !candidateMetrics
      || !finiteNonNegative(controlMetrics.median_ms)
      || controlMetrics.median_ms <= 0
      || !finiteNonNegative(candidateMetrics.median_ms)
    ) {
      scenarios[name] = {
        status: PERFORMANCE_RESULT.INCONCLUSIVE,
        reason: 'COMPARISON_SAMPLES_INCOMPLETE',
      };
      status = PERFORMANCE_RESULT.INCONCLUSIVE;
      continue;
    }
    const medianRegressionPercent = (
      (candidateMetrics.median_ms - controlMetrics.median_ms) / controlMetrics.median_ms
    ) * 100;
    if (!Number.isFinite(medianRegressionPercent)) {
      scenarios[name] = {
        status: PERFORMANCE_RESULT.INCONCLUSIVE,
        reason: 'COMPARISON_REGRESSION_NOT_FINITE',
      };
      status = PERFORMANCE_RESULT.INCONCLUSIVE;
      continue;
    }
    const failed = medianRegressionPercent > regressionLimit;
    scenarios[name] = {
      status: failed ? PERFORMANCE_RESULT.FAIL : PERFORMANCE_RESULT.PASS,
      control_median_ms: controlMetrics.median_ms,
      candidate_median_ms: candidateMetrics.median_ms,
      median_regression_percent: medianRegressionPercent,
    };
    if (failed) status = PERFORMANCE_RESULT.FAIL;
  }
  return {
    status,
    reason: status === PERFORMANCE_RESULT.PASS
      ? 'SAME_ENVIRONMENT_MEDIAN_WITHIN_LIMIT'
      : status === PERFORMANCE_RESULT.FAIL
        ? 'SAME_ENVIRONMENT_MEDIAN_REGRESSION'
        : 'SAME_ENVIRONMENT_COMPARISON_INCONCLUSIVE',
    maximum_regression_percent: regressionLimit,
    session_id: control.measurement.session_id,
    control_sha: controlSha,
    candidate_sha: candidateSha,
    environment_fingerprint: controlEnvironment.fingerprint,
    scenarios,
  };
}

export function validatePerformanceControl(report, {
  policy,
  expectedSha,
  expectedSessionId,
  minimumSampleCount = Number(policy?.minimum_sample_count || 5),
} = {}) {
  const reasons = [];
  const attemptExecutions = Array.isArray(report?.decision?.attempts)
    ? report.decision.attempts.map((attempt) => attempt?.execution).filter(Boolean)
    : [];
  const execution = report?.execution
    ? performanceExecution(report)
    : attemptExecutions.length > 0
      ? {
        status: attemptExecutions.every((row) => row.valid === true)
          ? 'completed'
          : 'failed',
        valid: attemptExecutions.every((row) => row.valid === true),
        reason: attemptExecutions.every((row) => row.valid === true)
          ? 'ALL_ATTEMPT_EXECUTIONS_COMPLETED'
          : 'ATTEMPT_EXECUTION_EVIDENCE_INVALID',
        attempts: attemptExecutions,
      }
      : performanceExecution(report);
  const environment = performanceEnvironment(report);
  const gitSha = String(report?.git_sha || '');
  const sessionId = String(report?.measurement?.session_id || '');
  if (!fullCommitSha(gitSha) || gitSha !== String(expectedSha || '')) {
    reasons.push('CONTROL_SHA_MISMATCH');
  }
  if (!expectedSessionId || !sessionId || sessionId !== String(expectedSessionId)) {
    reasons.push('CONTROL_SESSION_MISMATCH');
  }
  if (!execution.valid) {
    reasons.push('CONTROL_EXECUTION_INVALID');
  }
  if (!environment.verified) {
    reasons.push('CONTROL_ENVIRONMENT_UNVERIFIED');
  }
  const scenarios = {};
  for (const name of Object.keys(policy?.scenarios || {})) {
    if (report?.skipped_scenarios?.[name]) {
      scenarios[name] = {
        status: PERFORMANCE_RESULT.PASS,
        reason: 'DECLARED_SCENARIO_SKIP',
      };
      continue;
    }
    const samples = report?.scenarios?.[name]?.samples_ms;
    if (
      !Array.isArray(samples)
      || samples.length < Number(minimumSampleCount)
      || !samples.every(finiteNonNegative)
    ) {
      scenarios[name] = {
        status: PERFORMANCE_RESULT.INCONCLUSIVE,
        reason: 'CONTROL_SAMPLES_INCOMPLETE',
        sample_count: Array.isArray(samples) ? samples.length : 0,
      };
      reasons.push(`CONTROL_SAMPLES_INCOMPLETE:${name}`);
    } else {
      scenarios[name] = {
        status: PERFORMANCE_RESULT.PASS,
        reason: 'CONTROL_SAMPLES_VALID',
        sample_count: samples.length,
      };
    }
  }
  return {
    status: reasons.length === 0 ? PERFORMANCE_RESULT.PASS : PERFORMANCE_RESULT.FAIL,
    reason: reasons.length === 0
      ? 'CONTROL_MEASUREMENT_VALID'
      : 'CONTROL_MEASUREMENT_INVALID',
    reasons,
    git_sha: gitSha,
    session_id: sessionId,
    execution,
    environment,
    scenarios,
  };
}

export function qualifyPerformanceWithControl({
  control,
  candidate,
  policy,
  controlSha,
  maximumRegressionPercent = Number(policy?.maximum_relative_regression_percent),
  minimumSampleCount = Number(policy?.minimum_sample_count || 5),
}) {
  const absoluteStatus = String(candidate?.result || candidate?.decision?.status || '');
  const controlEvidence = validatePerformanceControl(control, {
    policy,
    expectedSha: controlSha,
    expectedSessionId: candidate?.measurement?.session_id,
    minimumSampleCount,
  });
  if (controlEvidence.status !== PERFORMANCE_RESULT.PASS) {
    return {
      ...candidate,
      absolute_result: absoluteStatus,
      absolute_budget_pass: absoluteStatus === PERFORMANCE_RESULT.PASS,
      result: PERFORMANCE_RESULT.FAIL,
      control_evidence: controlEvidence,
      decision: {
        ...(candidate?.decision || {}),
        absolute_status: absoluteStatus,
        absolute_reason: candidate?.decision?.reason || '',
        status: PERFORMANCE_RESULT.FAIL,
        reason: 'CONTROL_PERFORMANCE_EVIDENCE_INVALID',
        qualification_basis: 'same_environment_control',
      },
    };
  }
  const comparison = compareSameEnvironmentPerformance({
    control,
    candidate,
    maximumRegressionPercent,
    minimumSampleCount,
  });
  return {
    ...candidate,
    absolute_result: absoluteStatus,
    absolute_budget_pass: absoluteStatus === PERFORMANCE_RESULT.PASS,
    result: comparison.status,
    control_evidence: controlEvidence,
    same_environment_regression: comparison,
    decision: {
      ...(candidate?.decision || {}),
      absolute_status: absoluteStatus,
      absolute_reason: candidate?.decision?.reason || '',
      status: comparison.status,
      reason: comparison.reason,
      qualification_basis: 'same_environment_control',
    },
  };
}

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

function cli() {
  const [command, ...args] = process.argv.slice(2);
  if (command === 'should-retry') {
    const [file] = args;
    if (!file) throw new Error('should-retry requires a report path');
    const report = readJson(file);
    const policy = readJson('config/frontend/release_performance_budgets_v1.json');
    const decision = evaluatePerformanceAttempt(report, {
      policy,
      maximumAttempts: Number(policy.maximum_attempts || 2),
    });
    process.exitCode = decision.retry_eligible ? 0 : 1;
    return;
  }
  if (command === 'stamp-execution') {
    const reportIndex = args.indexOf('--report');
    const executionIndex = args.indexOf('--execution');
    const statusIndex = args.indexOf('--command-status');
    if (reportIndex < 0 || executionIndex < 0 || statusIndex < 0) {
      throw new Error('stamp-execution requires --report, --execution and --command-status');
    }
    const reportPath = args[reportIndex + 1];
    const executionPath = args[executionIndex + 1];
    const commandExitCode = Number(args[statusIndex + 1]);
    if (!Number.isInteger(commandExitCode)) throw new Error('invalid command exit status');
    const report = readJson(reportPath);
    const executionEvidence = fs.existsSync(executionPath) ? readJson(executionPath) : {};
    const stamped = stampPerformanceExecution(report, { commandExitCode, executionEvidence });
    const temporary = `${reportPath}.tmp`;
    fs.writeFileSync(temporary, `${JSON.stringify(stamped, null, 2)}\n`);
    fs.renameSync(temporary, reportPath);
    return;
  }
  if (command === 'aggregate') {
    const budgetIndex = args.indexOf('--budget');
    const outputIndex = args.indexOf('--output');
    const controlIndex = args.indexOf('--control');
    const controlShaIndex = args.indexOf('--control-sha');
    if (budgetIndex < 0 || outputIndex < 0) {
      throw new Error('aggregate requires --budget and --output');
    }
    const budgetPath = args[budgetIndex + 1];
    const outputPath = args[outputIndex + 1];
    const consumed = new Set([budgetIndex, budgetIndex + 1, outputIndex, outputIndex + 1]);
    if (controlIndex >= 0) consumed.add(controlIndex).add(controlIndex + 1);
    if (controlShaIndex >= 0) consumed.add(controlShaIndex).add(controlShaIndex + 1);
    if (controlIndex >= 0 && controlShaIndex < 0) {
      throw new Error('aggregate with --control requires --control-sha');
    }
    const reportPaths = args.filter((_, index) => !consumed.has(index));
    const policy = readJson(budgetPath);
    const reports = reportPaths.map(readJson);
    let result = aggregatePerformanceAttempts(reports, { policy });
    if (controlIndex >= 0) {
      const controlPath = args[controlIndex + 1];
      result = qualifyPerformanceWithControl({
        control: readJson(controlPath),
        candidate: result,
        policy,
        controlSha: args[controlShaIndex + 1],
        maximumRegressionPercent: Number(policy.maximum_relative_regression_percent),
        minimumSampleCount: Number(policy.minimum_sample_count || 5),
      });
    }
    fs.mkdirSync(path.dirname(outputPath), { recursive: true });
    fs.writeFileSync(outputPath, `${JSON.stringify(result, null, 2)}\n`);
    console.log(`[frontend_performance_decision] ${result.result} attempts=${reports.length}`);
    process.exitCode = result.result === PERFORMANCE_RESULT.PASS
      ? 0
      : result.result === PERFORMANCE_RESULT.INCONCLUSIVE ? 75 : 1;
    return;
  }
  if (command === 'validate-control') {
    const budgetIndex = args.indexOf('--budget');
    const reportIndex = args.indexOf('--report');
    const shaIndex = args.indexOf('--expected-sha');
    const sessionIndex = args.indexOf('--expected-session');
    if (budgetIndex < 0 || reportIndex < 0 || shaIndex < 0 || sessionIndex < 0) {
      throw new Error(
        'validate-control requires --budget, --report, --expected-sha and --expected-session',
      );
    }
    const policy = readJson(args[budgetIndex + 1]);
    const control = readJson(args[reportIndex + 1]);
    const result = validatePerformanceControl(control, {
      policy,
      expectedSha: args[shaIndex + 1],
      expectedSessionId: args[sessionIndex + 1],
      minimumSampleCount: Number(policy.minimum_sample_count || 5),
    });
    console.log(`[frontend_performance_decision] control ${result.status} reasons=${result.reasons.join(',') || 'none'}`);
    process.exitCode = result.status === PERFORMANCE_RESULT.PASS ? 0 : 2;
    return;
  }
  throw new Error(`unknown command: ${command || '(missing)'}`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    cli();
  } catch (error) {
    console.error(`[frontend_performance_decision] FAIL ${error.message}`);
    process.exitCode = 2;
  }
}
