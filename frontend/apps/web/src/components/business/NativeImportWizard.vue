<template>
  <ScDialog
    v-if="contract && labels"
    :open="visible"
    :busy="busy"
    :title="labels.title"
    :close-label="completed ? labels.done_label : labels.cancel_label"
    :dismissible="!executing"
    panel-class="native-import-wizard" data-dialog-purpose="native-import" @close="cancel">
    <template v-if="completed">
      <h3>{{ labels.result_label }}</h3>
      <template v-if="completed.kind === 'committed'">
        <p v-if="completed.deduplicated">相同导入请求已处理。</p>
        <p>{{ labels.imported_label }}：{{ completed.importedCount }}</p>
        <p v-if="completed.ids.length">{{ labels.record_ids_label }}：{{ completed.ids.join(', ') }}</p>
        <p v-if="completed.restricted">部分导入记录当前不可读取。</p>
      </template>
      <p v-else role="status">服务端已返回，但导入结果无法核对，请刷新列表后检查。</p>
    </template>
    <template v-else>
    <div v-if="templates.length"><p>{{ labels.templates_label }}</p>
      <a v-for="item in templates" :key="item.template" :href="item.template" :download="item.file_name || ''">{{ item.label }}</a>
    </div>
    <ScButton v-if="updateExport?.enabled" :disabled="busy" @click="exportUpdateFile">{{ updateExport.label }}</ScButton>
    <ScFileField
      :key="session"
      :accept="labels.file_accept"
      :choose-label="labels.choose_file_label"
      :empty-label="labels.empty_file_label" :disabled="busy || retryPending" @change="selectFile" />
    <ScDisclosure :title="labels.options_label" :disabled="busy || retryPending">
      <div v-for="field in optionFields" :key="field.name" class="native-import-wizard__column">
        <ScCheckbox
          v-if="field.type === 'boolean'"
          :checked="Boolean(options[field.name])"
          :disabled="busy || retryPending" @update:checked="changeOption(field.name, $event)">{{ field.label }}</ScCheckbox>
        <template v-else><label :for="`import-option-${field.name}`">{{ field.label }}</label>
          <ScInput
            :id="`import-option-${field.name}`"
            :model-value="String(options[field.name] ?? '')"
            :disabled="busy || retryPending" @update:model-value="changeOption(field.name, $event)" /></template>
      </div>
    </ScDisclosure>
    <ScButton :disabled="busy || retryPending || !selectedFile" @click="inspect">{{ labels.preview_action_label }}</ScButton>
    <p>{{ labels.file_label }}：{{ contract.file_name }} · {{ labels.row_count_label }}：{{ contract.file_length }}</p>
    <div class="native-import-wizard__mapping">
      <div v-for="(header, index) in contract.headers" :key="index" class="native-import-wizard__column" :data-import-column="index">
        <label :for="`native-import-column-${index}`">{{ labels.column_label }}：{{ header }}</label>
        <ScSelect
          :id="`native-import-column-${index}`"
          :model-value="mapping[index] || ''"
          :options="fieldOptions"
          :disabled="busy || retryPending" :aria-label="`${labels.field_label}：${header}`" @update:model-value="changeMapping(index, $event)" />
        <small>{{ labels.preview_label }}</small>
        <ul><li v-for="(value, row) in contract.preview[index] || []" :key="row">{{ value }}</li></ul>
      </div>
    </div>
    </template>
    <p v-if="message" role="status">{{ message }}</p>
    <ul v-if="messages.length" role="alert"><li v-for="(item, index) in messages" :key="index"><strong v-if="item.row_label">{{ item.row_label }}：</strong>{{ item.message }}</li></ul>
    <template #actions>
      <ScButton v-if="completed" variant="primary" @click="settle(completed)">{{ labels.done_label }}</ScButton>
      <template v-else>
      <ScButton variant="ghost" :disabled="executing" @click="cancel">{{ labels.cancel_label }}</ScButton>
      <ScButton variant="secondary" :disabled="busy || retryPending || !inspected" @click="validate">{{ labels.validate_label }}</ScButton>
      <ScButton variant="primary" :disabled="busy || !validated" @click="execute">{{ retryPending ? '重试原导入' : labels.execute_label }}</ScButton>
      </template>
    </template>
  </ScDialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import { exportRecordsCsv, importRecords, type ApiDataImportContract, type NativeImportField } from '../../api/data';
