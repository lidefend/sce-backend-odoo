<template>
  <dl v-if="totals" class="native-tax-totals" data-semantic-component="NativeTaxTotals">
    <div v-if="!totals.subtotals.length" class="native-tax-totals__row">
      <dt>未税金额</dt><dd>{{ totals.formatted_amount_untaxed }}</dd>
    </div>
    <template v-for="subtotal in totals.subtotals" :key="subtotal.name">
      <div class="native-tax-totals__row">
        <dt>{{ subtotal.name }}</dt><dd>{{ presentation.pending ? "待更新" : subtotal.formatted_amount }}</dd>
      </div>
      <div v-for="group in totals.groups_by_subtotal[subtotal.name]" :key="group.tax_group_id" class="native-tax-totals__row">
        <dt>
          {{ group.tax_group_name }}
          <span v-if="totals.display_tax_base && !group.hide_base_amount">（{{ group.formatted_tax_group_base_amount }}）</span>
        </dt>
        <dd>
          <ScNumberInput
            v-if="!readonly"
            :model-value="group.tax_group_amount"
            :aria-label="group.tax_group_name"
            @update:model-value="updateTaxGroup(subtotal.name, group, $event)"
          />
          <span v-else>{{ presentation.pending ? "待更新" : group.formatted_tax_group_amount }}</span>
        </dd>
      </div>
    </template>
    <div v-if="!presentation.pending && totals.display_rounding && totals.formatted_rounding_amount" class="native-tax-totals__row">
      <dt>舍入金额</dt><dd>{{ totals.formatted_rounding_amount }}</dd>
    </div>
    <div class="native-tax-totals__row native-tax-totals__total">
      <dt>含税总额</dt>
      <dd>
        <span v-if="presentation.pending" role="status">待更新，保存后确认金额</span>
        <span v-else>{{ presentation.totalLabel }}</span>
      </dd>
    </div>
  </dl>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import ScNumberInput from '../design-system/ScNumberInput.vue';
import { resolveNativeTaxTotalsPresentation, updateNativeTaxGroup, type NativeTaxGroup } from '../../app/presentation/nativeTaxTotals';

const props = defineProps<{ value: unknown; readonly?: boolean }>();
const emit = defineEmits<{ 'update:value': [value: Record<string, unknown>] }>();
const presentation = computed(() => resolveNativeTaxTotalsPresentation(props.value));
const totals = computed(() => presentation.value.totals);

function updateTaxGroup(subtotal: string, group: NativeTaxGroup, next: number | undefined) {
  if (props.readonly || !totals.value || typeof next !== 'number' || !Number.isFinite(next) || next === 0 || next === group.tax_group_amount) return;
  emit('update:value', updateNativeTaxGroup(totals.value, subtotal, group.tax_group_id, next));
}
</script>

<style scoped>
.native-tax-totals {
  display: grid;
  gap: var(--space-2, 0.5rem);
  margin: 0;
}
.native-tax-totals__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, max-content);
  align-items: center;
  gap: var(--space-3, 0.75rem);
}
.native-tax-totals__row dd {
  margin: 0;
  text-align: end;
  font-variant-numeric: tabular-nums;
}
.native-tax-totals__total {
  font-weight: 600;
}
</style>
