import { apiRequestRaw, ApiError } from './client';
import type { IntentEnvelope } from '@sc/schema';
import { useSessionStore } from '../stores/session';
import { parseIntentEnvelope, type IntentEnvelopeError } from './envelope';
import { logger } from '../utils/logger';
import { CONTRACT_V2_CLIENT_CAPABILITIES } from '../app/contracts/v2/clientCapabilities';

export interface IntentPayload {
  intent: string;
  params?: unknown;
  context?: Record<string, unknown>;
  meta?: Record<string, unknown>;
  silentErrors?: boolean;
}

export interface IntentRawResult<T> {
  data: T;
  meta: Record<string, unknown>;
  traceId: string;
  ok: boolean;
  error?: IntentEnvelopeError;
  hasEnvelope: boolean;
  rawBody?: unknown;
  status?: number;
  etag?: string;
  notModified?: boolean;
}

export interface IntentRequestOptions {
  headers?: Record<string, string>;
}

const STARTUP_CHAIN_ALLOWED_INTENTS = new Set([
  'login',
  'auth.login',
  'auth.logout',
  'system.init',
  'app.init',
  'session.bootstrap',
  'sys.intents',
  'scene.health',
]);

function canBypassStartupChain(payload: IntentPayload): boolean {
  const meta = payload.meta;
  if (!meta || typeof meta !== 'object') return false;
  return Boolean((meta as Record<string, unknown>).startup_chain_bypass === true);
}

function enforceStartupChainOrThrow(session: ReturnType<typeof useSessionStore>, payload: IntentPayload): void {
  const intent = String(payload.intent || '').trim();
  if (!intent) return;
  if (!session.token) return;
  if (session.initStatus === 'ready') return;
  if (STARTUP_CHAIN_ALLOWED_INTENTS.has(intent)) return;
  if (canBypassStartupChain(payload)) return;
  throw new ApiError('startup chain required: run system.init before other intents', 409, undefined, {
    reasonCode: 'STARTUP_CHAIN_REQUIRED',
    hint: 'Allowed before init: login/auth.login/auth.logout/session.bootstrap/system.init/scene.health',
    kind: 'contract',
  });
}

function buildHeaders(intent: string, traceId: string, extraHeaders: Record<string, string> = {}) {
  const headers: Record<string, string> = {
    'X-Trace-Id': traceId,
  };
  if (intent === 'login' || intent === 'auth.login') {
    headers['X-Anonymous-Intent'] = 'true';
  }
  return { ...headers, ...extraHeaders };
}

function withCurrentRecordContext(session: ReturnType<typeof useSessionStore>, payload: IntentPayload): IntentPayload {
  const intent = String(payload.intent || '').trim();
  const skip = new Set(['login', 'auth.login', 'auth.logout', 'session.bootstrap', 'sys.intents', 'record.context.search']);
  const supplied = session.recordContext?.request_context;
  const requestContext = supplied && typeof supplied === 'object' && !Array.isArray(supplied)
    ? { ...supplied }
    : {};
  if (!Object.keys(requestContext).length || skip.has(intent)) return payload;
  const params = (payload.params && typeof payload.params === 'object' && !Array.isArray(payload.params))
    ? { ...(payload.params as Record<string, unknown>) }
    : payload.params;
  const context = {
    ...requestContext,
    ...(payload.context || {}),
  };
  if (params && typeof params === 'object' && !Array.isArray(params)) {
    const paramsRecord = params as Record<string, unknown>;
    const explicitContext = (paramsRecord.context && typeof paramsRecord.context === 'object' && !Array.isArray(paramsRecord.context))
      ? paramsRecord.context as Record<string, unknown>
      : {};
    paramsRecord.context = {
      ...requestContext,
      ...explicitContext,
    };
  }
  return {
    ...payload,
    context,
    params,
  };
}

const CONTRACT_NEGOTIATION_INTENTS = new Set([
  'system.init',
  'ui.contract',
  'ui.contract.v2',
  'load_contract',
]);

function withClientContractNegotiation(payload: IntentPayload): IntentPayload {
  const intent = String(payload.intent || '').trim();
  if (!CONTRACT_NEGOTIATION_INTENTS.has(intent) && !intent.endsWith('.enter')) return payload;
  const params = payload.params && typeof payload.params === 'object' && !Array.isArray(payload.params)
    ? { ...(payload.params as Record<string, unknown>) }
    : {};
  params.client_type = params.client_type ?? params.clientType ?? 'web_pc';
  params.accepted_contract_versions = params.accepted_contract_versions
    ?? params.acceptedContractVersions
    ?? ['2.7.x'];
  params.client_contract_capabilities = params.client_contract_capabilities
    ?? params.clientContractCapabilities
    ?? [...CONTRACT_V2_CLIENT_CAPABILITIES];
  return { ...payload, params };
}

function generateTraceId() {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID();
  }
  return `trace_${Date.now()}_${Math.random().toString(16).slice(2)}`;
}

function resolveEnvelopeTraceId(meta: Record<string, unknown>, fallback: string): string {
  const trace = meta.trace_id;
  if (typeof trace === 'string' && trace.trim()) return trace.trim();
  const traceAlias = meta.traceId;
  if (typeof traceAlias === 'string' && traceAlias.trim()) return traceAlias.trim();
  return fallback;
}

