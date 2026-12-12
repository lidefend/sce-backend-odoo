import { resolvePageContractRenderKind } from './pageEntry';

export const pageRendererLoaders = {
  collection: () => import('../../../views/ActionView.vue').then(module => module.default),
  form: () => import('../../../pages/ContractFormPage.vue').then(module => module.default),
};

export function warmPageRenderer(viewType: string | undefined): void {
  const kind = resolvePageContractRenderKind(viewType);
  if (kind) void pageRendererLoaders[kind]().catch(() => {});
}
