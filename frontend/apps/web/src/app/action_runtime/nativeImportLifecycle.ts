import type { ApiDataImportContract } from '../../api/data';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { createTraceId } from '../../services/trace';
import { currentContextEpoch, isCurrentContextEpoch } from '../contextEpoch';

export type NativeImportOpenRequest = {
  model: string;
  context: Record<string, unknown>;
  policy: NativeImportPolicy;
  ownsOperation: () => boolean;
  canRequest: () => boolean;
};

export type NativeImportCompletion =
  | { kind: 'committed'; importedCount: number; ids: number[]; deduplicated: boolean; restricted: boolean }
  | { kind: 'unverified' };

type NativeImportExecution = NativeImportCompletion | { kind: 'rejected' };

const importPolicy = {
  schema: 'native_import_idempotency.v2', intent: 'api.data.import', phase: 'execute',
  key_param: 'idempotency_key', key_prefix: 'import:v2:', key_scope: ['actor', 'effective_company'],
  identity: ['actor', 'effective_company', 'business_scope', 'native_context', 'model', 'operation',
    'file_sha256', 'file_format', 'column_mapping', 'effective_parser_options'],
  claim: 'database_unique_commit_with_import', same_identity: 'replay_committed_receipt',
  conflict_reason: 'IDEMPOTENCY_CONFLICT', in_flight_reason: 'IDEMPOTENCY_IN_FLIGHT',
  failed_execution: 'rollback_and_release_claim', noncommitting_phases: ['describe', 'inspect', 'validate'],
  receipt: { replay_field: 'idempotent_replay', status_field: 'receipt_status', available_status: 'available',
    restricted_status: 'restricted', ids_field: 'ids', count_field: 'imported_count',
    scope: 'current_model_read_access_and_business_scope' },
} as const;
export type NativeImportPolicy = typeof importPolicy;

const policyIdentity = JSON.stringify(canonicalIntentRequestValue(importPolicy));

export function resolveNativeImportPolicy(value: unknown): NativeImportPolicy | null {
  return JSON.stringify(canonicalIntentRequestValue(value)) === policyIdentity ? importPolicy : null;
}

type ImportExecutionIdentity = {
  model: string; context: Record<string, unknown>; fileDigest: string; fileName: string; fileType?: string;
  fields: (string | false)[]; columns: string[]; options: Record<string, unknown>;
};

export function createNativeImportExecutions(readEpoch = currentContextEpoch) {
  const unresolved = new Map<string, string>();
  let epoch = readEpoch();
  return {
    begin(input: ImportExecutionIdentity, policy: NativeImportPolicy) {
      const current = readEpoch();
      if (epoch !== current) {
        unresolved.clear();
        epoch = current;
      }
      const identity = JSON.stringify(canonicalIntentRequestValue(input));
      const key = unresolved.get(identity) ?? `${policy.key_prefix}${createTraceId()}`;
      unresolved.set(identity, key);
      return {
        key,
        settle: () => {
          if (unresolved.get(identity) === key) unresolved.delete(identity);
        },
      };
    },
  };
}

// Keep unresolved execution keys across wizard remounts in the same login context.
export const nativeImportExecutions = createNativeImportExecutions();

export function matchesNativeImportResponse(
  result: ApiDataImportContract,
  model: string,
  phase: NonNullable<ApiDataImportContract['phase']>,
  fileDigest?: string,
): boolean {
  return result?.model === model && result.phase === phase && result.dry_run === (phase !== 'execute')
    && (fileDigest === undefined || Boolean(fileDigest && result.file_digest === fileDigest));
}

export function resolveNativeImportExecution(
  result: ApiDataImportContract,
  model: string,
  fileDigest: string,
  executionKey: string,
): NativeImportExecution {
  if (!matchesNativeImportResponse(result, model, 'execute', fileDigest)
    || !Number.isSafeInteger(result.imported_count) || result.imported_count < 0
    || !Array.isArray(result.ids) || result.ids.some(id => !Number.isSafeInteger(id) || id <= 0)) return { kind: 'unverified' };
  if (result.valid === false && Number.isSafeInteger(result.error_count) && result.error_count > 0
    && !result.ids.length && result.imported_count === 0) return { kind: 'rejected' };
  const restricted = result.receipt_status === importPolicy.receipt.restricted_status;
  const validProjection = restricted ? result.ids.length < result.imported_count
    : result.receipt_status === importPolicy.receipt.available_status && result.ids.length === result.imported_count;
  if (result.valid !== true || result.error_count !== 0 || !validProjection
    || result.idempotency_key !== executionKey || typeof result.idempotent_replay !== 'boolean') return { kind: 'unverified' };
  return { kind: 'committed', importedCount: result.imported_count, ids: result.ids,
    deduplicated: result.idempotent_replay, restricted };
}

export type NativeImportRequestTicket = Readonly<{
  epoch: number;
  signal: AbortSignal;
}>;

export type NativeImportInvalidationReason =
  | 'closed'
  | 'settled'
  | 'superseded'
  | 'unmounted';

type OwnerDependencies = {
  currentEpoch: () => number;
  isCurrentEpoch: (epoch: number) => boolean;
  createAbortController: () => AbortController;
};

const DEFAULT_DEPENDENCIES: OwnerDependencies = {
  currentEpoch: currentContextEpoch,
  isCurrentEpoch: isCurrentContextEpoch,
  createAbortController: () => new AbortController(),
};

export function createNativeImportRequestOwner(
  dependencies: OwnerDependencies = DEFAULT_DEPENDENCIES,
) {
  let active: {
    ticket: NativeImportRequestTicket;
    controller: AbortController;
    ownsOperation: () => boolean;
  } | null = null;
  let disposed = false;

  function invalidate(reason: NativeImportInvalidationReason) {
    if (!active) return;
    const controller = active.controller;
    active = null;
    controller.abort(reason);
  }

  function begin(ownsOperation: () => boolean): NativeImportRequestTicket {
    if (disposed) throw new Error('native import lifecycle is disposed');
    invalidate('superseded');
    const controller = dependencies.createAbortController();
    const ticket = { epoch: dependencies.currentEpoch(), signal: controller.signal };
    active = { ticket, controller, ownsOperation };
    return ticket;
  }

  function isCurrent(ticket: NativeImportRequestTicket | null | undefined): boolean {
    return Boolean(ticket && active?.ticket === ticket
      && dependencies.isCurrentEpoch(ticket.epoch) && active.ownsOperation());
  }

  function dispose() {
    disposed = true;
    invalidate('unmounted');
  }

  return { begin, isCurrent, invalidate, dispose };
}
