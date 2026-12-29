<template>
  <ScDialog
    :open="open"
    :title="title"
    panel-class="contract-reason-dialog"
    data-contract-reason-dialog="true"
    data-dialog-purpose="action-reason"
    @close="settle(null)"
  >
    <ScFormField
      field-key="action-reason"
      :label="label"
      :required="!optional"
      :help="help"
    >
      <template #default="{ controlId, describedBy }">
        <ScTextarea
          :id="controlId"
          ref="reasonRef"
          v-model="reason"
          :rows="3"
          :required="!optional"
          :described-by="describedBy"
          @keydown.ctrl.enter.prevent="submit"
          @keydown.meta.enter.prevent="submit"
        />
      </template>
    </ScFormField>
    <template #actions>
      <ScButton variant="ghost" @click="settle(null)">{{ cancelLabel }}</ScButton>
      <ScButton variant="primary" :disabled="!optional && !reason.trim()" @click="submit">{{ submitLabel }}</ScButton>
    </template>
  </ScDialog>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue';
import ScButton from '../design-system/ScButton.vue';
import ScDialog from '../design-system/ScDialog.vue';
import ScFormField from '../design-system/ScFormField.vue';
import ScTextarea from '../design-system/ScTextarea.vue';
import type { ReasonPresentation } from '../../app/contract/actionPrompt';

const open = ref(false);
const optional = ref(false);
const title = ref('');
const label = ref('');
const help = ref('');
const submitLabel = ref('');
const cancelLabel = ref('');
const reason = ref('');
const reasonRef = ref<InstanceType<typeof ScTextarea> | null>(null);
let pendingResolve: ((value: string | null) => void) | null = null;
let trigger: HTMLElement | null = null;
let promptOwner: object | undefined;

function request(input: ReasonPresentation, owner?: object) {
  if (pendingResolve) return Promise.resolve(null);
  promptOwner = owner;
  trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  optional.value = input.optional === true;
  title.value = input.title;
  label.value = input.label;
  help.value = input.help;
  submitLabel.value = input.submitLabel;
  cancelLabel.value = input.cancelLabel;
  reason.value = '';
  open.value = true;
  void nextTick(() => reasonRef.value?.focus());
  return new Promise<string | null>((resolve) => {
    pendingResolve = resolve;
  });
}

function submit() {
  const value = reason.value.trim();
  if (!value && !optional.value) return;
  settle(value);
}

function complete(value: string | null) {
  const resolve = pendingResolve;
  const focusTarget = trigger;
  pendingResolve = null;
  promptOwner = undefined;
  trigger = null;
  open.value = false;
  resolve?.(value);
  return focusTarget;
}

async function settle(value: string | null) {
  const focusTarget = complete(value);
  await nextTick();
  focusTarget?.focus();
}

function dismiss(owner?: object) {
  if (owner && owner !== promptOwner) return;
  complete(null);
}

onBeforeUnmount(() => dismiss());
defineExpose({ request, dismiss });
</script>