function throwEnvelopeError(
  payload: IntentPayload,
  traceId: string,
  parsedError?: IntentEnvelopeError,
): never {
  const message = parsedError?.message || `intent failed: ${payload.intent}`;
  const reasonCode = parsedError?.reason_code || String(parsedError?.code || '') || 'INTENT_FAILED';
  const hint = parsedError?.hint;
  const kind = parsedError?.kind || parsedError?.error_category || 'contract';
  const parsedStatus = Number(parsedError?.code);
  const status = Number.isInteger(parsedStatus) && parsedStatus >= 400 && parsedStatus <= 599
    ? parsedStatus
    : 400;
  throw new ApiError(message, status, parsedError?.trace_id || traceId, {
    reasonCode,
    hint,
    kind,
    errorCategory: parsedError?.error_category,
    retryable: parsedError?.retryable,
    suggestedAction: parsedError?.suggested_action,
    details: parsedError?.details,
  });
}

export async function intentRequest<T>(payload: IntentPayload, options: { signal?: AbortSignal } = {}) {
  const traceId = generateTraceId();
  const session = useSessionStore();
  const effectivePayload = withClientContractNegotiation(withCurrentRecordContext(session, payload));
  const startedAt = Date.now();
  enforceStartupChainOrThrow(session, effectivePayload);
  try {
    const response = await apiRequestRaw<IntentEnvelope<T>>('/api/v1/intent', {
      method: 'POST',
      headers: buildHeaders(effectivePayload.intent, traceId),
      body: JSON.stringify(effectivePayload),
      signal: options.signal,
    });
    const resolvedTrace = response.traceId || traceId;
    session.recordIntentTrace({
      traceId: resolvedTrace,
      intent: effectivePayload.intent,
      latencyMs: Date.now() - startedAt,
      writeMode: effectivePayload.intent.includes('write') || effectivePayload.intent.includes('create') ? 'write' : 'read',
    });

    const parsed = parseIntentEnvelope<T>(response.body);
    const envelopeTrace = resolveEnvelopeTraceId(parsed.meta, resolvedTrace);
    if (!parsed.ok) {
      throwEnvelopeError(effectivePayload, envelopeTrace, parsed.error);
    }
    // eslint-disable-next-line no-console
    logger.info(`[trace] intent=${effectivePayload.intent} status=ok trace=${envelopeTrace}`);
    return parsed.data;
  } catch (err) {
    if (err instanceof ApiError && err.kind === 'cancelled') throw err;
    const errorTrace = err instanceof ApiError ? err.traceId || traceId : traceId;
    session.recordIntentTrace({
      traceId: errorTrace,
      intent: effectivePayload.intent,
      latencyMs: Date.now() - startedAt,
      writeMode: effectivePayload.intent.includes('write') || effectivePayload.intent.includes('create') ? 'write' : 'read',
    });
    // eslint-disable-next-line no-console
    if (!effectivePayload.silentErrors) {
      // eslint-disable-next-line no-console
      logger.warn(`[trace] intent=${effectivePayload.intent} status=error trace=${errorTrace}`);
    }
    throw err;
  }
}

export async function intentRequestRaw<T>(
  payload: IntentPayload,
  options: IntentRequestOptions = {},
) {
  const traceId = generateTraceId();
  const session = useSessionStore();
  const effectivePayload = withClientContractNegotiation(withCurrentRecordContext(session, payload));
  const startedAt = Date.now();
  enforceStartupChainOrThrow(session, effectivePayload);
  const response = await apiRequestRaw<IntentEnvelope<T>>('/api/v1/intent', {
    method: 'POST',
    headers: buildHeaders(effectivePayload.intent, traceId, options.headers),
    body: JSON.stringify(effectivePayload),
  });
  const resolvedTrace = response.traceId || traceId;
  session.recordIntentTrace({
    traceId: resolvedTrace,
    intent: effectivePayload.intent,
    latencyMs: Date.now() - startedAt,
    writeMode: effectivePayload.intent.includes('write') || effectivePayload.intent.includes('create') ? 'write' : 'read',
  });

  if (response.status === 304) {
    return {
      data: undefined as T,
      meta: {},
      traceId: resolvedTrace,
      ok: true,
      hasEnvelope: false,
      status: 304,
      etag: response.etag,
      notModified: true,
    } satisfies IntentRawResult<T>;
  }

  const parsed = parseIntentEnvelope<T>(response.body);
  const envelopeTrace = resolveEnvelopeTraceId(parsed.meta, resolvedTrace);
  if (!parsed.ok) {
    throwEnvelopeError(effectivePayload, envelopeTrace, parsed.error);
  }
  const result: IntentRawResult<T> = {
    data: parsed.data,
    meta: parsed.meta,
    traceId: resolvedTrace,
    ok: true,
    error: parsed.error,
    hasEnvelope: parsed.hasEnvelope,
    rawBody: response.body,
    status: response.status,
    etag: response.etag || String(parsed.meta.etag || ''),
  };
  return result;
}
