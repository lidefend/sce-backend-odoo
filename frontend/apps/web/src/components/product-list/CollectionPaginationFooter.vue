<template>
  <nav class="pagination-footer" data-semantic-component="CollectionPaginationFooter" :data-pagination-mode="mode" :data-state="loading ? 'loading' : 'ready'" :aria-busy="loading || undefined" :aria-label="labels.region">
    <div class="pagination-actions pagination-actions--bottom">
      <span class="pagination-total" aria-live="polite">{{ recordCountText }}</span>
      <template v-if="mode === 'grouped'">
        <ScButton class="pagination-btn" appearance="outline-action" size="small" :disabled="loading || !canPrevious" @click="$emit('previous')">{{ labels.groupPrevious }}</ScButton>
        <span aria-live="polite">{{ pageText }}</span>
        <ScButton class="pagination-btn" appearance="outline-action" size="small" :disabled="loading || !canNext" @click="$emit('next')">{{ labels.groupNext }}</ScButton>
      </template>
      <ScPagination
        v-else-if="mode === 'paged'"
        :current="currentPage"
        :page-size="listLimit"
        :total="totalRecords"
        :total-content="false"
        :disabled="loading"
        :page-size-options="showPageSize ? pageLimitOptions : []"
        @change="handlePaginationChange"
      />
    </div>
  </nav>
</template>
<script setup lang="ts">
import ScButton from '../design-system/ScButton.vue';
import ScPagination from '../design-system/ScPagination.vue';
export type CollectionPaginationMode = 'count' | 'grouped' | 'paged';
const props = withDefaults(defineProps<{
  mode: CollectionPaginationMode;
  recordCountText: string;
  loading: boolean;
  canPrevious?: boolean;
  canNext?: boolean;
  pageText?: string;
  listLimit: number;
  currentPage?: number;
  totalRecords?: number;
  pageLimitOptions?: number[];
  showPageSize?: boolean;
  labels: { region: string; groupPrevious?: string; groupNext?: string };
}>(), { showPageSize: true, currentPage: 1, totalRecords: 0, pageText: '', pageLimitOptions: () => [] });
const emit = defineEmits<{ previous: []; next: []; 'page-limit-select': [value: number]; 'page-select': [value: number] }>();

function handlePaginationChange({ current, pageSize }: { current: number; pageSize: number }) {
  if (pageSize !== props.listLimit) emit('page-limit-select', pageSize);
  else if (current !== props.currentPage) emit('page-select', current);
}
</script>
<style scoped src="./CollectionPaginationFooter.css"></style>
