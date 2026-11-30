import { dictOrEmpty } from './recordUtils';
import type { ContractV2CollaborationEventsIntent } from '../../app/contracts/v2/types';

export type NativeCollaborationEventsContract = {
  enabled: true;
  mode: 'poll';
  intent: ContractV2CollaborationEventsIntent;
  intervalMs: number;
  initialCursor: number;
  pauseWhenHidden: boolean;
  signalKind: 'timeline_refresh';
};

export function resolveNativeCollaborationEventsContract(
  runtimeCollaborationContract: unknown,
): NativeCollaborationEventsContract | null {
  const raw = dictOrEmpty(dictOrEmpty(runtimeCollaborationContract).events);
  const intervalMs = raw.interval_ms;
  const initialCursor = raw.initial_cursor;
  if (
    raw.enabled !== true
    || raw.mode !== 'poll'
    || raw.intent !== 'chatter.events.poll'
    || typeof intervalMs !== 'number'
    || !Number.isInteger(intervalMs)
    || intervalMs < 1000
    || intervalMs > 60000
    || typeof initialCursor !== 'number'
    || !Number.isInteger(initialCursor)
    || initialCursor < 0
    || typeof raw.pause_when_hidden !== 'boolean'
    || raw.signal_kind !== 'timeline_refresh'
  ) return null;
  return {
    enabled: true,
    mode: 'poll',
    intent: 'chatter.events.poll',
    intervalMs,
    initialCursor,
    pauseWhenHidden: raw.pause_when_hidden,
    signalKind: 'timeline_refresh',
  };
}

export type CollaborationPollSignal = {
  kind: 'timeline_refresh';
  eventId: number;
  model: string;
  resId: number;
};

export type CollaborationPollResponse = {
  mode: 'poll';
  cursor: number;
  hasMore: boolean;
  signals: CollaborationPollSignal[];
};

export function decodeCollaborationPollResponse(
  raw: unknown,
  contract: NativeCollaborationEventsContract,
  requestedCursor: number,
): CollaborationPollResponse {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('协作实时响应不是对象');
  }
  const row = raw as Record<string, unknown>;
  const cursor = row.cursor;
  if (
    row.mode !== contract.mode
    || typeof cursor !== 'number'
    || !Number.isInteger(cursor)
    || cursor < requestedCursor
    || typeof row.has_more !== 'boolean'
    || !Array.isArray(row.signals)
  ) {
    throw new Error('协作实时响应与契约不一致');
  }
  const signals = row.signals.map((item, index) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) {
      throw new Error(`协作实时信号 ${index} 无效`);
    }
    const signal = item as Record<string, unknown>;
    const eventId = signal.event_id;
    const model = signal.model;
    const resId = signal.res_id;
    if (
      signal.kind !== contract.signalKind
      || typeof eventId !== 'number'
      || !Number.isInteger(eventId)
      || eventId <= 0
      || eventId > cursor
      || typeof model !== 'string'
      || !model.trim()
      || typeof resId !== 'number'
      || !Number.isInteger(resId)
      || resId <= 0
    ) {
      throw new Error(`协作实时信号 ${index} 与契约不一致`);
    }
    return {
      kind: contract.signalKind,
      eventId,
      model,
      resId,
    };
  });
  return {
    mode: contract.mode,
    cursor,
    hasMore: row.has_more,
    signals,
  };
}

export function collaborationPollCanRun(params: {
  contract: NativeCollaborationEventsContract | null;
  active: boolean;
  hidden: boolean;
}) {
  return Boolean(
    params.contract?.enabled === true
    && params.active
    && (!params.contract.pauseWhenHidden || !params.hidden),
  );
}

export function collaborationPollRefreshesTimeline(params: {
  response: CollaborationPollResponse;
  contract: NativeCollaborationEventsContract;
  model: string;
  recordId: number;
}) {
  if (!params.model || params.recordId <= 0) return false;
  return params.response.signals.some((signal) => (
    signal.kind === params.contract.signalKind
    && signal.model === params.model
    && signal.resId === params.recordId
  ));
}
