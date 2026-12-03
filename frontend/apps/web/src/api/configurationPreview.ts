/**
 * Configuration preview identity is shared by request transport and cache
 * admission. A preview token in the URL is just as authoritative as an
 * explicitly passed token: both must bypass local contract reuse.
 */
export function readConfigurationPreviewToken(
  search: string = typeof window !== 'undefined' ? window.location.search : '',
): string {
  return String(new URLSearchParams(search).get('preview_token') || '').trim();
}

export function hasConfigurationPreviewContext(
  explicitToken?: string | null,
  search?: string,
): boolean {
  return Boolean(String(explicitToken || '').trim() || readConfigurationPreviewToken(search));
}
