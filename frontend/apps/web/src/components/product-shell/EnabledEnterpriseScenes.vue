<template>
  <section v-if="state !== 'ready' || actor?.can_manage_enterprise_configuration" class="enabled-enterprise-scenes" data-semantic-component="EnabledEnterpriseScenes">
    <ScDisclosure :title="state === 'ready' ? `企业已启用场景 · ${enabledRows.length} 项` : '企业已启用场景'">
      <div class="enabled-enterprise-scenes__content">
        <ScInlineState v-if="state === 'loading'" state="loading" label="正在读取企业已启用场景" />
        <template v-else-if="state === 'error'">
          <ScInlineState state="error" :label="errorMessage" />
          <ScButton type="button" size="small" variant="ghost" @click="refresh">重试</ScButton>
        </template>
        <template v-else>
          <div class="enabled-enterprise-scenes__actions">
            <ScButton type="button" size="small" variant="ghost" @click="emit('configure')">打开企业初始化</ScButton>
            <ScButton type="button" size="small" variant="ghost" @click="refresh">刷新场景</ScButton>
          </div>
          <ScInlineState v-if="!groups.length" state="empty" label="当前企业没有已启用的业务场景" />
          <ul v-else class="enabled-enterprise-scenes__centers">
            <li v-for="{ center, scenarios } in groups" :key="center.key">
              <ScDisclosure :title="`${center.name} · ${scenarios.length} 项`">
                <ul>
                  <li v-for="scenario in scenarios" :key="scenario.scene_key">{{ scenario.name }}</li>
                </ul>
              </ScDisclosure>
            </li>
          </ul>
        </template>
      </div>
    </ScDisclosure>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { groupScenariosByCenter, useScenarioActivation } from '../../composables/useScenarioActivation';
import ScButton from '../design-system/ScButton.vue';
import ScDisclosure from '../design-system/ScDisclosure.vue';
import ScInlineState from '../design-system/ScInlineState.vue';

const emit = defineEmits<{ (event: 'configure'): void }>();
const { rows, businessCenters, actor, catalogStatus, state, errorMessage, refresh } = useScenarioActivation();

const enabledRows = computed(() => actor.value?.can_manage_enterprise_configuration && catalogStatus.value === 'ready'
  ? rows.value.filter(row => row.tenant_enabled)
  : []);
const groups = computed(() => groupScenariosByCenter(enabledRows.value, businessCenters.value));
</script>

<style scoped>
.enabled-enterprise-scenes {
  font: var(--sc-font-body-small);
  border-bottom: 1px solid var(--sc-semantic-border-default);
  min-width: 0;
}

.enabled-enterprise-scenes__content {
  max-height: min(40vh, 22rem);
  overflow: auto;
}

.enabled-enterprise-scenes__actions {
  display: flex;
  flex-wrap: wrap;
}

.enabled-enterprise-scenes ul {
  margin: 0;
  list-style: none;
  padding: 0 var(--sc-space-sm);
}

.enabled-enterprise-scenes__centers li li {
  padding: var(--sc-space-xs) var(--sc-space-sm);
  overflow-wrap: anywhere;
}
</style>
