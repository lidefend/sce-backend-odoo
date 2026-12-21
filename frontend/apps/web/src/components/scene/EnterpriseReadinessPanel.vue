<template>
  <section
    class="enterprise-initialization"
    data-semantic-component="EnterpriseInitializationPanel"
    :data-state="catalogState"
  >
    <header class="enterprise-initialization__header">
      <div>
        <h3>{{ catalog?.presentation.title || '' }}</h3>
        <p v-if="catalog">
          {{ catalog.presentation.company_context }}
          {{ catalog.presentation.description }}
        </p>
      </div>
      <ScButton
        type="button"
        size="small"
        variant="ghost"
        :disabled="busy"
        @click="loadCatalog"
      >
        {{
          busy && catalog
            ? catalog.presentation.rechecking_label
            : (catalog?.presentation.refresh_label || '')
        }}
      </ScButton>
    </header>

    <ScInlineState
      v-if="catalogState === 'loading'"
      state="loading"
      :label="catalog?.presentation.loading_label || '正在加载企业初始化配置。'"
    />
    <div
      v-else-if="catalogState === 'error'"
      class="enterprise-initialization__error"
      role="alert"
    >
      <span>
        {{
          catalogError
          || catalog?.presentation.error_label
          || '企业初始化配置暂时无法加载，请稍后重试。'
        }}
      </span>
      <ScButton type="button" size="small" variant="primary" @click="loadCatalog">
        {{ catalog?.presentation.retry_label || '重试' }}
      </ScButton>
    </div>
    <div
      v-else-if="catalogState === 'forbidden'"
      class="enterprise-initialization__forbidden"
    >
      {{
        catalogError
        || catalog?.presentation.forbidden_label
        || '当前账号无权查看企业初始化配置。'
      }}
    </div>
    <template v-else-if="catalog">
      <p
        v-if="catalog.presentation.blocking_notice"
        class="enterprise-initialization__notice"
        role="status"
      >
        {{ catalog.presentation.blocking_notice }}
      </p>

      <div class="enterprise-initialization__domains">
        <article
          v-for="domain in catalog.domains"
          :key="domain.domain_id"
          class="enterprise-initialization__domain"
          :data-domain-id="domain.domain_id"
          :data-domain-status="domain.status"
        >
          <header>
            <h4>{{ domain.label }}</h4>
            <span class="enterprise-initialization__status">
              {{ domain.status_label }}
            </span>
          </header>
          <p>{{ domain.summary }}</p>

          <section
            v-if="domain.issues.length"
            class="enterprise-initialization__issues"
            :aria-label="catalog.presentation.issues_label"
          >
            <article
              v-for="issue in domain.issues"
              :key="`${domain.domain_id}:${issue.code}:${issue.fact_id}`"
              class="enterprise-initialization__issue"
              :data-blocking="String(issue.blocking)"
            >
              <header>
                <strong>{{ issue.title }}</strong>
                <span>{{ issue.blocking_label }}</span>
              </header>
              <p>{{ issue.message }}</p>
              <small v-if="issue.blocking && issue.blocking_reason">
                {{ issue.blocking_reason }}
              </small>
              <div v-if="issue.actions.length" class="enterprise-initialization__actions">
                <ScButton
                  v-for="action in issue.actions"
                  :key="`${issue.fact_id}:${action.key}`"
                  type="button"
                  size="small"
                  variant="primary"
                  :data-issue-action="action.target.action_xmlid"
                  @click="$emit('openAction', action)"
                >
                  {{ action.label }}
                </ScButton>
              </div>
            </article>
          </section>

          <ScDisclosure
            v-if="domain.facts.length"
            class="enterprise-initialization__facts"
            :title="domain.facts_toggle_label"
          >
            <div>
              <article
                v-for="fact in domain.facts"
                :key="fact.fact_id"
                class="enterprise-initialization__fact"
                :data-fact-state="fact.state"
              >
                <header>
                  <strong>{{ fact.label }}</strong>
                  <span>{{ fact.state_label }}</span>
                </header>
                <p>{{ fact.observed_label }}</p>
                <small>{{ fact.requirement }}</small>
              </article>
            </div>
          </ScDisclosure>
        </article>
      </div>

      <footer class="enterprise-initialization__start">
        <div>
          <strong>{{ catalog.presentation.start.title }}</strong>
          <p>{{ catalog.presentation.start.description }}</p>
        </div>
        <ScButton
          type="button"
          variant="primary"
          :disabled="!catalog.start_ready || busy"
          @click="$emit('start')"
        >
          {{ catalog.presentation.start.label }}
        </ScButton>
      </footer>
    </template>
  </section>
