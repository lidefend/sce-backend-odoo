<template>
  <span
    v-if="readonly"
    class="native-color-picker__value"
    data-semantic-component="NativeColorPicker"
  >
    <span v-if="selected" class="native-color-picker__swatch" :data-color="selected.id" aria-hidden="true" />
    {{ selected?.label ?? value }}
  </span>
  <div
    v-else
    :id="controlId"
    class="native-color-picker"
    data-semantic-component="NativeColorPicker"
    role="group"
    :aria-label="label"
    :aria-describedby="describedBy"
    :aria-invalid="invalid || undefined"
  >
    <ScButton
      v-for="color in colors"
      :key="color.id"
      type="button"
      variant="ghost"
      size="small"
      :disabled="disabled"
      :aria-label="color.label"
      :aria-pressed="selected?.id === color.id"
      :title="color.label"
      @click="$emit('update:value', color.id)"
    >
      <span class="native-color-picker__swatch" :data-color="color.id" aria-hidden="true" />
    </ScButton>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import ScButton from '../design-system/ScButton.vue';

const props = defineProps<{
  value: unknown;
  controlId?: string;
  label: string;
  readonly?: boolean;
  disabled?: boolean;
  describedBy?: string;
  invalid?: boolean;
}>();

defineEmits<{ 'update:value': [value: number] }>();

// Ordinals are the Odoo 17 ColorList wire values, including 0 for no color.
const colors = ['无颜色', '红色', '橙色', '黄色', '青色', '紫色', '杏色', '蓝绿色', '蓝色', '莓红色', '绿色', '紫罗兰色']
  .map((label, id) => ({ label, id }));
const selected = computed(() => {
  if (props.value === false || props.value === null || props.value === undefined || props.value === '') return colors[0];
  return colors.find((color) => String(color.id) === String(props.value));
});
</script>

<style scoped>
.native-color-picker,
.native-color-picker__value {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

.native-color-picker__swatch {
  display: inline-block;
  width: 16px;
  height: 16px;
  border: 1px solid var(--sc-app-border);
  border-radius: 50%;
}

.native-color-picker__swatch[data-color='1'] { background-color: #f06050; }
.native-color-picker__swatch[data-color='2'] { background-color: #f4a460; }
.native-color-picker__swatch[data-color='3'] { background-color: #f7cd1f; }
.native-color-picker__swatch[data-color='4'] { background-color: #6cc1ed; }
.native-color-picker__swatch[data-color='5'] { background-color: #814968; }
.native-color-picker__swatch[data-color='6'] { background-color: #eb7e7f; }
.native-color-picker__swatch[data-color='7'] { background-color: #2c8397; }
.native-color-picker__swatch[data-color='8'] { background-color: #475577; }
.native-color-picker__swatch[data-color='9'] { background-color: #d6145f; }
.native-color-picker__swatch[data-color='10'] { background-color: #30c381; }
.native-color-picker__swatch[data-color='11'] { background-color: #9365b8; }
[aria-pressed='true'] .native-color-picker__swatch {
  outline: 2px solid var(--sc-app-text-primary);
  outline-offset: 2px;
}
</style>
