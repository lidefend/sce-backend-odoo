export const PUBLIC_AUTH_PATHS = Object.freeze({
  login: '/login',
  platformAdminLogin: '/platform-admin/login',
  accountActivation: '/activate-account',
  passwordRecovery: '/password-recovery',
});

const entryPaths = new Set<string>(Object.values(PUBLIC_AUTH_PATHS));

export function isPublicAuthPath(pathname: string): boolean {
  return entryPaths.has(pathname.replace(/\/+$/, '') || '/');
}
