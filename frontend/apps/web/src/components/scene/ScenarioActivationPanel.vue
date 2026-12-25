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
        <p v-if="targetScope?.target_role_scope?.meaning" class="scenario-activation-panel__scope">
          {{ targetScope.target_role_scope.meaning }}
        </p>
      </div>
      <ScButton size="small" variant="ghost" type="button" :disabled="busy" @click="refresh">刷新</ScButton>
    </header>
    <ScInlineState
      v-if="errorMessage && state !== 'error'"
      state="error"
      :label="errorMessage"
    />
    <ScInlineState
      v-if="actor && !actor.can_manage_enterprise_configuration && actor.read_only_notice"
      state="info"
      :label="actor.read_only_notice"
    />
    <ScInlineState
      v-if="readback && !readback.catalog_readback"
      state="success"
      :label="`已回读：本企业${readback.readback.enabled ? '已启用' : '已停用'} · 公司 ${readback.readback.company_id} · ${readback.readback.source} · 本次操作不改变用户授权`"
    />
    <ScInlineState
      v-else-if="readback?.catalog_readback?.effective_enabled"
      state="success"
      :label="`已回读：本企业已启用该业务${readback.catalog_readback.menu_xmlid ? '菜单' : '场景'} · 公司 ${readback.readback.company_id} · ${readback.readback.source} · 本次操作不改变用户授权`"
    />
    <ScInlineState
      v-else-if="readback && !readback.readback.target_state"
      state="success"
      :label="`已回读：本企业已停用该业务${readback.catalog_readback?.menu_xmlid ? '菜单' : '场景'} · 公司 ${readback.readback.company_id} · ${readback.readback.source} · 本次操作不改变用户授权`"
    />
    <ScInlineState
      v-else-if="readback"
      state="info"
      :label="`已保存启用，但尚未生效：${
        (readback.catalog_readback?.menu_xmlid
          ? rows.find(row => row.scene_key === readback.catalog_readback?.scene_key)?.placements
            .find(placement => placement.menus.some(
              menu => menu.menu_xmlid === readback.catalog_readback?.menu_xmlid,
            ))?.status_label
          : rows.find(row => row.scene_key === readback.catalog_readback?.scene_key)?.status_label)
        || '目录尚未刷新'
      } · 公司 ${readback.readback.company_id} · ${readback.readback.source} · 本次操作不改变用户授权`"
    />
    <ScInlineState
      v-if="centerReadback"
      state="success"
      :label="`本企业已启用 ${centerReadback.center_keys.length} 个业务中心、${centerReadback.enabled_scene_count} 个业务场景 · 公司 ${centerReadback.company_id} · 本次操作不改变用户授权`"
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
              {{ centerActivation?.selection_label }}：{{ selectedCenterKeys.length }}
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
                <ScSwitch
                  :model-value="selectedCenterKeys.includes(group.center.key)"
                  :disabled="busy || !actor?.can_manage_enterprise_configuration
                    || (!group.center.configured_enabled && !group.center.enable_allowed)"
                  :aria-label="`切换业务中心：${group.center.name}`"
                  @update:model-value="setCenterEnabled(group.center.key, $event)"
                />
                <strong>{{ group.center.name }}</strong>
                <span>{{ group.center.status_label }}</span>
                <span class="scenario-activation-panel__node-count">
                  {{ group.center.enabled_scene_count }}/{{ group.center.scene_count }} 个场景已启用
                </span>
              </div>
              <ScDisclosure
                v-if="group.scenarios.length"
                class="scenario-activation-panel__branch"
                :open="expandedCenters.has(group.center.key)"
                :title="`${group.scenarios.length} 个场景 · 企业已启用 ${group.center.enabled_scene_count} 个`"
                @update:open="rememberExpansion(expandedCenters, group.center.key, $event)"
              >
                <ul class="scenario-activation-panel__tree">
                  <li
                    v-for="item in group.scenarios"
                    :key="`${group.center.key}:${item.row.scene_key}`"
                    class="scenario-activation-panel__node"
                    :data-scenario-key="item.row.scene_key"
                    :data-scenario-center-key="group.center.key"
                  >
                    <div class="scenario-activation-panel__node-heading">
                      <ScSwitch
                        :model-value="item.row.configured_enabled"
                        :disabled="scenarioSwitchDisabled(item.row, !item.row.configured_enabled)"
                        :aria-label="`切换业务场景：${item.row.name}`"
                        @update:model-value="toggleScenario(item.row, $event)"
                      />
                      <strong>{{ item.row.name }}</strong>
                      <span>{{ item.placement.status_label }}</span>
                      <span v-if="item.row.cross_center && item.row.status_label !== item.placement.status_label">
                        {{ item.row.status_label }}
                      </span>
                    </div>
                    <p v-if="item.row.cross_center" class="scenario-activation-panel__cross-center">
                      {{ item.row.cross_center_label }}
                    </p>
                    <p v-if="item.row.enablement_blockers.length" class="scenario-activation-panel__blockers">
                      {{ item.row.product_qualification.label }} · {{ qualificationVersion(item.row) }}
                    </p>
                    <ScDisclosure
                      v-if="item.placement.menus.length"
                      class="scenario-activation-panel__branch"
                      :open="expandedScenarios.has(scenarioPlacementKey(group.center.key, item.row.scene_key))"
                      :title="`${item.placement.menus.length} 个菜单 · 企业已启用 ${item.placement.effective_menu_count} 个`"
                      @update:open="rememberExpansion(
                        expandedScenarios,
                        scenarioPlacementKey(group.center.key, item.row.scene_key),
                        $event,
                      )"
                    >
                      <ul class="scenario-activation-panel__tree">
                        <li
                          v-for="menu in item.placement.menus"
                          :key="menu.menu_xmlid"
                          class="scenario-activation-panel__node-heading"
                          :data-scenario-menu-key="menu.menu_xmlid"
                        >
                          <ScSwitch
                            :model-value="menu.configured_enabled"
                            :disabled="menuSwitchDisabled(item.row, menu, !menu.configured_enabled)"
                            :aria-label="`切换业务菜单：${menu.label}`"
                            @update:model-value="toggleMenu(item.row, menu, $event)"
                          />
                          <span>{{ menu.label }}</span>
                          <span>{{ menu.status_label }}</span>
                        </li>
                      </ul>
                    </ScDisclosure>
                  </li>
                </ul>
              </ScDisclosure>
            </li>
          </ul>
        </section>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, reactive } from 'vue';
import ScButton from '../design-system/ScButton.vue';
import ScDisclosure from '../design-system/ScDisclosure.vue';
import ScInlineState from '../design-system/ScInlineState.vue';
import ScSwitch from '../design-system/ScSwitch.vue';
import {
  groupScenariosByCenter,
  useScenarioActivation,
  type BusinessScenario,
  type ScenarioAction,
  type ScenarioMenu,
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
  setCenterEnabled,
} = useScenarioActivation();

const expandedCenters = reactive(new Set<string>());
const expandedScenarios = reactive(new Set<string>());

function rememberExpansion(branches: Set<string>, key: string, open: boolean) {
  if (open) branches.add(key);
  else branches.delete(key);
}

function scenarioPlacementKey(centerKey: string, sceneKey: string) {
  return `${centerKey}:${sceneKey}`;
}

const scenarioGroups = computed(() => groupScenariosByCenter(rows.value, businessCenters.value));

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

function actionFor(actions: ScenarioAction[], enabled: boolean) {
  return actions.find(action => action.enabled === enabled);
}

function scenarioSwitchDisabled(row: BusinessScenario, targetEnabled: boolean) {
  return busy.value
    || !actor.value?.can_manage_enterprise_configuration
    || !actionFor(row.actions, targetEnabled);
}

function menuSwitchDisabled(row: BusinessScenario, menu: ScenarioMenu, targetEnabled: boolean) {
  return busy.value
    || !actor.value?.can_manage_enterprise_configuration
    || !actionFor(menu.actions, targetEnabled);
}

async function toggleScenario(row: BusinessScenario, enabled: boolean) {
  const action = actionFor(row.actions, enabled);
  if (action) await execute(row, action);
}

async function toggleMenu(row: BusinessScenario, menu: ScenarioMenu, enabled: boolean) {
  const action = actionFor(menu.actions, enabled);
  if (action) await execute(row, action, menu);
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
.scenario-activation-panel__node-heading > span:not(.scenario-activation-panel__node-count):not(.scenario-activation-panel__reason) {
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}
.scenario-activation-panel__node-count {
  margin-left: auto;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}
.scenario-activation-panel__branch {
  margin: 6px 0 0 10px;
  padding-left: 12px;
  border-left: 1px solid var(--sc-app-border);
}
.scenario-activation-panel__center-actions {
  margin-top: 14px;
}
.scenario-activation-panel__blockers {
  margin: 6px 0;
  color: var(--sc-app-danger-text);
  font-size: 12px;
}
.scenario-activation-panel__cross-center {
  margin: 6px 0;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}
</style>
