import { config } from '../config';
import { markCreateInitTiming } from '../app/performance/createInitTiming';
import { buildIdempotentIntentIdentity } from './intentRequestIdentity';
import { useSessionStore } from '../stores/session';
import { currentContextEpoch, currentContextSignal } from '../app/contextEpoch';
import { redirectForExpiredSession } from '../app/sessionExpiredRecovery';
import { logger } from '../utils/logger';
import { readConfigurationPreviewToken } from './configurationPreview';

type UnknownObject = Record<string, unknown>;

interface AppInitIntentPayload {
  intent?: string;
  params?: {
    root_xmlid?: string;
  };
}

interface AppInitDiagnosticResponse {
  nav?: unknown;
  meta?: unknown;
  user?: unknown;
}

export interface ApiRawResponse<T> {
  body: T;
  traceId: string;
  status: number;
  etag: string;
}

export class ApiError extends Error {
  status: number;
  traceId?: string;
  reasonCode?: string;
  hint?: string;
  kind?: string;
  errorCategory?: string;
  retryable?: boolean;
  suggestedAction?: string;
  details?: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    traceId?: string,
    options?: {
      reasonCode?: string;
      hint?: string;
      kind?: string;
      errorCategory?: string;
      retryable?: boolean;
      suggestedAction?: string;
      details?: Record<string, unknown>;
    },
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.traceId = traceId;
    this.reasonCode = options?.reasonCode;
    this.hint = options?.hint;
    this.kind = options?.kind;
    this.errorCategory = options?.errorCategory;
    this.retryable = options?.retryable;
    this.suggestedAction = options?.suggestedAction;
    this.details = options?.details;
  }
}

function generateTraceId() {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID();
  }
  return `trace_${Date.now()}_${Math.random().toString(16).slice(2)}`;
}

function extractTraceIdFromBody(body: unknown) {
  if (!body || typeof body !== 'object') {
    return undefined;
  }
  const raw = body as {
    meta?: { trace_id?: string; traceId?: string };
    trace_id?: string;
    traceId?: string;
  };
  return raw.meta?.trace_id || raw.meta?.traceId || raw.trace_id || raw.traceId;
}

function resolveTraceId(response: Response, body: unknown, fallback: string) {
  const headerTrace =
    response.headers.get('x-trace-id') ||
    response.headers.get('x-request-id') ||
    response.headers.get('x-odoo-trace-id');
  return headerTrace || extractTraceIdFromBody(body) || fallback;
}

function asObject(value: unknown): UnknownObject | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return null;
  }
  return value as UnknownObject;
}

function resolveApiPath(path: string) {
  // Batch C: the entry namespace is the only database authority. A client
  // database hint is rejected with 409 NS_DATABASE_HINT_CONFLICT, so never add one.
  return String(path || '').trim() || '/';
}

