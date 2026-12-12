import type { ProjectionRefreshPolicy } from './sceneActionProtocol';

type RefreshTarget = 'scene_projection' | 'workbench_projection' | 'role_surface_projection';

export interface ProjectionRefreshContext {
  policy?: ProjectionRefreshPolicy | null;
  refreshScene?: () => Promise<void> | void;
  refreshSession?: () => Promise<void> | void;
  ownsOperation?: () => boolean;
  recordTrace?: (params: { intent: string; writeMode?: string; latencyMs?: number | null }) => void;
}

export function projectionRefreshPolicyForMode(mode: unknown): ProjectionRefreshPolicy | undefined {
  if (mode === 'none') return { on_success: [], mode, scope: 'page' };
  if (mode !== 'partial' && mode !== 'full') return undefined;
  const targets = ['scene_projection'];
  if (mode === 'full') targets.push('workbench_projection');
  return { on_success: targets, mode, scope: 'page' };
}

function normalizeTargets(policy?: ProjectionRefreshPolicy | null): RefreshTarget[] {
  const rows = Array.isArray(policy?.on_success) ? policy?.on_success : [];
  const out: RefreshTarget[] = [];
  const seen = new Set<string>();
  for (const item of rows) {
    const target = String(item || '').trim().toLowerCase();
    if (!target || seen.has(target)) continue;
    if (target === 'scene_projection' || target === 'workbench_projection' || target === 'role_surface_projection') {
      seen.add(target);
      out.push(target as RefreshTarget);
    }
  }
  return out;
}

export async function executeProjectionRefresh(ctx: ProjectionRefreshContext) {
  const startedAt = Date.now();
  const targets = normalizeTargets(ctx.policy);
  let sessionRefreshed = false;
  for (const target of targets) {
    if (ctx.ownsOperation?.() === false) break;
    if (target === 'scene_projection') {
      await ctx.refreshScene?.();
    } else if (!sessionRefreshed) {
      sessionRefreshed = true;
      await ctx.refreshSession?.();
    }
  }
  const elapsed = Date.now() - startedAt;
  // Client-only trace label for the local projection-refresh step.  The
  // ``local:`` namespace cannot collide with a dispatched contract intent, so
  // it is never mistaken for one (see scripts/verify/frontend_decision_authority.py).
  if (targets.length && ctx.ownsOperation?.() !== false) ctx.recordTrace?.({
    intent: 'local:projection_refresh',
    writeMode: targets.join(','),
    latencyMs: elapsed,
  });
  return {
    targetCount: targets.length,
    targets,
    latencyMs: elapsed,
  };
}

