<template>
  <ScButton v-if="cameraAvailable" type="button" variant="ghost" size="small" :disabled="disabled" @click="start">
    扫描条码
  </ScButton>
  <ScDialog :open="open" title="扫描条码" @close="close">
    <video ref="preview" class="native-barcode-preview" muted playsinline aria-label="条码相机预览" />
    <ScInlineState v-if="error" state="error" :label="error" />
  </ScDialog>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import type { IScannerControls } from '@zxing/browser';
import ScButton from '../design-system/ScButton.vue';
import ScDialog from '../design-system/ScDialog.vue';
import ScInlineState from '../design-system/ScInlineState.vue';

const props = defineProps<{ disabled?: boolean }>();
const emit = defineEmits<{ scan: [value: string] }>();
const preview = ref<HTMLVideoElement | null>(null);
const open = ref(false);
const error = ref('');
const cameraAvailable = typeof navigator !== 'undefined' && Boolean(navigator.mediaDevices?.getUserMedia);
let generation = 0;
let controls: IScannerControls | undefined;

function close() {
  generation += 1;
  controls?.stop();
  controls = undefined;
  open.value = false;
}

async function start() {
  if (open.value || props.disabled || !cameraAvailable) return;
  const scan = ++generation;
  error.value = '';
  open.value = true;
  try {
    const { BrowserMultiFormatReader } = await import('@zxing/browser');
    await nextTick();
    if (scan !== generation || !preview.value) return;
    const reader = new BrowserMultiFormatReader();
    const scanner = await reader.decodeFromConstraints(
      { video: { facingMode: { ideal: 'environment' } }, audio: false },
      preview.value,
      (result, _error, session) => {
        const code = result?.getText().trim();
        if (!code || scan !== generation) return;
        session.stop();
        controls = undefined;
        close();
        emit('scan', code);
      },
    );
    if (scan !== generation) scanner.stop();
    else controls = scanner;
  } catch {
    if (scan === generation) error.value = '无法启动条码相机。请检查权限，或在关系字段中输入条码。';
  }
}

watch(() => props.disabled, (disabled) => { if (disabled && open.value) close(); });
onBeforeUnmount(close);
</script>

<style scoped>
.native-barcode-preview { display: block; width: 100%; max-height: 50vh; }
</style>
