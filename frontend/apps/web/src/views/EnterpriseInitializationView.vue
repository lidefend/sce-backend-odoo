<template>
  <main class="enterprise-initialization-view">
    <ScCard appearance="main-surface">
      <p v-if="actionError" class="enterprise-initialization-view__error" role="alert">
        {{ actionError }}
      </p>
      <ScenarioActivationPanel v-if="showBusinessScope" />
      <EnterpriseReadinessPanel
        v-else
        @open-action="openAction"
        @start="startUsingSystem"
      />
    </ScCard>
  </main>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import ScCard from '../components/design-system/ScCard.vue';
import EnterpriseReadinessPanel from '../components/scene/EnterpriseReadinessPanel.vue';
import ScenarioActivationPanel from '../components/scene/ScenarioActivationPanel.vue';
import type { EnterpriseInitializationAction } from '../composables/useEnterpriseReadiness';
import { findAuthorizedActionByXmlid } from '../app/routeAuthority';
import { openAction as openAuthorizedAction } from '../services/action_service';
import { useSessionStore } from '../stores/session';

const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const actionError = ref('');
const showBusinessScope = computed(
  () => route.name === 'enterprise-initialization-business-scope',
);

function openAction(action: EnterpriseInitializationAction) {
  actionError.value = '';
  const companyId = Number(
    session.recordContext?.company_id
    ?? session.recordContext?.selected?.company_id
    ?? 0,
  ) || null;
  if (action.target.entry_target && action.target.action_id) {
    openAuthorizedAction(router, {
      action_id: action.target.action_id,
      action_xmlid: action.target.action_xmlid,
      model: action.target.model || '',
      view_modes: action.target.view_modes || [],
      scene_key: action.target.scene_key || action.target.entry_target.scene_key,
      entry_target: action.target.entry_target,
      name: action.label,
    } as never, 0);
    return;
  }
  const authority = findAuthorizedActionByXmlid(
    session.routeAuthority,
    action.target.action_xmlid,
    companyId,
  );
  if (authority) {
    openAuthorizedAction(router, authority as never, authority.menu_id);
    return;
  }
  // The on-demand diagnosis is the authorization owner for native form
  // buttons. Many configuration actions have no standalone menu, so they are
  // intentionally absent from the sidebar route-authority table.
  actionError.value = '当前角色无权打开该配置入口，或导航契约已变化，请刷新后重试。';
}

function startUsingSystem() {
  actionError.value = '';
  void router.push('/');
}
</script>

<style scoped>
.enterprise-initialization-view {
  width: min(1200px, 100%);
  margin: 0 auto;
  padding: 20px;
}
.enterprise-initialization-view__error {
  margin: 0 0 12px;
  color: var(--sc-app-danger-text);
}
</style>
