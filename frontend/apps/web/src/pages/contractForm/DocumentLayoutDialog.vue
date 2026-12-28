<template>
  <ScDialog
    :open="true" title="打印样式" size="wide" :busy="busy" :dismissible="!busy" :close-on-backdrop="false"
    :description="company ? '仅影响' + company + '的正式单据，当前表单打印不变。' : '正在读取当前企业设置…'" @close="close">
    <div v-if="fields.length" class="document-layout">
      <div class="settings">
        <div v-for="field in visibleFields" :key="field.name" class="field-row" :data-layout-input="field.name">
          <label :for="field.name">{{ field.label }}</label>
          <ScNativeSelect
            v-if="field.choices.length" :id="field.name" :value="current(field.name)" :disabled="busy"
            @change="select(field, $event)">
            <option v-for="[value, label] in field.choices" :key="value" :value="value">{{ label }}</option>
          </ScNativeSelect>
          <div v-else-if="field.widget === 'color'" class="color-row">
            <ScInput
              :id="field.name" type="color" :disabled="busy" :model-value="String(current(field.name))"
              @update:model-value="change(field.name, String($event))" />
            <span>{{ current(field.name) }}</span>
          </div>
          <div v-else-if="field.widget === 'image' || field.widget === 'binary'">
            <ScFileField
              :id="field.name" accept="image/png,image/jpeg" :disabled="busy"
              :empty-label="current(field.name) ? '已设置图片' : 'PNG 或 JPEG，最多 2 MB'" @change="upload(field.name, $event)" />
            <ScButton
              v-if="current(field.name)" :disabled="busy" variant="secondary" size="small"
              @click="change(field.name, false)">移除图片</ScButton>
          </div>
          <ScTextarea
            v-else :id="field.name" :name="field.name" :rows="2" :disabled="busy"
            :model-value="String(current(field.name) || '')" @update:model-value="change(field.name, String($event))" />
        </div>
      </div>
      <div class="preview">
        <strong>{{ updating ? '正在更新预览…' : '布局预览' }}</strong>
        <p>预览不反映纸张变化。请保存后下载 PDF 样张，核对纸张、方向和分页。</p>
        <div v-if="preview" class="paper">
          <iframe title="单据布局预览" sandbox="" referrerpolicy="no-referrer" :srcdoc="preview" />
        </div>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="message" role="status">{{ message }}</p>
    <template #actions>
      <ScButton variant="secondary" :disabled="busy || dirty || !fields.length" @click="sample">下载 PDF 样张</ScButton>
      <ScButton variant="secondary" :disabled="busy" @click="close">取消</ScButton>
      <ScButton variant="primary" :disabled="busy || updating || !dirty || !preview" @click="save">保存</ScButton>
    </template>
  </ScDialog>
</template>
<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref } from 'vue';
import ScDialog from '../../components/design-system/ScDialog.vue';
import ScInput from '../../components/design-system/ScInput.vue';
import ScButton from '../../components/design-system/ScButton.vue';
import ScFileField from '../../components/design-system/ScFileField.vue';
import ScNativeSelect from '../../components/design-system/ScNativeSelect.vue';
import ScTextarea from '../../components/design-system/ScTextarea.vue';
import { downloadLayoutSample } from '../../utils/filePreview';

type Field = { name: string; label: string; widget: string; choices: [number | string, string][] };
type Value = string | number | false;
type Draft = Record<string, Value>;
const props = defineProps<{ request: (input: Record<string, unknown>) => Promise<unknown> }>();
const emit = defineEmits<{ close: [] }>();
const fields = ref<Field[]>([]);
const company = ref('');
const base = ref<Draft>({});
const edits = ref<Draft>({});
const preview = ref('');
const busy = ref(false);
const updating = ref(false);
const error = ref('');
const message = ref('');
const dirty = computed(() => Object.keys(edits.value).length > 0);
const current = (name: string) => edits.value[name] ?? base.value[name];
const visibleFields = computed(() => fields.value.filter(field =>
  field.name !== 'layout_background_image' || current('layout_background') === 'Custom'));
let generation = 0;
let disposed = false;
let timer: ReturnType<typeof setTimeout>;
function close() { if (!busy.value) emit('close'); }
onScopeDispose(() => { disposed = true; generation++; clearTimeout(timer); });

