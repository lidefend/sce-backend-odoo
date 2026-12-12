<template>
  <div
    class="professional-business-value"
    data-semantic-component="ProfessionalBusinessValueControl"
    :data-state="field.invalid ? 'error' : field.readonly ? 'readonly' : 'editable'"
    data-professional-field-family="business-value"
    :data-business-value-kind="kind"
    :data-presentation-mode="field.presentationMode"
    :data-render-profile="field.renderProfile"
    :data-control-state="field.readonly ? 'readonly' : 'editable'"
  >
    <template v-if="field.readonly">
      <ScMoney v-if="kind === 'sc.value.money'" :display="moneyDisplay" :label="field.label" />
      <ScStatusBadge
        v-else-if="kind === 'sc.display.status'"
        :value="String(field.inputValue ?? field.value ?? '')"
        :label="displayText"
        :semantic="statusBadgeSemantic(field.inputValue ?? field.value)"
      />
      <span v-else class="professional-business-value__readonly">{{ displayText }}</span>
    </template>
    <ScSelect
      v-else-if="isChoice"
      :id="controlId"
      :model-value="String(field.inputValue ?? '')"
      :disabled="field.readonly"
      :status="field.invalid ? 'error' : 'default'"
      :placeholder="placeholder || '请选择'"
      :options="normalizedChoiceOptions"
      @update:model-value="$emit('update:value', $event)"
    />
    <ScInput
      v-else
      :id="controlId"
      :model-value="inputModelValue"
      :type="numeric ? 'number' : 'text'"
      :step="inputStep"
      :placeholder="placeholder"
      :disabled="field.readonly"
      :status="field.invalid ? 'error' : 'default'"
      @update:model-value="$emit('update:value', numeric ? numericValue($event) : $event)"
    >
      <template v-if="suffix" #suffix>
        <span class="professional-business-value__suffix">{{ suffix }}</span>
      </template>
    </ScInput>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import ScInput from '../design-system/ScInput.vue';
import ScMoney from '../design-system/ScMoney.vue';
import ScSelect from '../design-system/ScSelect.vue';
import ScStatusBadge from '../design-system/ScStatusBadge.vue';
import {
  presentDeclaredBusinessValue,
  formatMonetaryDisplayValue,
  formatMonetaryInputValue,
  monetaryInputStep,
  statusBadgeSemantic,
} from '../../app/presentation/businessValuePresentation';
import { runtimeLocale } from '../../utils/localizedDisplay';
import { useRuntimeTimeZone } from '../../app/runtimeTimeZone';
import type { FormSectionFieldSchema } from '../template/formSection.types';
import {
  businessValueKind,
  formatPercentage,
  normalizeBusinessValueChoiceOptions,
} from './professionalBusinessValueModel';
import { resolveReadonlyEmptyText } from './professionalBaseFieldModel';

const props = defineProps<{
  field: FormSectionFieldSchema;
  controlId: string;
  placeholder?: string;
}>();
const timeZone = useRuntimeTimeZone();

defineEmits<{ 'update:value': [value: string | number | boolean | null] }>();

const kind = computed(() => businessValueKind(props.field));
const isChoice = computed(() => ['sc.display.status'].includes(kind.value));
const numeric = computed(() => ['sc.value.money', 'sc.value.percentage', 'sc.value.duration'].includes(kind.value));
const inputModelValue = computed(() => {
  if (kind.value === 'sc.value.money') {
    return formatMonetaryInputValue(props.field.inputValue, props.field.digits);
  }
  if (props.field.inputValue === false || props.field.inputValue === null || props.field.inputValue === undefined) return '';
  return typeof props.field.inputValue === 'boolean' ? String(props.field.inputValue) : props.field.inputValue ?? '';
});
const choiceOptions = computed(() => props.field.relationOptions?.length ? props.field.relationOptions : props.field.selectionOptions || []);
const normalizedChoiceOptions = computed(() => normalizeBusinessValueChoiceOptions(choiceOptions.value));
const inputStep = computed(() => kind.value === 'sc.value.money' ? monetaryInputStep(props.field.digits) : 'any');

const suffix = computed(() => {
  if (kind.value === 'sc.value.money') return props.field.currencyLabel || '';
  if (kind.value === 'sc.value.percentage') return '%';
  if (kind.value === 'sc.value.duration') return props.field.unit?.label || '';
  return '';
});
const emptyDisplayText = computed(() => resolveReadonlyEmptyText(props.field));
const valueLocale = computed(() => runtimeLocale() || 'zh-CN');
const moneyDisplay = computed(() => formatMonetaryDisplayValue(
  props.field.value,
  props.field.digits,
  props.field.currencyLabel,
  valueLocale.value,
  emptyDisplayText.value,
));
const displayText = computed(() => {
  const value = props.field.value;
  if (kind.value === 'sc.value.percentage') return formatPercentage(value, props.field.digits, props.field.unit);
  if (kind.value === 'sc.value.duration' || kind.value === 'sc.display.status') {
    return presentDeclaredBusinessValue({
      field: {
        name: props.field.name,
        type: props.field.type,
        componentKey: props.field.componentKey,
        widget: props.field.widget,
        selection: props.field.selectionOptions,
        digits: props.field.digits,
        unit: props.field.unit,
        temporal: props.field.temporal,
      },
      value: props.field.inputValue ?? value,
      emptyText: emptyDisplayText.value,
      locale: valueLocale.value,
      timeZone: timeZone.value,
    }).text;
  }
  return String(value ?? emptyDisplayText.value) || emptyDisplayText.value;
});

function numericValue(value: string | number): number | null {
  if (value === '') return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}
</script>

<style scoped>
.professional-business-value { align-items: center; display: flex; min-width: 0; min-height: calc(var(--sc-component-input-height-md) * .6875px); width: 100%; }
.professional-business-value[data-control-state='readonly'] { align-items: flex-start; }
.professional-business-value :deep(.sc-input) { width: 100%; }
.professional-business-value__readonly { color: var(--sc-app-text-primary); font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.professional-business-value__suffix { color: var(--sc-app-text-secondary); flex: 0 0 auto; font-size: var(--sc-product-text-sm); }
</style>
