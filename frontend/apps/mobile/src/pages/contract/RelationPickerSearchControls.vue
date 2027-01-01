<template>
  <view class="picker-controls">
    <text v-if="controls.reasonCode" role="status">
      {{ controls.reasonCode === relationDraftRequired ? '请先保存当前表单，再使用高级筛选。' : '高级筛选暂不可用。' }}
    </text>
    <view v-if="controls.filters.length">
      <text>筛选</text>
      <view v-for="filter in controls.filters" :key="filter.id">
        <button
          :disabled="disabled || !filter.available"
          :class="{ selected: hasFilter(filter.id) }"
          @click="emit('change', toggleRelationSearchFilter(selection, filter.id, !hasFilter(filter.id), filter.defaultPeriods))"
        >{{ filter.label }}</button>
        <text v-if="!filter.available">暂时无法按“{{ filter.label }}”筛选。</text>
        <view v-if="filter.available && hasFilter(filter.id)" class="picker-choices">
          <button
            v-for="period in filter.periods" :key="period.id"
            :disabled="disabled"
            :class="{ selected: selection.filters[filter.id].includes(period.id) }"
            @click="changePeriod(filter.id, period.id)"
          >{{ period.label }}</button>
        </view>
      </view>
    </view>
    <view v-if="controls.groups.length">
      <text>分组方式</text>
      <view class="picker-choices">
        <button :disabled="disabled" :class="{ selected: !selection.group }" @click="changeGroup('')">不分组</button>
        <button
          v-for="item in controls.groups" :key="item.id"
          :disabled="disabled"
          :class="{ selected: selection.group === item.id }"
          @click="changeGroup(item.id)"
        >{{ item.label }}</button>
      </view>
    </view>
    <view v-for="facet in controls.facets" :key="facet.id">
      <text>{{ facet.label }}</text>
      <text v-if="!facet.available || facetResult(facet.id)?.status === 'unavailable'" role="status">
        暂时无法按{{ facet.label }}筛选。
      </text>
      <view v-else class="picker-choices">
        <button
          v-for="item in facetResult(facet.id)?.values || []" :key="item.id"
          :disabled="disabled"
          :class="{ selected: selection.facets[facet.id]?.includes(item.id) }"
          @click="changeFacet(facet.id, item.id, facet.select)"
        >{{ !showCounts || item.count === undefined ? item.label : item.label + '（' + item.count + '）' }}</button>
      </view>
      <button v-if="selection.facets[facet.id]?.length" :disabled="disabled"
        @click="emit('change', clearRelationSearchFacet(selection, facet.id))">清除{{ facet.label }}</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { relationDraftRequired } from '../../../../../packages/schema/src/nativeRelationDraft';
import {
  clearRelationSearchFacet, toggleRelationSearchFacet, toggleRelationSearchFilter, toggleRelationSearchPeriod,
  updateRelationSearchSelection, type FacetValue, type RelationSearchControls, type RelationSearchResult,
  type RelationSearchSelection,
} from '../../../../../packages/schema/src/nativeRelationSearch';

const props = defineProps<{
  controls: RelationSearchControls;
  selection: RelationSearchSelection;
  facets?: RelationSearchResult<unknown>['facets'];
  disabled: boolean;
  showCounts: boolean;
}>();
const emit = defineEmits<{ change: [selection: RelationSearchSelection] }>();

function hasFilter(id: string) {
  return Object.prototype.hasOwnProperty.call(props.selection.filters, id);
}

function facetResult(id: string) {
  return props.facets?.find(facet => facet.id === id);
}

function changePeriod(id: string, period: string) {
  emit('change', toggleRelationSearchPeriod(props.selection, id, period, !props.selection.filters[id]?.includes(period)));
}

function changeGroup(group: string) {
  emit('change', updateRelationSearchSelection(props.selection, { group }));
}

function changeFacet(id: string, value: FacetValue, select: 'one' | 'multi') {
  emit('change', toggleRelationSearchFacet(props.selection, id, value, !props.selection.facets[id]?.includes(value), select));
}
</script>

<style scoped>
.picker-controls {
  display: grid;
  gap: 12px;
}
.picker-choices {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.picker-controls button {
  display: inline-block;
  margin: 4px 4px 0 0;
  line-height: 2;
  font-size: 14px;
}
.picker-controls button.selected {
  font-weight: 700;
  text-decoration: underline;
}
</style>
