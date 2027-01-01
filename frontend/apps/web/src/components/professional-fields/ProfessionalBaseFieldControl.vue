<template>
  <div
    class="professional-base-field-control"
    data-semantic-component="ProfessionalBaseFieldControl"
    :data-state="model.controlState"
    data-professional-field-family="base"
    :data-professional-field-type="model.fieldType"
    :data-control-kind="model.controlKind"
    :data-presentation-mode="model.presentationMode"
    :data-render-profile="model.renderProfile"
    :data-control-state="model.controlState"
  >
    <NativeColorPicker
      v-if="field.widget === 'color_picker'"
      :control-id="controlId"
      :label="field.label || field.name"
      :value="field.readonly ? field.value : field.inputValue"
      :readonly="field.readonly"
      :invalid="field.invalid"
      :described-by="describedBy"
      @update:value="emitValue"
    />
    <template v-else-if="field.readonly">
      <slot v-if="hasReadonlyOverride" name="readonly" :field="field" />
      <template v-else>
        <ScRichText
          v-if="field.type === 'html'"
          class="professional-base-field-control__readonly professional-base-field-control__readonly--html"
          policy="readonly"
          :content="field.value"
        />
        <ScButton
          v-else-if="taskActionFor(props.field)"
          type="button"
          variant="ghost"
          appearance="readonly-relation"
          class="professional-base-field-control__readonly professional-base-field-control__readonly--action"
          :aria-label="`${taskActionLabel(props.field)}（办理动作）`"
          @click="taskActionRun(props.field)"
        >{{ taskActionLabel(props.field) }}</ScButton>
        <time
          v-else-if="normalizedType === 'date' || normalizedType === 'datetime'"
          class="professional-base-field-control__readonly"
          :datetime="readonlyDateTimeValue"
        >{{ readonlyText }}</time>
        <span v-else class="professional-base-field-control__readonly">{{ readonlyText }}</span>
      </template>
    </template>
    <ScCheckbox
      v-else-if="field.type === 'boolean'"
      :id="controlId"
      :checked="Boolean(field.value)"
      :required="field.required"
      :invalid="field.invalid"
      :described-by="describedBy"
      :label="field.label || field.name"
      hide-label
      @change="emitValue($event)"
    />
    <ScSelect
      v-else-if="field.type === 'selection' || field.type === 'many2one'"
      :id="controlId"
      :model-value="String(field.inputValue ?? '')"
      :required="field.required"
      :invalid="field.invalid"
      :described-by="describedBy"
      :placeholder="placeholder"
      :options="(field.relationOptions?.length ? field.relationOptions : field.selectionOptions || []).filter(Boolean).map((option) => ({ value: option.id ?? option.value, label: option.label }))"
      @update:model-value="emitValue"
    />
    <ScDateField
      v-else-if="field.type === 'date' || field.type === 'datetime'"
      :id="controlId"
      :model-value="String(field.inputValue ?? '')"
      :with-time="field.type === 'datetime'"
      :required="field.required"
      :invalid="field.invalid"
      :described-by="describedBy"
      :placeholder="placeholder"
      @update:model-value="emitValue"
    />
    <RestrictedHtmlEditor
      v-else-if="field.type === 'html'"
      :id="controlId"
      :model-value="String(field.inputValue ?? '')"
      :required="field.required"
      :invalid="field.invalid"
      :described-by="describedBy"
      :placeholder="placeholder"
      @update:model-value="emitValue"
    />
    <ScTextarea
      v-else-if="field.type === 'text'"
      :id="controlId"
      :model-value="String(field.inputValue ?? '')"
      :required="field.required"
      :status="field.invalid ? 'error' : 'default'"
      :described-by="describedBy"
      :placeholder="placeholder"
      :rows="4"
      @update:model-value="emitValue"
    />
    <ScNumberInput
      v-else-if="field.type === 'integer' || field.type === 'float'"
      :id="controlId"
      :model-value="numericValue"
      :decimal-places="field.type === 'integer' ? 0 : undefined"
      :status="field.invalid ? 'error' : 'default'"
      :required="field.required"
      :invalid="field.invalid"
      :described-by="describedBy"
      :placeholder="placeholder"
      @update:model-value="emitValue($event ?? null)"
    />
    <ScInput
      v-else
      :id="controlId"
      :model-value="String(field.inputValue ?? '')"
      :type="field.password ? 'password' : 'text'"
      :autocomplete="field.password ? 'new-password' : undefined"
      :status="field.invalid ? 'error' : 'default'"
      :described-by="describedBy"
      :placeholder="placeholder"
      :required="field.required"
      @update:model-value="emitValue"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, inject } from 'vue';
import NativeColorPicker from '../template/NativeColorPicker.vue';
import ScDateField from '../design-system/ScDateField.vue';
import ScButton from '../design-system/ScButton.vue';
import ScCheckbox from '../design-system/ScCheckbox.vue';
import ScInput from '../design-system/ScInput.vue';
import ScNumberInput from '../design-system/ScNumberInput.vue';
import ScSelect from '../design-system/ScSelect.vue';
import ScTextarea from '../design-system/ScTextarea.vue';
import ScRichText from '../content/ScRichText.vue';
import RestrictedHtmlEditor from '../editor/RestrictedHtmlEditor.vue';
import { presentDeclaredBusinessValue } from '../../app/presentation/businessValuePresentation';
import { useRuntimeTimeZone } from '../../app/runtimeTimeZone';
import type { FormSectionFieldSchema } from '../template/formSection.types';
import {
  ScTaskActionResolverKey,
  type ScTaskActionDescriptor,
} from '../template/taskActionResolver';
import { resolveProfessionalBaseFieldModel, resolveReadonlyEmptyText } from './professionalBaseFieldModel';

