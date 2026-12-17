<template>
  <section
    class="enterprise-initialization"
    data-semantic-component="EnterpriseInitializationPanel"
    :data-state="catalogState"
  >
    <header class="enterprise-initialization__header">
      <div>
        <h3>企业初始化</h3>
        <p v-if="catalog">当前公司：{{ catalog.company.name }} · 打开一个领域后再读取该领域的权威配置事实。</p>
      </div>
      <ScButton
        type="button"
        size="small"
        variant="ghost"
        :disabled="busy"
        @click="loadCatalog"
      >
        刷新目录
      </ScButton>
    </header>

    <ScInlineState
      v-if="catalogState === 'loading'"
      state="loading"
      label="正在读取企业初始化目录…"
    />
    <div v-else-if="catalogState === 'error'" class="enterprise-initialization__error" role="alert">
      <span>{{ catalogError || '企业初始化目录读取失败' }}</span>
      <ScButton type="button" size="small" variant="primary" @click="loadCatalog">重试</ScButton>
    </div>
    <div v-else-if="catalogState === 'forbidden'" class="enterprise-initialization__forbidden">
      当前用户无权查看企业初始化配置；系统未返回任何企业配置数量或状态。
    </div>
    <template v-else-if="catalog">
      <section
        v-for="group in domainGroups"
        :key="group.key"
        class="enterprise-initialization__group"
      >
        <header>
          <h4>{{ group.label }}</h4>
          <span>{{ group.domains.length }} 个领域</span>
        </header>
        <div class="enterprise-initialization__domains">
          <ScButton
            v-for="domain in group.domains"
            :key="domain.domain_id"
            type="button"
            class="enterprise-initialization__domain"
            :variant="selectedDomainId === domain.domain_id ? 'primary' : 'secondary'"
            :disabled="domainBusy && selectedDomainId === domain.domain_id"
            @click="loadDomain(domain.domain_id)"
          >
            {{ domain.label }}
          </ScButton>
        </div>
      </section>

      <aside
        v-if="selectedDomainId"
        class="enterprise-initialization__detail"
        aria-live="polite"
      >
        <header class="enterprise-initialization__detail-head">
          <div>
            <h4>{{ detail?.domain.label || selectedDomainName }}</h4>
            <span v-if="detail">{{ detail.status_label }}</span>
          </div>
          <ScButton type="button" size="small" variant="ghost" @click="closeDomain">
            返回领域目录
          </ScButton>
        </header>

        <ScInlineState
          v-if="detailState === 'loading'"
          state="loading"
          label="正在读取当前公司的领域事实…"
        />
        <div
          v-else-if="detailState === 'error'"
          class="enterprise-initialization__error"
          role="alert"
        >
          <span>{{ detailError || '领域事实读取失败，请重试' }}</span>
          <ScButton
            type="button"
            size="small"
            variant="primary"
            @click="loadDomain(selectedDomainId)"
          >
            重试
          </ScButton>
        </div>
        <div
          v-else-if="detailState === 'forbidden'"
          class="enterprise-initialization__forbidden"
        >
          当前用户无权查看该领域；系统不返回数量、记录或适用性旁证。
        </div>
        <template v-else-if="detail">
          <p class="enterprise-initialization__summary">{{ detail.summary }}</p>
          <div
            v-if="detail.status === 'forbidden'"
            class="enterprise-initialization__forbidden"
          >
            当前用户无权查看该领域；系统不返回数量、记录或适用性旁证。
          </div>
          <template v-else>
            <section
              v-if="detail.issues.length"
              class="enterprise-initialization__issues"
              aria-label="待处理问题"
            >
              <h5>待处理问题</h5>
              <article
                v-for="issue in detail.issues"
                :key="`${issue.code}:${issue.fact_id}`"
                class="enterprise-initialization__issue"
                :data-issue-fact-id="issue.fact_id"
                :data-severity="issue.severity"
              >
                <header>
                  <strong>{{ issue.title }}</strong>
                  <span>{{ issue.severity_label }}</span>
                </header>
                <p>{{ issue.message }}</p>
                <div v-if="issue.actions.length" class="enterprise-initialization__actions">
                  <ScButton
                    v-for="action in issue.actions"
                    :key="`${issue.fact_id}:${action.key}`"
                    type="button"
                    size="small"
                    variant="secondary"
                    :data-issue-action="action.target.action_xmlid"
                    @click="$emit('openAction', action)"
                  >
                    {{ action.label }}
                  </ScButton>
                </div>
              </article>
            </section>
            <section
              class="enterprise-initialization__facts"
              aria-label="配置事实"
            >
              <h5>配置事实</h5>
              <article
                v-for="fact in detail.facts"
                :key="fact.fact_id"
                class="enterprise-initialization__fact"
                :data-fact-state="fact.state"
              >
                <header>
                  <strong>{{ fact.label }}</strong>
                  <span>{{ fact.state_label }}</span>
                </header>
                <p>{{ fact.observed_label }}</p>
                <small v-if="fact.state === 'runtime_dependent' || fact.state === 'not_applicable'">
                  {{ fact.requirement }}
                </small>
              </article>
            </section>
            <section
              v-if="maintenanceActions.length"
              class="enterprise-initialization__maintenance"
              aria-label="日常配置维护"
            >
              <h5>日常配置维护</h5>
              <div class="enterprise-initialization__actions">
                <ScButton
                  v-for="action in maintenanceActions"
                  :key="`maintenance:${action.key}`"
                  type="button"
                  size="small"
                  variant="secondary"
                  :data-maintenance-action="action.target.action_xmlid"
                  @click="$emit('openAction', action)"
                >
                  {{ action.label }}
                </ScButton>
              </div>
            </section>
          </template>
        </template>
      </aside>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import ScButton from '../design-system/ScButton.vue';
