<template>
  <section id="enterprise-scenario-activation" class="scenario-activation-panel" data-semantic-component="ScenarioActivationPanel" :data-state="state">
    <header class="scenario-activation-panel__header">
      <div>
        <h3>{{ catalogPresentation?.title }}</h3>
        <p v-if="actor && targetScope" class="scenario-activation-panel__scope">
          操作者：{{ actor.name || actor.login }} · 目标公司：{{ targetScope.company_name || targetScope.company_id }}
          <span v-if="actor.platform_admin">· 平台管理员</span>
        </p>
        <p v-if="catalogPresentation" class="scenario-activation-panel__scope">{{ catalogPresentation.summary }}</p>
      </div>
      <ScButton size="small" variant="ghost" type="button" :disabled="busy" @click="refresh">刷新</ScButton>
    </header>
    <ScInlineState
      v-if="readback"
      state="success"
      :label="`已回读：${readback.readback.enabled ? '已启用' : '已停用'} · 公司 ${readback.readback.company_id} · ${readback.readback.source} · 未授予用户访问权限`"
    />
    <ScInlineState
      v-if="centerReadback"
      state="success"
      :label="`已启用 ${centerReadback.center_keys.length} 个业务中心、${centerReadback.enabled_scene_count} 个业务场景 · 公司 ${centerReadback.company_id} · 未授予用户访问权限`"
    />
    <ScInlineState v-if="state === 'loading'" state="loading" label="正在读取场景目录…" />
    <ScInlineState v-else-if="state === 'error'" state="error" :label="errorMessage" />
    <template v-else>
      <ScInlineState v-if="!rows.length || !businessCenters.length" state="empty" :label="catalogEmptyLabel" />
      <template v-else>
        <section class="scenario-activation-panel__centers" data-center-selector>
          <header class="scenario-activation-panel__section-head">
            <div>
              <h4>{{ centerActivation?.title }}</h4>
              <p>{{ centerActivation?.description }}</p>
            </div>
            <span class="scenario-activation-panel__selection-count">
              {{ centerActivation?.selection_label }}：{{ selectedCenters.length }}
              {{ centerActivation?.selection_count_label }}
            </span>
          </header>
          <ul class="scenario-activation-panel__tree">
            <li
              v-for="group in scenarioGroups"
              :key="group.center.key"
              class="scenario-activation-panel__node"
              :data-center-key="group.center.key"
              :data-center-status="group.center.status"
            >
              <div class="scenario-activation-panel__node-heading">
                <ScCheckbox
                  :checked="selectedCenterKeys.includes(group.center.key)"
                  :disabled="busy || !actor?.can_manage_enterprise_configuration || !group.center.enable_allowed"
                  :label="group.center.name"
                  @update:checked="toggleCenter(group.center.key)"
                />
                <span>{{ group.center.status_label }}</span>
              </div>
              <details
                v-if="group.scenarios.length"
                class="scenario-activation-panel__branch"
                :open="expandedCenters.has(group.center.key)"
                @toggle="rememberExpansion(expandedCenters, group.center.key, $event)"
              >
                <summary>{{ group.scenarios.length }} 个场景 · {{ group.center.enabled_scene_count }} 个生效</summary>
                <ul class="scenario-activation-panel__tree">
                  <li
                    v-for="row in group.scenarios"
                    :key="row.scene_key"
                    class="scenario-activation-panel__node"
                    :data-scenario-key="row.scene_key"
                  >
                    <div class="scenario-activation-panel__node-heading">
                      <strong>{{ row.name }}</strong>
                      <span>{{ row.status_label }}</span>
                      <ScButton
                        v-for="action in row.actions"
                        :key="action.key"
                        size="small"
                        variant="ghost"
                        type="button"
                        :disabled="busy || centerSelectionDirty"
                        @click="execute(row, action)"
                      >
                        {{ action.label }}
                      </ScButton>
                    </div>
                    <p v-if="row.enablement_blockers.length" class="scenario-activation-panel__blockers">
                      {{ row.product_qualification.label }} · {{ qualificationVersion(row) }}
                    </p>
                    <details
                      v-if="row.menus.length"
                      class="scenario-activation-panel__branch"
                      :open="expandedScenarios.has(row.scene_key)"
                      @toggle="rememberExpansion(expandedScenarios, row.scene_key, $event)"
                    >
                      <summary>{{ row.menus.length }} 个菜单</summary>
                      <ul class="scenario-activation-panel__tree">
                        <li
                          v-for="menu in row.menus"
                          :key="menu.menu_xmlid"
                          class="scenario-activation-panel__node-heading"
                          :data-scenario-menu-key="menu.menu_xmlid"
                        >
                          <span>{{ menu.label }}</span>
                          <span>{{ menu.status_label }}</span>
                          <ScButton
                            v-for="action in menu.actions"
                            :key="action.key"
                            size="small"
                            variant="ghost"
                            type="button"
                            :disabled="busy || centerSelectionDirty"
                            @click="execute(row, action, menu)"
                          >
                            {{ action.label }}
                          </ScButton>
                        </li>
                      </ul>
                    </details>
                  </li>
                </ul>
              </details>
            </li>
          </ul>
          <div v-if="actor?.can_manage_enterprise_configuration" class="scenario-activation-panel__center-actions">
            <ScButton
              variant="primary"
              type="button"
              :disabled="busy || !centerSelectionDirty"
              @click="applyCenters"
            >
              {{ centerActivation?.apply_label }}
            </ScButton>
          </div>
        </section>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, reactive } from 'vue';
