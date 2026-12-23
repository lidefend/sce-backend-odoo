<template>
  <TDesignUpload
    v-bind="{ ...semanticPrimitiveIdentity('ScUpload'), ...$attrs }"
    data-focus-ring-owner="global"
    :files="files"
    :disabled="disabled"
    :accept="accept"
    @change="emit('change', $event)"
  >
    <template v-if="$slots.default" #default><slot /></template>
  </TDesignUpload>
</template>
<script setup lang="ts">import { TDesignUpload } from './tdesignPrimitiveBridge'; import { semanticPrimitiveIdentity } from './primitiveAdapter'; defineOptions({ inheritAttrs:false }); defineProps<{files?:unknown[]; disabled?:boolean; accept?:string}>(); const emit=defineEmits<{ change:[value:unknown] }>();</script>
