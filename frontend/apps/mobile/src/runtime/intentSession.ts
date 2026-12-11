export type MobileIntentSession = {
  endpoint: string;
  baseUrl: string;
  dbName: string;
  token: string;
};

type IntentIdentity = Pick<MobileIntentSession, 'endpoint' | 'token'>;

export function readMobileIntentSession(read: (key: string) => string): MobileIntentSession | null {
  const baseUrl = read('sc_mobile_base_url').trim().replace(/\/+$/, '');
  const dbName = read('sc_mobile_db').trim();
  const token = read('sc_mobile_token').trim();
  if (!baseUrl || !dbName || !token) return null;
  return { baseUrl, dbName, token, endpoint: `${baseUrl}/api/v1/intent?db=${encodeURIComponent(dbName)}` };
}

export function sameMobileIntentSession(left: IntentIdentity | null, right: IntentIdentity | null) {
  return Boolean(left && right && left.endpoint === right.endpoint && left.token === right.token);
}
