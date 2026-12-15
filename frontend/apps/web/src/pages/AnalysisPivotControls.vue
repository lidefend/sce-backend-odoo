<template>
  <ScNativeDisclosure class="pivot-controls" :title="labels.pivotLayout" data-analysis-pivot-controls>
    <form class="pivot-form" @submit.prevent="apply">
      <div v-if="canEditAxes" class="pivot-axes">
        <fieldset v-for="axis in axes" :key="axis" :data-pivot-dimensions="axis">
          <legend>{{ axis === 'row' ? labels.rowGroup : labels.columnGroup }}</legend>
          <ol v-if="draftAxes[axis].length" class="pivot-axis-fields">
            <li v-for="(name, index) in draftAxes[axis]" :key="name" :data-pivot-dimension="name">
              <span>{{ dimensionLabels[name] }}</span>
              <ScButton type="button" size="small" variant="ghost"
                :aria-label="axisActionLabel(labels.moveUp, name)" :disabled="index === 0"
                @click="moveDimension(axis, index, -1)"
              ><ScIcon name="chevron-up" :size="14" /></ScButton>
              <ScButton type="button" size="small" variant="ghost"
                :aria-label="axisActionLabel(labels.moveDown, name)" :disabled="index === draftAxes[axis].length - 1"
                @click="moveDimension(axis, index, 1)"
              ><ScIcon name="chevron-down" :size="14" /></ScButton>
              <ScButton type="button" size="small" variant="ghost"
                :aria-label="axisActionLabel(labels.removeDimension, name)"
                @click="draftAxes[axis].splice(index, 1)"
              >{{ labels.removeDimension }}</ScButton>
            </li>
          </ol>
          <ScNativeSelect :data-pivot-add-dimension="axis" :aria-label="labels.addDimension"
            :disabled="!remainingDimensions.length" :value="''" @change="addDimension(axis, $event)">
            <option value="">{{ labels.addDimension }}</option>
            <option v-for="field in remainingDimensions" :key="field.name" :value="field.name">{{ field.label }}</option>
          </ScNativeSelect>
        </fieldset>
      </div>
      <fieldset class="pivot-measures">
        <legend>{{ labels.measure }}</legend>
        <ScCheckbox v-for="field in options.measures" :key="field.name" :label="field.label"
          :checked="draftMeasures.includes(field.name)" :data-pivot-measure="field.name"
          @change="selectMeasure(field.name, $event)" />
      </fieldset>
      <div class="pivot-actions">
        <ScButton type="submit" size="small" :disabled="!draftMeasures.length || (!axesChanged && !measuresChanged)">
          {{ labels.applyLayout }}
        </ScButton>
        <ScButton v-if="customized" type="button" size="small" variant="secondary" @click="emit('reset')">
          {{ labels.resetLayout }}
        </ScButton>
      </div>
    </form>
  </ScNativeDisclosure>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScCheckbox from '../components/design-system/ScCheckbox.vue';
import ScIcon from '../components/design-system/ScIcon.vue';
import ScNativeDisclosure from '../components/design-system/ScNativeDisclosure.vue';
import ScNativeSelect from '../components/design-system/ScNativeSelect.vue';
import type { PivotAxes, PivotAxis, PivotEdit, PivotOptions } from '../app/contracts/actionViewAnalysisContract';

const props = defineProps<{
  options: PivotOptions;
  measures: string[];
  axisLocked: boolean;
  customized: boolean;
  labels: {
    pivotLayout: string; rowGroup: string; columnGroup: string; measure: string; addDimension: string;
    moveUp: string; moveDown: string; removeDimension: string; applyLayout: string; resetLayout: string;
  };
}>();
const emit = defineEmits<{ apply: [edit: PivotEdit]; reset: [] }>();
const axes = ['row', 'column'] as const;
const draftAxes = ref<PivotAxes>({ row: [], column: [] });
const draftMeasures = ref<string[]>([]);

watch(() => [props.options, props.measures] as const, ([options, measures]) => {
  draftAxes.value = { row: [...options.axes.row], column: [...options.axes.column] };
  draftMeasures.value = [...measures];
}, { immediate: true });

const dimensionLabels = computed(() => Object.fromEntries(props.options.dimensions.map(({ name, label }) => [name, label])));
const canEditAxes = computed(() => !props.axisLocked
  && axes.every((axis) => props.options.axes[axis].every((name) => Object.hasOwn(dimensionLabels.value, name))));
const remainingDimensions = computed(() =>
  props.options.dimensions.filter(({ name }) => !draftAxes.value.row.includes(name) && !draftAxes.value.column.includes(name)),
);
const axesChanged = computed(() => canEditAxes.value
  && axes.some((axis) => JSON.stringify(draftAxes.value[axis]) !== JSON.stringify(props.options.axes[axis])));
const measuresChanged = computed(() => draftMeasures.value.length !== props.measures.length
  || props.measures.some((name) => !draftMeasures.value.includes(name)));

function axisActionLabel(action: string, name: string): string {
  return `${action} ${dimensionLabels.value[name]}`;
}

function addDimension(axis: PivotAxis, event: Event) {
  const select = event.target as HTMLSelectElement;
  if (remainingDimensions.value.some(({ name }) => name === select.value)) draftAxes.value[axis].push(select.value);
  select.value = '';
}

function moveDimension(axis: PivotAxis, index: number, step: number) {
  const fields = draftAxes.value[axis];
  const target = index + step;
  if (target < 0 || target >= fields.length) return;
  const [field] = fields.splice(index, 1);
  fields.splice(target, 0, field);
}

function selectMeasure(name: string, checked: boolean) {
  draftMeasures.value = checked ? [...draftMeasures.value, name] : draftMeasures.value.filter((item) => item !== name);
}

function apply() {
  if (!draftMeasures.value.length) return;
  const edit: PivotEdit = {};
  if (axesChanged.value) edit.axes = { row: [...draftAxes.value.row], column: [...draftAxes.value.column] };
  if (measuresChanged.value) edit.measures = [...draftMeasures.value];
  if (edit.axes || edit.measures) emit('apply', edit);
}
</script>

<style scoped>
.pivot-form { display: grid; gap: 12px; margin-top: 8px; }
.pivot-axes { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); gap: 12px; }
.pivot-form fieldset { border: 1px solid var(--sc-border-secondary); border-radius: 6px; margin: 0; min-width: 0; padding: 8px 12px; }
.pivot-axis-fields { display: grid; gap: 4px; list-style: none; padding: 0; margin: 0 0 8px; }
.pivot-axis-fields li, .pivot-measures, .pivot-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 12px; }
.pivot-axis-fields li > span { flex: 1 1 8em; }
</style>
