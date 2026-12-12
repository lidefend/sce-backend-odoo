<template>
  <ScButton v-if="available" size="small" variant="secondary" type="button" @click="$emit('open')">
    查看批量失败明细
  </ScButton>
  <ScDialog v-if="state" :open="true" title="批量失败明细" :busy="state.busy" @close="$emit('close')">
    <ScInlineState v-if="state.error" :label="state.error" />
    <ScInlineState v-if="state.busy && !state.page" label="正在读取明细" />
    <ul v-if="state.page" class="batch-failure-rows" aria-label="本页失败记录">
      <li v-for="(row, index) in state.page.rows" :key="state.offset + index">
        <strong v-if="row.id !== null">#{{ row.id }}</strong>
        {{ row.message }}
      </li>
    </ul>
    <template #actions>
      <ScButton v-if="state.error && !state.page && !state.unavailable" type="button"
        :disabled="state.busy" @click="$emit('retry')">重试</ScButton>
      <ScButton v-if="state.previous.length && !state.unavailable" variant="secondary" type="button"
        :disabled="state.busy" @click="$emit('previous')">上一页</ScButton>
      <ScButton v-if="state.page?.next" variant="secondary" type="button"
        :disabled="state.busy" @click="$emit('next')">下一页</ScButton>
      <ScButton v-if="state.page" type="button"
        :disabled="state.busy" @click="$emit('export')">导出失败明细</ScButton>
    </template>
  </ScDialog>
</template>

<script setup lang="ts">
import ScButton from '../design-system/ScButton.vue';
import ScDialog from '../design-system/ScDialog.vue';
import ScInlineState from '../design-system/ScInlineState.vue';
import type { useActionViewBatchResultRuntime } from '../../app/action_runtime/useActionViewBatchResultRuntime';

defineProps<{ available: boolean; state: ReturnType<typeof useActionViewBatchResultRuntime>['state']['value'] }>();
defineEmits<{ open: []; close: []; retry: []; previous: []; next: []; export: [] }>();
</script>

<style scoped>
.batch-failure-rows {
  max-height: 45vh;
  padding-inline-start: var(--sc-product-space-4);
  overflow: auto;
}
.batch-failure-rows li {
  margin-block: var(--sc-product-space-2);
}
</style>
