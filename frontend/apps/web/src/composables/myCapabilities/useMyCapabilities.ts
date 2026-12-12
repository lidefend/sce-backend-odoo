import { computed, onScopeDispose, ref, watch } from 'vue';
import type { UserCapabilityItem } from '../../api/productCapabilityCatalog';
import {
  isProductCapabilityCatalogGap,
  projectUserCapabilities,
} from '../../app/productCapabilityCatalogProjection';
import { currentContextEpoch, isCurrentContextEpoch } from '../../app/contextEpoch';
import { buildEntryTargetRouteTarget } from '../../app/routeQuery';
import { useSessionStore } from '../../stores/session';

type CapabilityLink = UserCapabilityItem & {
  target: ReturnType<typeof buildEntryTargetRouteTarget>;
};

export function useMyCapabilities() {
  const session = useSessionStore();
  const loading = ref(false);
  const error = ref('');
  const gap = ref('');
  const emptyMessage = ref('');
  const capabilities = ref<CapabilityLink[]>([]);
  let requestSequence = 0;

  const groups = computed(() => {
    const byCenter = new Map<string, { key: string; label: string; items: CapabilityLink[] }>();
    for (const row of capabilities.value) {
      const center = byCenter.get(row.entry_key) || { key: row.entry_key, label: row.entry, items: [] };
      center.items.push(row);
      byCenter.set(row.entry_key, center);
    }
    return Array.from(byCenter.values());
  });

  async function load() {
    const sequence = ++requestSequence;
    const epoch = currentContextEpoch();
    const current = () => sequence === requestSequence && isCurrentContextEpoch(epoch);
    capabilities.value = [];
    emptyMessage.value = '';
    error.value = '';
    gap.value = '';
    loading.value = Boolean(session.token) && session.initStatus !== 'error';
    if (session.initStatus === 'error') error.value = '无法读取当前公司的场景入口。';
    if (!session.token || session.initStatus !== 'ready') return;
    try {
      const result = await session.loadProductCapabilityCatalog(true);
      if (!current() || !result) return;
      const surface = projectUserCapabilities(result);
      capabilities.value = surface.items.map(row => ({
        ...row,
        target: buildEntryTargetRouteTarget(row.entry_target),
      }));
      emptyMessage.value = surface.empty_message;
    } catch (err) {
      if (!current()) return;
      if (isProductCapabilityCatalogGap(err)) {
        gap.value = String(err.message || '');
      } else {
        error.value = '能力清单暂时无法加载，请稍后重试。';
      }
    } finally {
      if (current()) loading.value = false;
    }
  }

  watch([() => session.token, () => session.initStatus, () => session.scenarioSurface], load, {
    immediate: true,
  });

  onScopeDispose(() => { requestSequence += 1; });

  return { loading, error, gap, capabilities, emptyMessage, groups, load };
}