async function apiRequestRawUncoalesced<T>(path: string, options: RequestInit, headers: Headers) {
  const session = useSessionStore();
  const sessionDb = session.sessionDb;
  const sessionToken = session.token;
  const contextEpoch = currentContextEpoch();
  const contextSignal = currentContextSignal();
  const signal = options.signal && options.signal !== contextSignal
    ? AbortSignal.any([contextSignal, options.signal]) : contextSignal;
  const existingTrace = headers.get('x-trace-id');
  const traceId = existingTrace || generateTraceId();

  function assertCurrent(response?: Response) {
    const contextChanged = contextEpoch !== currentContextEpoch()
      || sessionDb !== session.sessionDb || sessionToken !== session.token;
    if (contextChanged || signal.aborted) {
      const resolvedTrace = response ? resolveTraceId(response, undefined, traceId) : traceId;
      throw new ApiError(contextChanged ? 'Request context changed' : 'Request cancelled', 0, resolvedTrace, {
        reasonCode: contextChanged ? 'REQUEST_CONTEXT_CHANGED' : 'REQUEST_CANCELLED',
        kind: 'cancelled',
        retryable: false,
      });
    }
  }

  headers.set('Content-Type', 'application/json');
  headers.set('x-trace-id', traceId);
  headers.set('x-tenant', config.tenant);

  const isIntentEndpoint = String(path || '').trim().startsWith('/api/v1/intent');
  let intentName = '';
  let traceCreateInitialization = false;
  if (isIntentEndpoint && options.body && typeof options.body === 'string') {
    try {
      const parsed = JSON.parse(options.body) as { intent?: string; params?: { create_initialization?: boolean } };
      intentName = String(parsed?.intent || '').trim();
      traceCreateInitialization = intentName === 'ui.contract.v2' && parsed?.params?.create_initialization === true;
    } catch {
      intentName = '';
    }
  }
  const isAnonymousIntent = intentName === 'login' || intentName === 'auth.login' || intentName === 'session.bootstrap' || intentName === 'sys.intents';
  // Batch C: never send a client database header. The entry namespace selects
  // the database; a client hint is a conflict (409 NS_DATABASE_HINT_CONFLICT).
  const bearerToken = isAnonymousIntent ? null : sessionToken;
  if (isAnonymousIntent) {
    headers.set('X-Anonymous-Intent', '1');
    headers.delete('Authorization');
  } else if (bearerToken) {
    headers.set('Authorization', `Bearer ${bearerToken}`);
  }

  const debugIntent =
    localStorage.getItem('DEBUG_INTENT') === '1' ||
    new URLSearchParams(window.location.search).get('debug') === '1';

  // A2: 网络级别校验 - 针对 system.init 请求
  const resolvedPath = resolveApiPath(path);

  let appInitPayload: AppInitIntentPayload | null = null;
  let isAppInitRequest = false;
  if (resolvedPath.startsWith('/api/v1/intent') && options.body && typeof options.body === 'string') {
    try {
      appInitPayload = JSON.parse(options.body) as AppInitIntentPayload;
      const initIntent = String(appInitPayload?.intent || '').trim();
      isAppInitRequest = initIntent === 'system.init' || initIntent === 'app.init';
    } catch {
      isAppInitRequest = false;
    }
  }

  if (isAppInitRequest && debugIntent && appInitPayload) {
    logger.debug('Request URL:', `${config.apiBaseUrl}${resolvedPath}`);
    logger.debug('Request Headers:');
    logger.debug('  Authorization:', headers.has('Authorization') ? '存在' : '不存在');
    logger.debug('  entryBasePath:', config.entryBasePath);
    logger.debug('Request Payload:');
    logger.debug('  intent:', appInitPayload.intent);
    logger.debug('  params.root_xmlid:', appInitPayload.params?.root_xmlid);
  }

  const requestedCreds = options.credentials;
  if (requestedCreds && requestedCreds !== 'omit' && import.meta.env.DEV) {
    logger.warn(`[SPA API] Forcing credentials=omit (requested: ${requestedCreds})`);
  }

  assertCurrent();
  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${resolvedPath}`, {
      ...options,
      headers,
      signal,
      // Portal shell authentication is token-based; do not send Odoo session cookies
      // to avoid cross-origin session/auth side effects.
      credentials: 'omit',
    });
  } catch (err) {
    assertCurrent();
    const message = err instanceof Error ? err.message : 'Network request failed';
    throw new ApiError(message, 0, traceId, {
      reasonCode: 'NETWORK_ERROR',
      hint: 'Check network connectivity and API service status.',
      kind: 'network',
    });
  }

  assertCurrent(response);
  // A2: 响应诊断 - 针对 system.init 请求
  if (isAppInitRequest && debugIntent) {
    const responseClone = response.clone();
    try {
      const responseBody = (await responseClone.json()) as AppInitDiagnosticResponse;
      logger.debug('Response Status:', response.status);
      logger.debug('Response Headers:');
      logger.debug('  Content-Type:', response.headers.get('Content-Type'));
      logger.debug('Response Body (精简):');

      // 提取关键信息
      const navList = Array.isArray(responseBody.nav) ? responseBody.nav : null;
      const diagnosticSnapshot = {
        nav: {
          root_xmlid: asObject(responseBody.nav)?.root_xmlid || 'N/A',
          items_count: navList ? navList.length : 'N/A',
          first_8_items: navList
            ? navList.slice(0, 8).map((item, index: number) => {
                const node = asObject(item);
                return {
                  index,
                  name: node?.name ?? 'N/A',
                  xmlid: node?.xmlid ?? 'N/A',
                  id: node?.id ?? 'N/A',
                };
              })
            : 'N/A',
        },
        meta: responseBody.meta || 'N/A',
        user: (() => {
          const user = asObject(responseBody.user);
          return user ? { id: user.id, name: user.name } : 'N/A';
        })(),
      };
      logger.debug(JSON.stringify(diagnosticSnapshot, null, 2));
    } catch (error) {
      logger.warn('[A2] 无法解析响应:', error);
    }
    assertCurrent(response);
  }

  if (response.status === 401 && bearerToken) {
    session.clearSession();
    redirectForExpiredSession();
    throw new ApiError('unauthorized', 401, traceId, {
      reasonCode: 'AUTH_401',
      hint: 'Login session expired. Please sign in again.',
      kind: 'auth',
    });
  }

  if (response.status === 304) {
    if (headers.has('if-none-match')) {
      return {
        body: undefined as T,
        traceId: resolveTraceId(response, undefined, traceId),
        status: 304,
        etag: response.headers.get('etag') || '',
      };
    }
    throw new ApiError('unexpected 304 without a conditional request', 304, traceId, {
      reasonCode: 'UNCONDITIONAL_304',
      kind: 'contract',
      retryable: false,
    });
  }

  if (!response.ok) {
    let message = `request failed: ${response.status}`;
    let traceIdFromBody: string | undefined;
    let body: unknown;
    let reasonCode: string | undefined;
    let hint: string | undefined;
    let kind: string | undefined;
    let errorCategory: string | undefined;
    let retryable: boolean | undefined;
    let suggestedAction: string | undefined;
    let details: Record<string, unknown> | undefined;
    try {
      const jsonProbe = response.clone();
      body = await jsonProbe.json();
      const payload = body as {
        error?: {
          message?: string;
          code?: string;
          reason_code?: string;
          hint?: string;
          kind?: string;
          error_category?: string;
          retryable?: boolean;
          suggested_action?: string;
          details?: Record<string, unknown>;
        };
        message?: string;
        code?: string;
        reason_code?: string;
        hint?: string;
        kind?: string;
        error_category?: string;
        retryable?: boolean;
        suggested_action?: string;
        details?: Record<string, unknown>;
      };
      message = payload?.error?.message || payload?.message || message;
      reasonCode = payload?.error?.reason_code || payload?.reason_code || payload?.error?.code || payload?.code;
      hint = payload?.error?.hint || payload?.hint;
      kind = payload?.error?.kind || payload?.kind;
      errorCategory = payload?.error?.error_category || payload?.error_category;
      retryable =
        typeof payload?.error?.retryable === 'boolean'
          ? payload.error.retryable
          : typeof payload?.retryable === 'boolean'
          ? payload.retryable
          : undefined;
      suggestedAction = payload?.error?.suggested_action || payload?.suggested_action;
      details = payload?.error?.details || payload?.details;
      traceIdFromBody = extractTraceIdFromBody(body);
    } catch {
      assertCurrent(response);
      const text = await response.text().finally(() => assertCurrent(response));
      if (text) {
        message = text;
      }
    }
    assertCurrent(response);
    const resolvedTrace = resolveTraceId(response, body, traceId);
    throw new ApiError(message, response.status, traceIdFromBody || resolvedTrace, {
      reasonCode,
      hint,
      kind: kind || 'http',
      errorCategory,
      retryable,
      suggestedAction,
      details,
    });
  }

  if (response.status === 204) {
    return {
      body: undefined as T,
      traceId,
      status: 204,
      etag: response.headers.get('etag') || '',
    };
  }

  const body = (await response.json().finally(() => assertCurrent(response))) as T;
  const resolvedTrace = resolveTraceId(response, body, traceId);
  if (traceCreateInitialization) markCreateInitTiming('jsonParsed', resolvedTrace);
  return {
    body,
    traceId: resolvedTrace,
    status: response.status,
    etag: response.headers.get('etag') || '',
  };
}

const idempotentRequests = new Map<string, Promise<ApiRawResponse<unknown>>>();

function idempotentIntentKey(path: string, options: RequestInit, headers: Headers): string {
  if (!String(path || '').startsWith('/api/v1/intent') || options.method !== 'POST' || typeof options.body !== 'string') return '';
  try {
    const payload = JSON.parse(options.body) as {
      intent?: string;
      params?: Record<string, unknown>;
      context?: unknown;
    };
    const intent = String(payload.intent || '').trim();
    const op = String(payload.params?.op || '').trim();
    // An initialized create response carries a unique draft's dynamic facts.
    const idempotent = (intent === 'ui.contract.v2' && payload.params?.create_initialization !== true)
      || intent === 'user.view.preference.get'
      || intent === 'chatter.timeline'
      || (intent === 'api.data' && ['read', 'list', 'search'].includes(op));
    if (!idempotent) return '';
    const session = useSessionStore();
    // Trace IDs describe a call, while the remaining headers can select its representation.
    const resultHeaders = [...headers.entries()].filter(([name]) => name !== 'x-trace-id');
    return JSON.stringify([
      path, session.sessionDb, session.token, currentContextEpoch(), buildIdempotentIntentIdentity(payload),
      resultHeaders, options.cache, options.mode, options.redirect, options.integrity,
    ]);
  } catch {
    return '';
  }
}

export async function apiRequestRaw<T>(path: string, options: RequestInit = {}) {
  const requestHeaders = new Headers(options.headers ?? {});
  const previewToken = readConfigurationPreviewToken();
  if (previewToken) requestHeaders.set('X-Configuration-Preview', previewToken);
  if (options.signal || requestHeaders.has('if-none-match')) {
    return apiRequestRawUncoalesced<T>(path, options, requestHeaders);
  }
  const key = idempotentIntentKey(path, options, requestHeaders);
  if (!key) return apiRequestRawUncoalesced<T>(path, options, requestHeaders);
  const existing = idempotentRequests.get(key);
  if (existing) return existing as Promise<ApiRawResponse<T>>;
  const request = apiRequestRawUncoalesced<T>(path, options, requestHeaders);
  idempotentRequests.set(key, request as Promise<ApiRawResponse<unknown>>);
  try {
    return await request;
  } finally {
    // Coalesce only truly concurrent reads. A resolved response must never act
    // as a business-data TTL cache because mutations require an immediate
    // authoritative reread of state and monetary facts.
    if (idempotentRequests.get(key) === request) idempotentRequests.delete(key);
  }
}

export async function apiRequest<T>(path: string, options: RequestInit = {}) {
  const response = await apiRequestRaw<T>(path, options);
  return response.body as T;
}
