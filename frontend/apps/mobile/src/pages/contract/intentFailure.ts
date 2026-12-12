import { asDict } from './primaryRecordSource';

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : typeof value === 'number' ? String(value) : '';
}

function numericStatus(value: unknown): number | undefined {
  const status = Number(text(value));
  return status >= 400 && status <= 599 && Number.isInteger(status) ? status : undefined;
}

const sessionReasons = new Set(['AUTH_REQUIRED', 'SESSION_EXPIRED', 'TOKEN_EXPIRED']);
const permissionReasons = new Set(['ACCESS_DENIED', 'FORBIDDEN', 'PERMISSION_DENIED', 'FEATURE_DISABLED']);
const transientStatuses = new Set([408, 429]);

export function readMobileIntentResponse(status: number, raw: unknown, headers?: unknown) {
  const body = asDict(raw);
  if (status >= 200 && status < 300 && body.ok !== false) return body;

  const nested = asDict(body.error);
  const error = Object.keys(nested).length || body.ok !== false ? nested : body;
  const responseStatus = numericStatus(status) ?? numericStatus(error.code) ?? numericStatus(body.code);
  const declaredCode = text(error.code || (body.ok === false ? body.code : undefined));
  const reason = text(error.reason_code || error.reasonCode || body.reason_code || body.reasonCode) || declaredCode;
  const responseHeader = Object.entries(asDict(headers)).find(([key]) => key.toLowerCase() === 'x-trace-id')?.[1];
  const trace = text(error.trace_id || error.traceId || asDict(body.meta).trace_id || body.trace_id || responseHeader);
  const message = text(error.message || body.message || (typeof body.error === 'string' ? body.error : ''));
  throw Object.assign(new Error(message), {
    code: responseStatus ?? declaredCode,
    status: responseStatus,
    reason_code: reason,
    declaredCode,
    trace_id: trace,
    details: error.details ?? body.details,
    retryable: typeof error.retryable === 'boolean' ? error.retryable : undefined,
    transportFailure: status === 0,
  });
}

export function mobileIntentTransportFailure() {
  return Object.assign(new Error(), { transportFailure: true });
}

export function isMobileIntentSessionFailure(err: unknown): boolean {
  const error = asDict(err);
  return error.status === 401 || sessionReasons.has(text(error.declaredCode)) || sessionReasons.has(text(error.reason_code));
}

function isPermissionFailure(error: Record<string, unknown>) {
  return error.status === 403 || permissionReasons.has(text(error.declaredCode)) || permissionReasons.has(text(error.reason_code));
}

export function normalizeMobileIntentError(err: unknown, fallback = '契约读取失败', actionMessage?: string) {
  const error = asDict(err);
  const declaredMessage = actionMessage || (err instanceof Error ? err.message.trim() : '');
  let message = declaredMessage || fallback;
  if (isMobileIntentSessionFailure(error)) message = '登录已失效，请重新登录';
  else if (!declaredMessage) {
    if (isPermissionFailure(error)) message = '当前账号无权执行此操作';
    else if (error.transportFailure) message = '网络连接异常，请检查网络后重试';
    else if (error.status === 408) message = '请求超时，请稍后重试';
    else if (error.status === 429) message = '请求过于频繁，请稍后重试';
    else if (typeof error.status === 'number' && error.status >= 500) message = '服务暂时不可用，请稍后重试';
  }
  const detail = [text(error.reason_code || error.code), text(error.trace_id)].filter(Boolean).join(' · ');
  return detail ? `${message}（${detail}）` : message;
}

export function shouldRetryMobileIntentError(err: unknown): boolean {
  const error = asDict(err);
  if (error.retryable === false || isMobileIntentSessionFailure(error) || isPermissionFailure(error)) return false;
  const status = typeof error.status === 'number' ? error.status : 0;
  return error.transportFailure === true || transientStatuses.has(status) || status >= 500;
}
