import { resolveBatchActionGuard } from './actionViewBatchRuntime';

export function resolveBatchActionGuardDecision(options: {
  targetModel: string;
  selectedCount: number;
  action: 'archive' | 'activate' | 'delete';
  hasActiveField: boolean;
  deleteMode: string;
}): { ok: boolean; reason?: string } {
  return resolveBatchActionGuard({
    targetModel: options.targetModel,
    selectedCount: options.selectedCount,
    action: options.action,
    hasActiveField: options.hasActiveField,
    deleteMode: options.deleteMode,
  });
}

export function resolveBatchDeleteExecutionSeed(options: {
  selectedIds: number[];
  buildIdempotencyKey: (action: string, ids: number[], extra: Record<string, unknown>) => string;
}): {
  dryRunIdempotencyKey: string;
  idempotencyKey: string;
} {
  return {
    dryRunIdempotencyKey: options.buildIdempotencyKey('delete.dry_run', options.selectedIds, { delete_mode: 'unlink', dry_run: true }),
    idempotencyKey: options.buildIdempotencyKey('delete', options.selectedIds, { delete_mode: 'unlink' }),
  };
}
