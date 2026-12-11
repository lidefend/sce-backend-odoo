<template>
  <div v-if="controls" class="search-controls">
    <p v-if="controls.reasonCode" role="status">高级搜索条件不可用（{{ controls.reasonCode }}）。</p>
    <fieldset v-if="controls.filters.length" :disabled="disabled">
      <legend>筛选</legend>
      <div v-for="filter in controls.filters" :key="filter.id">
        <ScCheckbox
          :label="filter.label"
          :title="filter.reasonCode || undefined"
          :disabled="disabled || !filter.available"
          :checked="Object.hasOwn(selection.filters, filter.id)"
          @change="toggleFilter(filter.id, $event, filter.defaultPeriods)"
        />
        <div v-if="Object.hasOwn(selection.filters, filter.id) && filter.periods.length" class="search-choices">
          <ScCheckbox
            v-for="period in filter.periods"
            :key="period.id"
            :label="period.label"
            :disabled="disabled"
            :checked="selection.filters[filter.id]?.includes(period.id)"
            @change="togglePeriod(filter.id, period.id, $event)"
          />
        </div>
      </div>
    </fieldset>
    <fieldset v-if="controls.groups.length" :disabled="disabled">
      <legend>分组方式</legend>
      <ScSelect
        :model-value="selection.group"
        :options="[{ value: '', label: '不分组' }, ...controls.groups.map(row => ({ value: row.id, label: row.label }))]"
        aria-label="分组方式"
        :disabled="disabled"
        @update:model-value="change({ group: $event })"
      />
    </fieldset>
    <fieldset v-for="facet in controls.facets" :key="facet.id" :disabled="disabled">
      <legend>{{ facet.label }}</legend>
      <p v-if="!facet.available || facetResult(facet.id)?.status === 'unavailable'" role="status">
        {{ facet.reasonCode || facetResult(facet.id)?.reason_code }}
      </p>
      <div v-else class="search-choices">
        <ScCheckbox
          v-for="item in facetResult(facet.id)?.values ?? []"
          :key="item.id"
          :label="item.count === undefined ? item.label : `${item.label}（${item.count}）`"
          :disabled="disabled"
          :checked="selection.facets[facet.id]?.includes(item.id)"
          @change="toggleFacet(facet.id, item.id, $event, facet.select)"
        />
      </div>
      <ScButton
        v-if="selection.facets[facet.id]?.length" :disabled="disabled" variant="ghost"
        @click="clearFacet(facet.id)"
      >清除{{ facet.label }}</ScButton>
    </fieldset>
  </div>
</template>

<script setup lang="ts">
import ScButton from '../../components/design-system/ScButton.vue';
import ScCheckbox from '../../components/design-system/ScCheckbox.vue';
import ScSelect from '../../components/design-system/ScSelect.vue';
import type { FacetValue, RelationSearchControls, RelationSearchResult, RelationSearchSelection } from './relationSearchControls';

const props = defineProps<{
  controls?: RelationSearchControls;
  selection: RelationSearchSelection;
  result?: RelationSearchResult;
  disabled: boolean;
}>();
const emit = defineEmits<{ 'selection-change': [selection: RelationSearchSelection] }>();

function change(patch: Partial<RelationSearchSelection>) {
  emit('selection-change', { ...props.selection, ...patch, groupOffset: 0, rowOffsets: {} });
}

function toggleFilter(id: string, checked: boolean, periods: string[] = []) {
  const filters = checked ? { ...props.selection.filters, [id]: periods } : { ...props.selection.filters };
  if (!checked) delete filters[id];
  change({ filters });
}

function togglePeriod(id: string, period: string, checked: boolean) {
  const next = new Set(props.selection.filters[id]);
  if (checked) next.add(period);
  else next.delete(period);
  toggleFilter(id, next.size > 0, [...next]);
}

function facetResult(id: string) {
  return props.result?.facets.find(facet => facet.id === id);
}

function clearFacet(id: string) {
  const facets = { ...props.selection.facets };
  delete facets[id];
  change({ facets });
}

function toggleFacet(id: string, value: FacetValue, checked: boolean, select: 'one' | 'multi') {
  const next = new Set(checked && select === 'one' ? [] : props.selection.facets[id]);
  if (checked) next.add(value);
  else next.delete(value);
  if (next.size) change({ facets: { ...props.selection.facets, [id]: [...next] } });
  else clearFacet(id);
}
</script>

<style scoped>
.search-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  padding-block: 8px;
}
.search-controls fieldset {
  min-width: 0;
  border: 0;
  margin: 0;
  padding: 0;
}
.search-choices {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
}
</style>
