<template>
  <ScInlineState v-if="canRead && catalog.state.value === 'loading'" state="loading" label="正在读取企业业务场景" />
  <ScInlineState
    v-else-if="catalogUnavailable"
    state="error"
    :label="catalog.state.value === 'error' ? '企业业务场景读取失败' : '企业业务场景暂不可用'"
  >
    <template #actions>
      <ScButton variant="ghost" size="small" type="button" @click="catalog.refresh">重试</ScButton>
    </template>
  </ScInlineState>
  <slot :menu-search-nodes="menuSearchNodes" :has-navigation="nodes.length > 0" />
</template>

<script setup lang="ts">
import { computed } from 'vue';
import type { CanonicalNavigationNode } from '@sc/schema';
import { filterCanonicalNavigationByText } from '../../app/canonicalNavigation';
import { addEnterpriseScenesToBusinessSidebar } from '../../app/enterpriseScenarioNavigation';
import { groupScenariosByCenter, useScenarioActivation } from '../../composables/useScenarioActivation';
import ScButton from '../design-system/ScButton.vue';
import ScInlineState from '../design-system/ScInlineState.vue';

const props = defineProps<{
  canRead: boolean;
  navigation: CanonicalNavigationNode[];
  search: string;
}>();

const catalog = useScenarioActivation(() => props.canRead);
const catalogUnavailable = computed(() => props.canRead && (catalog.state.value === 'error'
  || (catalog.actor.value?.can_manage_enterprise_configuration && catalog.catalogStatus.value === 'blocked')));
const nodes = computed(() => {
  if (!props.canRead || catalog.state.value !== 'ready' || catalog.catalogStatus.value !== 'ready'
    || !catalog.actor.value?.can_manage_enterprise_configuration) return props.navigation;
  // Configured scenes remain visible to the administrator even when every
  // placement is ineffective; the presentation marks them as disabled and
  // never manufactures an authorized menu route.
  const enabled = catalog.rows.value.filter(row => row.configured_enabled);
  return addEnterpriseScenesToBusinessSidebar(props.navigation, groupScenariosByCenter(enabled, catalog.businessCenters.value));
});
const menuSearchNodes = computed(() => filterCanonicalNavigationByText(nodes.value, props.search));
</script>
