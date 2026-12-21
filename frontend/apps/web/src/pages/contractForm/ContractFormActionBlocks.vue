<template>
  <section v-if="bodyActions.length && !isIntakeCreateMode && !suppressBodyActionsGate" class="block" data-form-body-action-block="body-actions">
    <h3>可执行操作</h3>
    <div class="chips">
      <ScButton
        v-for="action in bodyActions"
        :key="`body-${action.key}`"
        variant="secondary"
        :disabled="busy || !action.enabled"
        :title="action.hint"
        @click="$emit('run-action', action)"
      >
        {{ action.label }}<template v-if="showHud"> · {{ action.kind }}</template>
      </ScButton>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import type { ContractAction } from './types';
import ScButton from '../../components/design-system/ScButton.vue';

const props = defineProps<{
  bodyActions: ContractAction[];
  isIntakeCreateMode: boolean;
  useNativeFormTree: boolean;
  /** Body actions close only when their actions have a proven carrier. */
  suppressBodyActions?: boolean;
  busy: boolean;
  showHud: boolean;
}>();

// The placeholders close only on an explicit carrier proof, so an unset proof
// never silently closes an action entry.
const suppressBodyActionsGate = computed(
  () => props.suppressBodyActions ?? false,
);

defineEmits<{
  'run-action': [action: ContractAction];
}>();
</script>

<style scoped src="./ContractFormActionBlocks.css"></style>
