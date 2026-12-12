<template>
  <ScPage
    class="my-capabilities sc-product-main-surface"
    content-layout="data-grid"
    data-semantic-component="MyCapabilitiesView"
    :data-state="loading ? 'loading' : error || gap ? 'error' : capabilities.length ? 'ready' : 'empty'"
  >
    <div class="my-capabilities-head">
      <div>
        <h1>我的能力</h1>
        <p>查看当前公司已开放、当前账号可进入的业务入口。</p>
      </div>
      <ScButton type="button" variant="ghost" :disabled="loading" @click="load">重新读取</ScButton>
    </div>

    <ScInlineState v-if="loading" state="loading" label="正在加载能力清单。" />
    <ScInlineState v-else-if="error" state="error" :label="error">
      <template #actions><ScButton type="button" variant="secondary" @click="load">重试</ScButton></template>
    </ScInlineState>
    <ScInlineState v-else-if="gap" state="error" :label="gap" />

    <template v-else>
      <section v-for="group in groups" :key="group.key" class="capability-group" :data-capability-entry="group.label">
        <h2>{{ group.label }}</h2>
        <div class="capability-grid">
          <RouterLink
            v-for="item in group.items"
            :key="item.key"
            :to="item.target"
            class="capability-card"
            :data-capability-key="item.key"
            :data-capability-status="item.status"
            :data-capability-available="item.available ? 'true' : 'false'"
          >
            <div class="capability-card-head">
              <strong>{{ item.label }}</strong>
            </div>
            <p v-if="item.description" class="capability-description">{{ item.description }}</p>
          </RouterLink>
        </div>
      </section>
      <ScInlineState v-if="!capabilities.length" state="empty" :label="emptyMessage" />
    </template>
  </ScPage>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router';
import ScPage from '../components/design-system/ScPage.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScInlineState from '../components/design-system/ScInlineState.vue';
import { useMyCapabilities } from '../composables/myCapabilities/useMyCapabilities';

const { loading, error, gap, capabilities, emptyMessage, groups, load } = useMyCapabilities();
</script>

<style scoped>
.my-capabilities-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.my-capabilities-head h1 { margin: 0; }
.my-capabilities-head p { margin: 4px 0 0; color: var(--sc-app-text-secondary); }
.capability-group { margin-top: 24px; }
.capability-group h2 { margin: 0 0 8px; font-size: 16px; }
.capability-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
.capability-card { display: grid; gap: 8px; padding: 14px; border: 1px solid var(--sc-app-border); border-radius: var(--sc-radius-md); background: var(--sc-app-panel); min-width: 0; color: inherit; text-decoration: none; }
.capability-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.capability-card-head strong { overflow-wrap: anywhere; }
.capability-description { margin: 0; color: var(--sc-app-text-primary); }
</style>