import ScButton from '../design-system/ScButton.vue';
import ScCheckbox from '../design-system/ScCheckbox.vue';
import ScInlineState from '../design-system/ScInlineState.vue';
import {
  groupScenariosByCenter,
  useScenarioActivation,
  type BusinessScenario,
} from '../../composables/useScenarioActivation';

const {
  rows, businessCenters, centerActivation, selectedCenterKeys, catalogPresentation, catalogStatus,
  actor,
  targetScope,
  readback,
  centerReadback,
  state,
  errorMessage,
  busy,
  refresh,
  execute,
  toggleCenter,
  applyCenters,
} = useScenarioActivation();

const expandedCenters = reactive(new Set<string>());
const expandedScenarios = reactive(new Set<string>());

function rememberExpansion(branches: Set<string>, key: string, event: Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) branches.add(key);
  else branches.delete(key);
}

const selectedCenters = computed(() => businessCenters.value.filter(center => selectedCenterKeys.value.includes(center.key)));
const scenarioGroups = computed(() => groupScenariosByCenter(rows.value, businessCenters.value));
const centerSelectionDirty = computed(() => {
  const active = businessCenters.value.filter(center => center.configured_enabled);
  return active.length !== selectedCenterKeys.value.length
    || active.some(center => !selectedCenterKeys.value.includes(center.key));
});

const catalogEmptyLabel = computed(() => {
  if (!rows.value.length) {
    return catalogPresentation.value?.empty_label || '';
  }
  return catalogStatus.value === 'ready' ? '' : `目录状态：${catalogStatus.value}。`;
});

function qualificationVersion(row: BusinessScenario) {
  const evidence = row.product_qualification.evidence;
  if (typeof evidence.version === 'string' && evidence.version) return evidence.version;
  const products = Array.isArray(evidence.products) ? evidence.products : [];
  const standard = products.find((item) => item.product_key === 'construction.standard');
  return typeof standard?.version === 'string' && standard.version ? standard.version : '未返回';
}
</script>

<style scoped>
.scenario-activation-panel {
  margin-top: 20px;
  padding: 16px;
  border: 1px solid var(--sc-app-border);
  border-radius: 12px;
  background: var(--sc-app-panel);
  color: var(--sc-app-text-primary);
  scroll-margin-top: 20px;
}
.scenario-activation-panel__header, .scenario-activation-panel__row-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.scenario-activation-panel__header h3 { margin: 0; font-size: 16px; }
.scenario-activation-panel__scope { margin: 4px 0 0; color: var(--sc-app-text-secondary); font-size: 12px; }
.scenario-activation-panel__centers {
  margin-top: 16px;
  padding: 16px;
  border: 1px solid var(--sc-app-border);
  border-radius: 10px;
  background: var(--sc-app-subtle-bg);
}
.scenario-activation-panel__section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.scenario-activation-panel__section-head h4 { margin: 0; font-size: 15px; }
.scenario-activation-panel__section-head p {
  margin: 6px 0 0;
  color: var(--sc-app-text-secondary);
  font-size: 13px;
}
.scenario-activation-panel__selection-count {
  color: var(--sc-app-text-secondary);
  font-size: 12px;
  white-space: nowrap;
}
.scenario-activation-panel__tree {
  list-style: none;
  display: grid;
  gap: 8px;
  padding: 0;
  margin: 10px 0 0;
}
.scenario-activation-panel__node {
  padding: 10px 12px;
  border: 1px solid var(--sc-app-border);
  border-radius: 8px;
}
.scenario-activation-panel__node-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  min-height: 28px;
}
.scenario-activation-panel__node-heading > span:nth-child(2),
.scenario-activation-panel__branch > summary {
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}
.scenario-activation-panel__branch {
  margin: 6px 0 0 10px;
  padding-left: 12px;
  border-left: 1px solid var(--sc-app-border);
}
.scenario-activation-panel__branch > summary { cursor: pointer; }
.scenario-activation-panel__center-actions {
  margin-top: 14px;
}
.scenario-activation-panel__blockers {
  margin: 6px 0;
  color: var(--sc-app-danger-text);
  font-size: 12px;
}
</style>
