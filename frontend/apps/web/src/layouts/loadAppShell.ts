let pending: ReturnType<typeof importAppShell> | undefined;

function importAppShell() {
  return import('./AppShell.vue').then(({ default: component }) => component);
}

export function loadAppShell() {
  pending ??= importAppShell().catch((error: unknown) => {
    pending = undefined;
    throw error;
  });
  return pending;
}
