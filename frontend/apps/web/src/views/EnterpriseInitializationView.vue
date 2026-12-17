<template>
  <main class="enterprise-initialization-view">
    <ScCard appearance="main-surface">
      <p v-if="actionError" class="enterprise-initialization-view__error" role="alert">
        {{ actionError }}
      </p>
      <EnterpriseReadinessPanel @open-action="openAction" />
    </ScCard>
  </main>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import ScCard from '../components/design-system/ScCard.vue';
import EnterpriseReadinessPanel from '../components/scene/EnterpriseReadinessPanel.vue';
import type { EnterpriseInitializationAction } from '../composables/useEnterpriseReadiness';
import { findAuthorizedActionByXmlid } from '../app/routeAuthority';
import { openAction as openAuthorizedAction } from '../services/action_service';
import { useSessionStore } from '../stores/session';

const router = useRouter();
const session = useSessionStore();
const actionError = ref('');

function openAction(action: EnterpriseInitializationAction) {
  actionError.value = '';
  const companyId = Number(
    session.recordContext?.company_id
    ?? session.recordContext?.selected?.company_id
    ?? 0,
  ) || null;
  const authority = findAuthorizedActionByXmlid(
    session.routeAuthority,
    action.target.action_xmlid,
    companyId,
  );
  if (!authority) {
    actionError.value = '当前角色无权打开该配置入口，或导航契约已变化，请刷新后重试。';
    return;
  }
  openAuthorizedAction(router, authority as never, authority.menu_id);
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
