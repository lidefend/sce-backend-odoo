function resolveMobileClientType(): 'harmony_h5' | 'wx_mini' {
  // #ifdef MP-WEIXIN
  return 'wx_mini';
  // #endif
  // #ifndef MP-WEIXIN
  return 'harmony_h5';
  // #endif
}

export const MOBILE_CLIENT_TYPE = resolveMobileClientType();

export type MobileIntentSession = {
  endpoint: string;
  baseUrl: string;
  dbName: string;
  token: string;
};

type IntentIdentity = Pick<MobileIntentSession, 'endpoint' | 'dbName' | 'token'>;

let cachedTimeZone: { session: IntentIdentity; value: string } | null = null;

export function normalizeMobileServiceUrl(value: string): string {
  const baseUrl = value.trim().replace(/\/+$/, '');
  return /^https?:\/\/[^/?#\s]+(?:\/[^?#\s]*)?$/i.test(baseUrl) ? baseUrl : '';
}

export function mobileServiceUrlFromLocation(location?: { origin?: string; pathname?: string }): string {
  const namespace = location?.pathname?.match(/^\/(?:t\/[a-z0-9][a-z0-9-]*|platform-admin)(?=\/|$)/)?.[0];
  return namespace && location?.origin ? normalizeMobileServiceUrl(`${location.origin}${namespace}`) : '';
}

export function mobileIntentEndpoint(baseUrl: string): string {
  return `${baseUrl}/api/v1/intent`;
}

export function readMobileIntentSession(read: (key: string) => string): MobileIntentSession | null {
  const baseUrl = normalizeMobileServiceUrl(read('sc_mobile_base_url'));
  const dbName = read('sc_mobile_db').trim();
  const token = read('sc_mobile_token').trim();
  if (!baseUrl || !dbName || !token) return null;
  return { baseUrl, dbName, token, endpoint: mobileIntentEndpoint(baseUrl) };
}

export function sameMobileIntentSession(left: IntentIdentity | null, right: IntentIdentity | null): boolean {
  return Boolean(left && right && left.endpoint === right.endpoint && left.dbName === right.dbName && left.token === right.token);
}

export function rememberMobileSessionTimeZone(session: IntentIdentity | null, value: string): void {
  cachedTimeZone = session && value ? { session, value } : null;
}

export function readMobileSessionTimeZone(session: IntentIdentity | null): string {
  return cachedTimeZone && sameMobileIntentSession(session, cachedTimeZone.session) ? cachedTimeZone.value : '';
}