const props = defineProps<{
  field: FormSectionFieldSchema;
  controlId: string;
  describedBy?: string;
  placeholder: string;
  hasReadonlyOverride?: boolean;
}>();
const timeZone = useRuntimeTimeZone();

const emit = defineEmits<{
  'update:value': [value: string | number | boolean | null];
}>();

const normalizedType = computed(() => String(props.field.type || '').trim().toLowerCase());

const taskActionResolver = inject(ScTaskActionResolverKey, null);
function taskActionFor(field: FormSectionFieldSchema): ScTaskActionDescriptor | null {
  if (!taskActionResolver) return null;
  return taskActionResolver(field);
}
function taskActionLabel(field: FormSectionFieldSchema): string {
  const action = taskActionFor(field);
  return action ? action.label : '';
}
function taskActionRun(field: FormSectionFieldSchema) {
  const action = taskActionFor(field);
  if (action) void action.run();
}

const model = computed(() => resolveProfessionalBaseFieldModel({
  fieldType: String(props.field.type || ''),
  widget: props.field.widget,
  presentationMode: props.field.presentationMode || 'unscoped',
  renderProfile: props.field.renderProfile || 'unscoped',
  readonly: props.field.readonly,
}));
const normalizedReadonlyValue = computed(() => (
  ['date', 'datetime'].includes(normalizedType.value)
  && String(props.field.value).trim().toLowerCase() === 'false'
    ? ''
    : props.field.value
));
const readonlyText = computed(() => presentDeclaredBusinessValue({
  field: {
    ...(props.field.descriptor || {}),
    name: props.field.name,
    type: normalizedType.value || props.field.descriptor?.type,
    componentKey: props.field.componentKey,
    widget: props.field.widget,
    selection: props.field.descriptor?.selection,
    digits: props.field.digits,
    unit: props.field.unit,
    currencyField: props.field.currencyField,
    currencyLabel: props.field.currencyLabel,
  },
  value: normalizedReadonlyValue.value,
  currencyLabel: props.field.currencyLabel,
  emptyText: resolveReadonlyEmptyText(props.field),
  timeZone: timeZone.value,
}).text);
const readonlyDateTimeValue = computed(() => {
  const value = normalizedReadonlyValue.value;
  return value === null || typeof value === 'undefined' ? '' : String(value);
});
const numericValue = computed(() => {
  if (props.field.inputValue === '' || props.field.inputValue === null || typeof props.field.inputValue === 'undefined') return undefined;
  const value = Number(props.field.inputValue);
  return Number.isFinite(value) ? value : undefined;
});

function emitValue(value: string | number | boolean | null) {
  emit('update:value', value);
}
</script>

<style scoped>
.professional-base-field-control,
.professional-base-field-control :deep(.sc-input) {
  width: 100%;
}

.professional-base-field-control :deep(.sc-input):not(.sc-textarea) {
  box-sizing: border-box;
  height: calc(var(--sc-component-input-height-md) * 1px);
  min-height: calc(var(--sc-component-input-height-md) * 1px);
}

.professional-base-field-control :deep([data-semantic-component='ScDateField']),
.professional-base-field-control :deep([data-semantic-component='ScSelect']),
.professional-base-field-control :deep([data-semantic-component='ScNumberInput']),
.professional-base-field-control :deep([data-semantic-component='ScTextarea']) {
  width: 100%;
}

.professional-base-field-control__textarea {
  box-sizing: border-box;
  width: 100%;
  min-height: 88px;
  padding: var(--sc-space-xs) calc(var(--sc-component-input-padding-x) * 1px);
  color: var(--sc-color-text-primary);
  background: var(--sc-app-input-bg);
  border: 1px solid var(--sc-color-border-default);
  border-radius: var(--sc-component-input-radius);
  font: inherit;
  resize: vertical;
}

.professional-base-field-control__readonly {
  box-sizing: border-box;
  display: grid;
  align-items: center;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  min-height: calc(var(--sc-component-input-height-md) * 1px);
  color: var(--sc-app-text-primary);
  font-size: calc(var(--sc-component-input-font-size) * 1px);
  line-height: var(--sc-product-line-body);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
}

/* A readonly fact that is actually the next business action (下一步办理).
 * Pressable action link so the "当前任务" card is a real entry point.
 * Kept at the readonly weight (400) so the density baseline
 * (form.readonly-weight-uniform) stays green - the click affordance is
 * carried by the link color, underline and pointer cursor instead. */
.professional-base-field-control__readonly--action {
  padding: 0;
  border: 0;
  background: transparent;
  font: inherit;
  color: var(--sc-text-link, var(--sc-app-accent));
  font-weight: 400;
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 2px;
}

.professional-base-field-control__readonly--action:hover {
  opacity: 0.8;
}

.professional-base-field-control__readonly--action:focus-visible {
  outline: 2px solid var(--sc-app-accent);
  outline-offset: 2px;
  border-radius: 2px;
}

.professional-base-field-control[data-professional-field-type='integer'] :deep(.sc-input),
.professional-base-field-control[data-professional-field-type='float'] :deep(.sc-input),
.professional-base-field-control[data-professional-field-type='integer'] .professional-base-field-control__readonly,
.professional-base-field-control[data-professional-field-type='float'] .professional-base-field-control__readonly {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.professional-base-field-control[data-professional-field-type='date'] :deep(.sc-input),
.professional-base-field-control[data-professional-field-type='datetime'] :deep(.sc-input),
.professional-base-field-control[data-professional-field-type='date'] .professional-base-field-control__readonly,
.professional-base-field-control[data-professional-field-type='datetime'] .professional-base-field-control__readonly {
  font-variant-numeric: tabular-nums;
}
</style>
