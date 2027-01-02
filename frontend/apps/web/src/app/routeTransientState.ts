import type { HistoryState } from 'vue-router';
import { ROUTE_TRANSIENT_INTERACTION_KEYS } from './routeStateTaxonomy';

export const ROUTE_TRANSIENT_STATE_KEY = 'sc.route.transient.v1';

export type RouteTransientState = Record<string, string>;

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function scalarText(value: unknown): string {
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  if (typeof value === 'boolean') return value ? '1' : '0';
  return '';
}

function browserHistoryState(): unknown {
  return typeof window === 'undefined' ? undefined : window.history.state;
}

export function readRouteTransientState(
  historyState: unknown = browserHistoryState(),
): RouteTransientState {
  const raw = record(record(historyState)[ROUTE_TRANSIENT_STATE_KEY]);
  const next: RouteTransientState = {};
  for (const key of ROUTE_TRANSIENT_INTERACTION_KEYS) {
    const value = scalarText(raw[key]);
    if (value) next[key] = value;
  }
  return next;
}

export function routeTransientHistoryState(
  values: Record<string, unknown>,
): HistoryState {
  const transient: RouteTransientState = {};
  for (const key of ROUTE_TRANSIENT_INTERACTION_KEYS) {
    const value = scalarText(values[key]);
    if (value) transient[key] = value;
  }
  return { [ROUTE_TRANSIENT_STATE_KEY]: transient };
}