</template>

<script setup lang="ts">
import ScButton from '../design-system/ScButton.vue';
import ScDisclosure from '../design-system/ScDisclosure.vue';
import ScInlineState from '../design-system/ScInlineState.vue';
import {
  useEnterpriseReadiness,
  type EnterpriseInitializationAction,
} from '../../composables/useEnterpriseReadiness';

defineEmits<{
  (e: 'openAction', action: EnterpriseInitializationAction): void;
  (e: 'start'): void;
}>();

const {
  catalog,
  catalogState,
  catalogError,
  busy,
  loadCatalog,
} = useEnterpriseReadiness();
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
.enterprise-initialization__domain > header,
.enterprise-initialization__issue > header,
.enterprise-initialization__fact > header,
.enterprise-initialization__start {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.enterprise-initialization__header h3,
.enterprise-initialization__domain h4,
.enterprise-initialization__issue strong,
.enterprise-initialization__fact strong,
.enterprise-initialization__start strong {
  margin: 0;
}
.enterprise-initialization__header p,
.enterprise-initialization__domain > p,
.enterprise-initialization__issue p,
.enterprise-initialization__fact p,
.enterprise-initialization__fact small,
.enterprise-initialization__start p {
  margin: 4px 0 0;
  color: var(--sc-app-text-secondary);
  line-height: 1.6;
}
.enterprise-initialization__notice {
  margin: 14px 0 0;
  padding: 10px 12px;
  border: 1px solid var(--sc-app-warning-border);
  border-radius: 8px;
  background: var(--sc-app-warning-bg);
}
.enterprise-initialization__domains {
  display: grid;
  gap: 12px;
  margin-top: 16px;
}
.enterprise-initialization__domain {
  padding: 14px;
  border: 1px solid var(--sc-app-border);
  border-radius: 10px;
}
.enterprise-initialization__domain[data-domain-status="misconfigured"] {
  border-color: var(--sc-app-danger-border);
}
.enterprise-initialization__domain[data-domain-status="not_configured"] {
  border-color: var(--sc-app-warning-border);
}
.enterprise-initialization__status {
  color: var(--sc-app-text-secondary);
  font-size: 13px;
}
.enterprise-initialization__issues {
  display: grid;
  gap: 8px;
  margin-top: 12px;
}
.enterprise-initialization__issue {
  padding: 10px 12px;
  border: 1px solid var(--sc-app-border);
  border-left: 3px solid var(--sc-app-warning-border);
  border-radius: 8px;
}
.enterprise-initialization__issue[data-blocking="true"] {
  border-left-color: var(--sc-app-danger-text);
  background: var(--sc-app-danger-bg);
}
.enterprise-initialization__issue > header span {
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}
.enterprise-initialization__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.enterprise-initialization__facts {
  margin-top: 12px;
}
.enterprise-initialization__facts > div {
  display: grid;
  gap: 8px;
  margin-top: 10px;
}
.enterprise-initialization__fact {
  padding: 10px;
  border: 1px solid var(--sc-app-border);
  border-radius: 8px;
}
.enterprise-initialization__fact[data-fact-state="invalid"] {
  border-color: var(--sc-app-danger-border);
}
.enterprise-initialization__fact[data-fact-state="missing"] {
  border-color: var(--sc-app-warning-border);
}
.enterprise-initialization__start {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--sc-app-border);
}
.enterprise-initialization__error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  color: var(--sc-app-danger-text);
}
.enterprise-initialization__forbidden {
  margin-top: 12px;
  color: var(--sc-app-text-secondary);
}
</style>