async function call(operation: string, values?: Draft) {
  const response = await props.request({ operation, ...(values ? { values } : {}) });
  if (disposed || !response || typeof response !== 'object') throw new Error('打印样式响应无效。');
  return response as Record<string, unknown>;
}
function showError(e: unknown) { error.value = e instanceof Error ? e.message : '无法处理打印样式，请重试。'; }
async function read(initial: boolean, revision: number) {
  try {
    const data = await call(initial ? 'open' : 'preview', initial ? undefined : { ...edits.value });
    if (revision !== generation) return;
    if (typeof data.preview !== 'string' || !data.values || typeof data.values !== 'object') throw new Error('未收到原生布局预览。');
    if (initial) {
      if (data.model !== 'base.document.layout' || !Array.isArray(data.fields) || !data.fields.length) throw new Error('缺少原生布局字段。');
      fields.value = data.fields;
      company.value = String(data.company || '');
    }
    base.value = data.values as Draft;
    preview.value = `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'">${data.preview}`;
  } catch (e) {
    if (revision === generation) { preview.value = ''; showError(e); }
  } finally {
    if (revision === generation) updating.value = false;
  }
}
function change(name: string, value: Value) {
  if (busy.value || disposed) return;
  edits.value[name] = value;
  error.value = '';
  message.value = '有未保存的修改，保存后可下载样张。';
  updating.value = true;
  const revision = ++generation;
  clearTimeout(timer);
  timer = setTimeout(() => void read(false, revision), 320);
}
function select(field: Field, event: Event) {
  const selected = field.choices.find(([key]) => String(key) === (event.target as HTMLSelectElement).value);
  if (selected) change(field.name, selected[0]);
}
async function upload(name: string, files: File[]) {
  const file = files[0];
  if (!file) return;
  if (file.size > 2097152 || !['image/png', 'image/jpeg'].includes(file.type)) {
    error.value = '请上传不超过 2 MB 的 PNG 或 JPEG 图片。';
    return;
  }
  const reader = new FileReader();
  busy.value = true;
  reader.onload = () => { busy.value = false; change(name, String(reader.result).slice(String(reader.result).indexOf(',') + 1)); };
  reader.onerror = () => { busy.value = false; error.value = '图片读取失败。'; };
  reader.readAsDataURL(file);
}
async function save() {
  if (!dirty.value || updating.value || busy.value || !preview.value) return;
  busy.value = true;
  error.value = '';
  try {
    if ((await call('save', { ...edits.value })).saved !== true) throw new Error('未确认保存结果。');
    edits.value = {};
    message.value = '已保存，当前企业后续打印的正式单据将使用此样式。';
    await read(true, ++generation);
  } catch (e) { showError(e); }
  finally { busy.value = false; }
}
async function sample() {
  if (dirty.value || busy.value) return;
  busy.value = true;
  error.value = '';
  try { downloadLayoutSample(String((await call('sample')).pdf || '')); }
  catch (e) { showError(e); }
  finally { busy.value = false; }
}
onMounted(() => void read(true, ++generation));
</script>
<style scoped>
.document-layout { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: var(--sc-product-space-4); }
.settings { display: grid; gap: var(--sc-product-space-3); max-height: 60vh; overflow: auto; padding: var(--sc-product-space-1); }
.field-row { display: grid; gap: var(--sc-product-space-1); min-width: 0; }
.color-row { display: flex; align-items: center; gap: var(--sc-product-space-2); }
.preview { display: flex; flex-direction: column; gap: var(--sc-product-space-2); min-width: 0; }
.preview p { margin: 0; color: var(--sc-app-text-secondary); font: var(--sc-font-body-small); }
.color-row span { flex-shrink: 0; }
.paper { align-self: center; max-width: 100%; overflow: auto; border: 1px solid var(--sc-app-border); }
/* Match Odoo's iframe_wrapper viewport so responsive breakpoints and footers stay in place. */
iframe { display: block; box-sizing: border-box; border: 0; width: 794px; height: 1155px;
  padding-block: 16px; zoom: 0.45; background: white; }
@media (max-width: 1100px), (max-height: 900px) {
  iframe { zoom: 0.36; }
}
@media (max-width: 600px) {
  iframe { zoom: 0.3; }
}
@media (max-width: 740px) {
  .document-layout { grid-template-columns: minmax(0, 1fr); max-height: 65vh; overflow: auto; }
  .settings { max-height: none; }
}
</style>
