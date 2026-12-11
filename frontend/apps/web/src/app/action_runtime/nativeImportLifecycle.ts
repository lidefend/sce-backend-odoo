import type { ApiDataImportContract } from '../../api/data';
import { currentContextEpoch, isCurrentContextEpoch } from '../contextEpoch';

export type NativeImportOpenRequest = {
  model: string;
  context: Record<string, unknown>;
  buildIdempotencyKey: (file: File) => string;
  ownsOperation: () => boolean;
  canRequest: () => boolean;
};

export type NativeImportCompletion =
  | { kind: 'committed'; importedCount: number; ids: number[]; deduplicated: boolean }
  | { kind: 'unverified' };

type NativeImportExecution = NativeImportCompletion | { kind: 'rejected' };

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
): NativeImportExecution {
  if (!matchesNativeImportResponse(result, model, 'execute', fileDigest)
    || !Number.isSafeInteger(result.imported_count) || result.imported_count < 0
    || !Array.isArray(result.ids) || result.ids.length !== result.imported_count
    || result.ids.some((id) => !Number.isSafeInteger(id) || id <= 0)) return { kind: 'unverified' };
  if (result.valid === true && result.error_count === 0) {
    return {
      kind: 'committed', importedCount: result.imported_count, ids: result.ids,
      deduplicated: result.idempotency_deduplicated === true,
    };
  }
  if (result.valid === false && Number.isSafeInteger(result.error_count) && result.error_count > 0 && !result.ids.length) {
    return { kind: 'rejected' };
  }
  return { kind: 'unverified' };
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
