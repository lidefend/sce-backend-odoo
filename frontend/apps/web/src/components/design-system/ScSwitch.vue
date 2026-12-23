<template>
  <TDesignSwitch
    v-bind="{ ...semanticPrimitiveIdentity('ScSwitch'), ...$attrs }"
    data-focus-ring-owner="global"
    role="switch"
    :tabindex="disabled ? -1 : 0"
    :aria-checked="Boolean(modelValue)"
    :aria-disabled="disabled || undefined"
    :value="modelValue"
    :disabled="disabled"
    @keydown.space.prevent="toggleFromKeyboard"
    @keydown.enter.prevent="toggleFromKeyboard"
    @change="emit('update:modelValue', Boolean($event))"
  ><slot /></TDesignSwitch>
</template>

<script setup lang="ts">
import { TDesignSwitch } from './tdesignPrimitiveBridge';
import { semanticPrimitiveIdentity } from './primitiveAdapter';

defineOptions({ inheritAttrs: false });
const props = defineProps<{ modelValue?: boolean; disabled?: boolean }>();
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>();

function toggleFromKeyboard(event: KeyboardEvent) {
  if (event.repeat || props.disabled) return;
  emit('update:modelValue', !props.modelValue);
}
</script>