import ScInlineState from '../design-system/ScInlineState.vue';
import {
  useEnterpriseReadiness,
  type EnterpriseInitializationAction,
} from '../../composables/useEnterpriseReadiness';

defineEmits<{ (e: 'openAction', action: EnterpriseInitializationAction): void }>();
const {
  catalog,
  selectedDomainId,
  detail,
  catalogState,
  detailState,
  catalogError,
  detailError,
  busy,
  domainBusy,
  loadCatalog,
  loadDomain,
  closeDomain,
} = useEnterpriseReadiness();

const domainGroups = computed(() => {
  const groups = new Map<string, { key: string; label: string; domains: NonNullable<typeof catalog.value>['domains'] }>();
  for (const domain of catalog.value?.domains || []) {
    const current = groups.get(domain.group_key);
    if (current) current.domains.push(domain);
    else groups.set(domain.group_key, {
      key: domain.group_key,
      label: domain.group_label,
      domains: [domain],
    });
  }
  return [...groups.values()];
});

const selectedDomainName = computed(() => (
  catalog.value?.domains.find(domain => domain.domain_id === selectedDomainId.value)?.label || ''
));
const maintenanceActions = computed(() => {
  if (!detail.value) return [];
  const issueActionKeys = new Set(
    detail.value.issues.flatMap(issue => issue.actions.map(action => action.key)),
  );
  return detail.value.actions.filter(action => !issueActionKeys.has(action.key));
});

</script>

<style scoped>
.enterprise-initialization {
  margin-top: 20px;
  padding: 16px;
  border: 1px solid var(--sc-app-border);
  border-radius: 12px;
  background: var(--sc-app-panel);
  color: var(--sc-app-text-primary);
}
.enterprise-initialization__header,
.enterprise-initialization__detail-head,
.enterprise-initialization__group header,
.enterprise-initialization__fact header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.enterprise-initialization__header h3,
.enterprise-initialization__group h4,
.enterprise-initialization__detail h4,
.enterprise-initialization__issues h5,
.enterprise-initialization__facts h5 {
  margin: 0;
}
.enterprise-initialization__header p,
.enterprise-initialization__summary,
.enterprise-initialization__fact p,
.enterprise-initialization__fact small,
.enterprise-initialization__issue p {
  margin: 4px 0 0;
  color: var(--sc-app-text-secondary);
  line-height: 1.6;
}
.enterprise-initialization__group,
.enterprise-initialization__detail {
  margin-top: 18px;
}
.enterprise-initialization__maintenance {
  margin-top: 16px;
}
.enterprise-initialization__maintenance h5 {
  margin: 0;
}
.enterprise-initialization__domains,
.enterprise-initialization__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
.enterprise-initialization__detail {
  padding-top: 18px;
  border-top: 1px solid var(--sc-app-border);
}
.enterprise-initialization__facts {
  display: grid;
  gap: 10px;
  margin-top: 16px;
}
.enterprise-initialization__fact {
  padding: 12px;
  border: 1px solid var(--sc-app-border);
  border-radius: 8px;
}
.enterprise-initialization__fact[data-fact-state="invalid"] {
  border-color: var(--sc-app-danger-border);
  background: var(--sc-app-danger-bg);
}
.enterprise-initialization__fact[data-fact-state="missing"],
.enterprise-initialization__fact[data-fact-state="runtime_dependent"] {
  border-color: var(--sc-app-warning-border);
  background: var(--sc-app-warning-bg);
}
.enterprise-initialization__error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  color: var(--sc-app-danger-text);
}
.enterprise-initialization__issues {
  display: grid;
  gap: 8px;
  margin-top: 16px;
}
.enterprise-initialization__issue {
  display: grid;
  gap: 6px;
  padding: 12px;
  border: 1px solid var(--sc-app-border);
  border-left: 3px solid var(--sc-app-border);
  border-radius: 8px;
}
.enterprise-initialization__issue header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.enterprise-initialization__issue[data-severity="error"] {
  border-left-color: var(--sc-app-danger-border);
}
.enterprise-initialization__issue[data-severity="warning"] {
  border-left-color: var(--sc-app-warning-border);
}
</style>