import { ApiError } from '../../api/client';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { fileToBase64 } from '../../api/files';
import { contractGapError } from '../../app/contract/contractGap';
import { onContextEpochChange } from '../../app/contextEpoch';
import {
  createNativeImportRequestOwner,
  matchesNativeImportResponse,
  nativeImportExecutions,
  resolveNativeImportExecution,
  resolveNativeImportPolicy,
  type NativeImportCompletion,
  type NativeImportOpenRequest,
  type NativeImportRequestTicket,
} from '../../app/action_runtime/nativeImportLifecycle';
import ScDialog from '../design-system/ScDialog.vue';
import ScButton from '../design-system/ScButton.vue';
import ScSelect from '../design-system/ScSelect.vue';
import ScFileField from '../design-system/ScFileField.vue';
import ScInput from '../design-system/ScInput.vue';
import ScCheckbox from '../design-system/ScCheckbox.vue';
import ScDisclosure from '../design-system/ScDisclosure.vue';

const visible = ref(false);
const session = ref(0);
const selectedFile = ref<File | null>(null);
const inspected = ref(false);
const completed = shallowRef<NativeImportCompletion | null>(null);
const updateExport = ref<ApiDataImportContract['update_export']>();
const templates = ref<NonNullable<ApiDataImportContract['native_templates']>>([]);
const optionFields = ref<NonNullable<ApiDataImportContract['option_fields']>>([]);
const options = ref<Record<string, unknown>>({});
const inputContext = shallowRef<NativeImportOpenRequest | null>(null);
const busy = ref(false);
const executing = ref(false);
const retryPending = ref(false);
const validated = ref(false);
const contract = ref<ApiDataImportContract | null>(null);
const mapping = ref<Array<string | false>>([]);
const message = ref('');
const messages = ref<ApiDataImportContract['messages']>([]);
const labels = computed(() => contract.value?.wizard);
let request: Parameters<typeof importRecords>[0] | null = null;
let resolveResult: ((result: NativeImportCompletion | null) => void) | null = null;
const lifecycle = createNativeImportRequestOwner();
let activeToken: NativeImportRequestTicket | null = null;
const fieldOptions = computed(() => {
  const options = [{ value: '', label: labels.value?.ignore_label || '' }];
  function visit(fields: NativeImportField[], path: string[], names: string[]) {
    for (const field of fields) {
      const identity = [...path, field.id];
      const titles = [...names, field.string];
      options.push({ value: identity.join('/'), label: titles.join(' / ') });
      if (field.fields?.length) visit(field.fields, identity, titles);
    }
  }
  visit(contract.value?.native_fields || [], [], []);
  return options;
});
function requireNativeContract(value: ApiDataImportContract) {
  const keys = ['title', 'file_label', 'row_count_label', 'column_label', 'field_label', 'preview_label',
    'ignore_label', 'validate_label', 'execute_label', 'cancel_label', 'valid_label', 'mapping_changed_label',
    'choose_file_label', 'empty_file_label', 'preview_action_label', 'options_label', 'templates_label',
    'file_accept', 'done_label', 'result_label', 'imported_label', 'record_ids_label'];
  if (value.wizard?.schema !== 'native_import.v1' || value.wizard.authority !== 'base_import.import'
    || !Array.isArray(value.native_fields) || !value.native_fields.length
    || keys.some(key => !value.wizard?.[key])) {
    throw contractGapError({ kind: 'contract_defect', missing: 'native_import.v1',
      requiredDeclarationLayer: 'P0:smart_core:base_import' }, '原生导入向导契约不完整');
  }
}
function canSend(token: NativeImportRequestTicket) {
  return lifecycle.isCurrent(token) && inputContext.value?.canRequest() === true;
}
function requirePhase(
  result: ApiDataImportContract, model: string, phase: 'describe' | 'inspect' | 'validate', fileDigest?: string,
) {
  if (!matchesNativeImportResponse(result, model, phase, fileDigest)) {
    throw contractGapError({ kind: 'contract_defect', missing: `api.data.import.${phase}.response_identity`,
      requiredDeclarationLayer: 'P0:smart_core:api.data.import' }, '导入响应与当前请求不一致。');
  }
}
function requireImportPolicy(result: ApiDataImportContract, input: NativeImportOpenRequest) {
  if (resolveNativeImportPolicy(result.idempotency_policy)?.schema !== input.policy.schema) {
    throw contractGapError({ kind: 'contract_defect', missing: 'api.data.import.idempotency_policy',
      requiredDeclarationLayer: 'P0:smart_core:api.data.import' }, '导入向导的执行协议与当前列表不一致。');
  }
}
async function open(input: NativeImportOpenRequest): Promise<NativeImportCompletion | null> {
  if (activeToken || !input.canRequest()) return null;
  const token = lifecycle.begin(input.ownsOperation);
  activeToken = token;
  completed.value = null;
  inputContext.value = input;
  busy.value = true;
  try {
    const described = await importRecords({ model: input.model, fileName: '', fileBase64: '',
      context: input.context, phase: 'describe', dryRun: true, signal: token.signal });
    if (!canSend(token)) return null;
    requirePhase(described, input.model, 'describe');
    requireImportPolicy(described, input);
    requireNativeContract(described);
    if (!described.option_fields?.length || !described.native_options) {
      throw contractGapError({ kind: 'contract_defect', missing: 'native_import.option_fields',
        requiredDeclarationLayer: 'P0:smart_core:base_import' }, '原生导入解析选项契约缺失');
    }
    if (!described.update_export || typeof described.update_export.enabled !== 'boolean'
      || described.update_export.import_compatible !== true || !described.update_export.fields.length
      || !described.update_export.label || !described.update_export.empty_label) {
      throw contractGapError({ kind: 'contract_defect', missing: 'native_import.update_export',
        requiredDeclarationLayer: 'P0:smart_core:base_import' }, '原生导入更新标识契约缺失');
    }
    updateExport.value = described.update_export;
    request = null; selectedFile.value = null; session.value += 1;
    inspected.value = false;
    contract.value = described; mapping.value = [];
    templates.value = described.native_templates || [];
    optionFields.value = described.option_fields; options.value = { ...described.native_options };
    messages.value = []; message.value = ''; validated.value = false; visible.value = true;
    return new Promise(resolve => { resolveResult = resolve; });
  } catch (error) {
    if (!canSend(token)) return null;
    settle(null);
    throw error;
  } finally {
    if (activeToken === token) {
      if (!canSend(token)) settle(null);
      else busy.value = false;
    }
  }
}
async function exportUpdateFile() {
  const token = activeToken;
  const input = inputContext.value;
  const exportSpec = updateExport.value;
  if (!token || !canSend(token) || busy.value || !input || !exportSpec?.enabled) return;
  busy.value = true; message.value = '';
  try {
    const result = await exportRecordsCsv({ model: input.model, context: input.context,
      fields: exportSpec.fields, importCompatible: exportSpec.import_compatible,
      signal: token.signal });
    if (!canSend(token)) return;
    if (!result.count) { message.value = exportSpec.empty_label; return; }
    const link = document.createElement('a');
    link.href = `data:${result.mime_type};base64,${result.content_b64}`;
    link.download = result.file_name; link.click();
  } catch (error) {
    if (canSend(token)) message.value = error instanceof Error ? error.message : String(error);
  } finally {
    if (activeToken === token) busy.value = false;
  }
}
function invalidatePreview() {
  inspected.value = false; validated.value = false; mapping.value = [];
  messages.value = []; message.value = '';
  if (contract.value) contract.value = { ...contract.value, headers: [], preview: [], file_length: 0 };
}
function selectFile(files: File[]) {
  if (busy.value || retryPending.value) return;
  selectedFile.value = files[0] || null; request = null; invalidatePreview();
}
function changeOption(name: string, value: unknown) {
  if (busy.value || retryPending.value) return;
  options.value[name] = value; invalidatePreview();
}
async function inspect() {
  const token = activeToken;
  const file = selectedFile.value;
  const input = inputContext.value;
  if (!token || !canSend(token) || busy.value || retryPending.value || !file || !input) return;
  busy.value = true; invalidatePreview();
  try {
    const { data, mimetype } = await fileToBase64(file);
    if (!canSend(token)) return;
    request = { model: input.model, fileName: file.name, fileBase64: data, fileType: mimetype,
      context: input.context };
    const result = await importRecords({
      ...request, phase: 'inspect', dryRun: true, options: options.value, signal: token.signal,
    });
    if (!canSend(token)) return;
    requirePhase(result, input.model, 'inspect');
    requireImportPolicy(result, input);
    requireNativeContract(result);
    if (!result.file_digest) {
      throw contractGapError({ kind: 'contract_defect', missing: 'api.data.import.inspect.file_digest',
        requiredDeclarationLayer: 'P0:smart_core:api.data.import' }, '导入预览缺少文件摘要。');
    }
    contract.value = result; mapping.value = [...result.mapping];
    options.value = { ...result.native_options }; inspected.value = true;
  } catch (error) {
    if (canSend(token)) message.value = error instanceof Error ? error.message : String(error);
  } finally {
    if (activeToken === token) busy.value = false;
  }
}
function changeMapping(index: number, value: string | number) {
  if (busy.value || retryPending.value) return;
  mapping.value[index] = String(value || '') || false;
  validated.value = false; messages.value = []; message.value = labels.value?.mapping_changed_label || '';
}
async function run(phase: 'validate' | 'execute') {
  const token = activeToken;
  const input = inputContext.value;
  const fileDigest = contract.value?.file_digest;
  if (!token || !canSend(token) || !input || !request || !contract.value || !fileDigest || !inspected.value
    || busy.value || completed.value || (phase === 'execute' ? !validated.value : retryPending.value)) return;
  const { model, fileName, fileType, context = {} } = request;
  const fields = [...mapping.value];
  const columns = [...contract.value.headers];
  const parserOptions = canonicalIntentRequestValue(options.value) as Record<string, unknown>;
  const attempt = phase === 'execute'
    ? nativeImportExecutions.begin({ model, context, fileDigest, fileName, fileType, fields, columns, options: parserOptions }, input.policy)
    : null;
  busy.value = true; message.value = ''; messages.value = []; validated.value = false;
  executing.value = Boolean(attempt);
  try {
    const result = await importRecords({ ...request, fields, columns, phase, dryRun: !attempt, options: parserOptions,
      idempotencyKey: attempt?.key, signal: token.signal });
    if (attempt) {
      const outcome = resolveNativeImportExecution(result, model, fileDigest, attempt.key);
      if (outcome.kind !== 'unverified') attempt.settle();
      if (!lifecycle.isCurrent(token)) return;
      retryPending.value = false;
      if (outcome.kind === 'rejected' || (outcome.kind === 'committed' && !outcome.restricted && !outcome.deduplicated)) {
        messages.value = result.messages || [];
      }
      if (outcome.kind !== 'rejected') completed.value = outcome;
      else if (!messages.value.length) message.value = '导入执行被拒绝，请检查文件和字段映射。';
      return;
    }
    if (!canSend(token)) return;
    requirePhase(result, model, 'validate', fileDigest);
    requireImportPolicy(result, input);
    if (JSON.stringify(result.mapping) !== JSON.stringify(fields)) {
      throw contractGapError({ kind: 'contract_defect', missing: 'api.data.import.validate.mapping',
        requiredDeclarationLayer: 'P0:smart_core:api.data.import' }, '导入校验结果与当前字段映射不一致。');
    }
    messages.value = result.messages || [];
    validated.value = result.valid === true && result.error_count === 0;
    if (validated.value) message.value = labels.value?.valid_label || '';
    else if (!messages.value.length) message.value = '导入校验未通过。';
  } catch (error) {
    if (!lifecycle.isCurrent(token)) return;
    if (attempt) {
      const reason = error instanceof ApiError ? error.reasonCode : undefined;
      if (reason === input.policy.conflict_reason) {
        retryPending.value = false;
        completed.value = { kind: 'unverified' };
        message.value = '原导入的执行键与服务端请求身份冲突，请先核对导入记录。';
        return;
      }
      const uncertain = !(error instanceof ApiError) || error.status <= 0 || error.status >= 500
        || reason === input.policy.in_flight_reason;
      if (uncertain) {
        retryPending.value = true;
        validated.value = true;
        message.value = '导入结果尚未确认。可重试原导入以查询同一次执行的结果。';
        return;
      }
      retryPending.value = false;
    }
    message.value = error instanceof Error ? error.message : String(error);
  } finally {
    if (activeToken === token) {
      busy.value = false;
      executing.value = false;
    }
  }
}
function validate() { return run('validate'); }
function execute() { return run('execute'); }
function settle(result: NativeImportCompletion | null) {
  const hadActiveSession = Boolean(activeToken || resolveResult);
  activeToken = null;
  if (hadActiveSession) lifecycle.invalidate(result ? 'settled' : 'closed');
  visible.value = false;
  selectedFile.value = null;
  request = null;
  inputContext.value = null;
  busy.value = false;
  executing.value = false;
  retryPending.value = false;
  const resolve = resolveResult; resolveResult = null; resolve?.(result);
}
function cancel() {
  if (executing.value) return;
  settle(completed.value);
}
function dismiss() {
  if (activeToken) settle(null);
}
watch(() => {
  const input = inputContext.value;
  return Boolean(input && (!input.ownsOperation() || (!executing.value && !completed.value && !input.canRequest())));
}, (lostAuthority) => {
  if (lostAuthority) dismiss();
}, { flush: 'sync' });
const stopContextWatch = onContextEpochChange(dismiss);
onBeforeUnmount(() => {
  stopContextWatch();
  lifecycle.dispose();
  settle(null);
});
defineExpose({ open, dismiss });
</script>

<style scoped>
.native-import-wizard__mapping { display: grid; gap: 16px; }
.native-import-wizard__column { display: grid; gap: 8px; }
.native-import-wizard__column ul { margin: 0; padding-inline-start: 20px; }
</style>
