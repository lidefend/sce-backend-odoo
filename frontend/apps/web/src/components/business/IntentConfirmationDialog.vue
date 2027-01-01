<template>
  <ScDialog
    :open="open"
    :title="confirmationLabel"
    :description="message"
    close-label="取消操作"
    panel-class="intent-confirmation"
    data-professional-workflow-component="confirm-dialog"
    data-dialog-purpose="intent-confirmation"
    :data-state="open ? 'open' : 'closed'"
    @close="settle(false)"
  >
    <p v-if="selectedCount !== undefined">本次勾选了 {{ selectedCount }} 条列表记录。</p>
    <template #actions>
      <ScButton variant="ghost" autofocus @click="settle(false)">{{ choices?.cancel || '取消' }}</ScButton>
      <ScButton variant="primary" @click="settle(true)">{{ choices?.confirm || confirmationLabel }}</ScButton>
    </template>
  </ScDialog>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue';
import ScButton from '../design-system/ScButton.vue';
import ScDialog from '../design-system/ScDialog.vue';

const open = ref(false);
const confirmationLabel = ref('确认操作');
const message = ref('');
const choices = ref<{ cancel: string; confirm: string }>();
const selectedCount = ref<number>();
let pendingResolve: ((confirmed: boolean) => void) | null = null;
let trigger: HTMLElement | null = null;
let promptOwner: object | undefined;

function confirm(input: { actionLabel: string; message: string; choices?: { cancel: string; confirm: string }; selectedCount?: number }, owner?: object) {
  if (pendingResolve) return Promise.resolve(false);
  promptOwner = owner;
  trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const label = input.actionLabel?.trim() || '操作';
  confirmationLabel.value = label.startsWith('确认') ? label : `确认${label}`;
  choices.value = input.choices;
  selectedCount.value = input.selectedCount;
  message.value = input.message || '该操作执行后将立即生效，请确认是否继续。';
  open.value = true;
  return new Promise<boolean>((resolve) => { pendingResolve = resolve; });
}

function complete(confirmed: boolean) {
  const resolve = pendingResolve;
  const focusTarget = trigger;
  pendingResolve = null;
  promptOwner = undefined;
  trigger = null;
  open.value = false;
  resolve?.(confirmed);
  return focusTarget;
}

async function settle(confirmed: boolean) {
  const focusTarget = complete(confirmed);
  await nextTick();
  if (document.activeElement === document.body) focusTarget?.focus();
}

function cancel(owner?: object) {
  if (owner && owner !== promptOwner) return;
  complete(false);
}

onBeforeUnmount(() => cancel());
defineExpose({ confirm, cancel });
</script>
