import { strict as assert } from 'node:assert';
import fs from 'node:fs';
import test from 'node:test';
import { effectScope, ref } from 'vue';
import { useOverviewRichTextEditing } from '../src/app/action_runtime/useOverviewRichTextEditing';
import type { OverviewRichTextPatchResult } from '../src/api/overviewRichTextPatch';
import {
  applyOverviewRichTextResult,
  beginOverviewRichTextSession,
  describeOverviewRichTextError,
  describeOverviewRichTextSuccess,
  isOverviewRichTextDirty,
  markOverviewRichTextError,
  markOverviewRichTextSaving,
  OVERVIEW_RICH_TEXT_BLOCK_KEY,
  OVERVIEW_RICH_TEXT_PATCH_INTENT,
  OVERVIEW_RICH_TEXT_PATCH_SCHEMA,
  OVERVIEW_RICH_TEXT_SESSION_CONFLICT,
  OVERVIEW_RICH_TEXT_SESSION_EDITING,
  OVERVIEW_RICH_TEXT_SESSION_ERROR,
  OVERVIEW_RICH_TEXT_SESSION_SAVING,
  projectOverviewRichTextBlockData,
  updateOverviewRichTextDraft,
  validateOverviewRichTextDraft,
} from '../src/app/presentation/overviewRichTextPatch';
import { resolveRestrictedHtmlEditorInput } from '../src/components/editor/restrictedHtmlEditorInput';

// ── 块数据规范化（envelope / 裸 data / 缺字段回退） ─────────
const envelope = projectOverviewRichTextBlockData({
  data: {
    project_id: 7,
    field: 'overview_html',
    content: '<p>hello</p>',
    overview_digest: 'abc123def4567890',
    max_length: 20000,
    patch_intent: OVERVIEW_RICH_TEXT_PATCH_INTENT,
    can_edit: true,
  },
});
assert.equal(envelope.projectId, 7);
assert.equal(envelope.content, '<p>hello</p>');
assert.equal(envelope.digest, 'abc123def4567890');
assert.equal(envelope.canEdit, true);
assert.equal(envelope.maxLength, 20000);

// 裸 data（刷新路径直接给 data 字段）
const bare = projectOverviewRichTextBlockData({ project_id: 3, content: '', overview_digest: '' });
assert.equal(bare.projectId, 3);
assert.equal(bare.canEdit, false);

// 运行时块 fetch 包装（project.dashboard.block.fetch → {block: {data: …}}）
const runtimeWrapped = projectOverviewRichTextBlockData({
  project_id: 7,
  block_key: 'block.project.overview',
  block: {
    block_key: 'block.project.overview',
    block_type: 'rich_text_overview',
    state: 'ready',
    data: { project_id: 7, content: '<p>wrapped</p>', overview_digest: 'abcdef0000000002', can_edit: false },
  },
  degraded: false,
});
assert.equal(runtimeWrapped.projectId, 7);
assert.equal(runtimeWrapped.content, '<p>wrapped</p>');
assert.equal(runtimeWrapped.digest, 'abcdef0000000002');
assert.equal(runtimeWrapped.canEdit, false);

// 缺字段 / 非法输入回退
const fallback = projectOverviewRichTextBlockData(null);
assert.equal(fallback.projectId, 0);
assert.equal(fallback.content, '');
assert.equal(fallback.maxLength, 0);
assert.equal(projectOverviewRichTextBlockData('junk').content, '');
assert.equal(projectOverviewRichTextBlockData({ data: { max_length: 'x' } }).maxLength, 0);
assert.equal(projectOverviewRichTextBlockData({ data: { max_length: 0 } }).maxLength, 0);

// ── 会话状态机 ──────────────────────────────────────────────
const session = beginOverviewRichTextSession({
  projectId: 7,
  content: '<p>baseline</p>',
  digest: 'abcdef0000000001',
});
assert.equal(session.state, OVERVIEW_RICH_TEXT_SESSION_EDITING);
assert.equal(session.projectId, 7);
assert.equal(session.expectedDigest, 'abcdef0000000001');
assert.equal(session.draft, '<p>baseline</p>');
assert.equal(isOverviewRichTextDirty(session), false);

const edited = updateOverviewRichTextDraft(session, '<p>draft</p>');
assert.equal(isOverviewRichTextDirty(edited), true);
assert.equal(isOverviewRichTextDirty(session), false); // 不可变：原会话不受影响

// 清空也是 dirty（合法写场景）
const cleared = updateOverviewRichTextDraft(session, '');
assert.equal(isOverviewRichTextDirty(cleared), true);

// saving：记录幂等键；不带键时保留原值
const saving = markOverviewRichTextSaving(edited, 'key-1');
assert.equal(saving.state, OVERVIEW_RICH_TEXT_SESSION_SAVING);
assert.equal(saving.idempotencyKey, 'key-1');
assert.equal(saving.errorCode, null);
const savingNoKey = markOverviewRichTextSaving(edited);
assert.equal(savingNoKey.idempotencyKey, '');

// ── 长度校验 ────────────────────────────────────────────────
assert.deepEqual(validateOverviewRichTextDraft('<p>ok</p>', 20000), { ok: true });
assert.deepEqual(validateOverviewRichTextDraft('', 20000), { ok: true });
assert.deepEqual(validateOverviewRichTextDraft('x'.repeat(20001), 20000), { ok: false, code: 'CONTENT_TOO_LONG' });
assert.deepEqual(validateOverviewRichTextDraft('x'.repeat(20000), 20000), { ok: true });
// 非法上限回退默认值
assert.deepEqual(validateOverviewRichTextDraft('x'.repeat(20001), 0), { ok: false, code: 'MISSING_PARAMS' });
assert.deepEqual(validateOverviewRichTextDraft('😀', 1), { ok: true });

// ── 错误投影：BASELINE_MISMATCH 走 conflict 态 ───────────────
const conflict = markOverviewRichTextError(saving, 'BASELINE_MISMATCH');
assert.equal(conflict.state, OVERVIEW_RICH_TEXT_SESSION_CONFLICT);
assert.equal(conflict.errorCode, 'BASELINE_MISMATCH');
assert.ok(conflict.errorMessage.includes('并发修改'));
assert.equal(conflict.suggestedAction, 'reload_and_retry');
// 草稿保留供重载后比对
assert.equal(conflict.draft, '<p>draft</p>');

const errored = markOverviewRichTextError(saving, 'CAPABILITY_DISABLED');
assert.equal(errored.state, OVERVIEW_RICH_TEXT_SESSION_ERROR);
assert.equal(errored.errorCode, 'CAPABILITY_DISABLED');
assert.ok(errored.errorMessage.includes('未启用'));

const unknown = markOverviewRichTextError(saving, 'SOMETHING_ELSE');
assert.equal(unknown.state, OVERVIEW_RICH_TEXT_SESSION_ERROR);
assert.ok(unknown.errorMessage.length > 0);

// ── 成功结果投影检查写入归属，重放使用块读投影。 ────────────────
const resultIdentity = {
  schema: OVERVIEW_RICH_TEXT_PATCH_SCHEMA,
  field: 'overview_html',
  project_id: 7,
  success: true,
  idempotency_key: 'key-1',
  content_digest_before: 'abcdef0000000001',
  content_digest_after: 'abcdef0000000002',
};
const saved = applyOverviewRichTextResult({
  ...resultIdentity, content_after: '<p>after</p>', length_after: 12, sanitized_input_changed: true,
}, saving);
assert.deepEqual(saved, { kind: 'saved', content: '<p>after</p>', digest: 'abcdef0000000002' });
assert.deepEqual(applyOverviewRichTextResult({
  ...resultIdentity, content_after: '', length_after: 0,
}, saving), { kind: 'saved', content: '', digest: 'abcdef0000000002' });
assert.deepEqual(applyOverviewRichTextResult({
  ...resultIdentity, idempotent_replay: true,
}, saving), { kind: 'reload' });
assert.equal(applyOverviewRichTextResult({}, saving), null);
assert.equal(applyOverviewRichTextResult({ ...resultIdentity, project_id: 3, idempotent_replay: true }, saving), null);

// ── 文案投影 ────────────────────────────────────────────────
assert.ok(describeOverviewRichTextSuccess({ sanitized_input_changed: true }).includes('安全策略'));
assert.ok(describeOverviewRichTextSuccess({ sanitized_input_changed: false }).includes('保存'));
assert.ok(describeOverviewRichTextSuccess({ idempotent_replay: true }).includes('幂等'));
assert.equal(describeOverviewRichTextError('BASELINE_MISMATCH').suggestedAction, 'reload_and_retry');
assert.equal(describeOverviewRichTextError('UNKNOWN_CODE').suggestedAction, null);
assert.ok(describeOverviewRichTextError('').message.length > 0);

// 未使用常量守卫（确保状态字面量被覆盖）
assert.ok([OVERVIEW_RICH_TEXT_SESSION_EDITING, OVERVIEW_RICH_TEXT_SESSION_SAVING,
  OVERVIEW_RICH_TEXT_SESSION_ERROR, OVERVIEW_RICH_TEXT_SESSION_CONFLICT]
  .every((value) => typeof value === 'string'));

assert.equal(resolveRestrictedHtmlEditorInput({ disabled: true, html: '<p>late input</p>' }), null);
assert.equal(resolveRestrictedHtmlEditorInput({ disabled: false, html: '<p>draft</p>' }), '<p>draft</p>');
const editorSource = fs.readFileSync('frontend/apps/web/src/components/editor/RestrictedHtmlEditor.vue', 'utf8');
assert.match(editorSource, /:contenteditable="disabled \? 'false' : 'true'"/);

const digestA = 'abcdef0000000001';
const digestB = 'abcdef0000000002';
const digestC = 'abcdef0000000003';

function blockData(projectId: number, content = '<p>基线</p>', digest = digestA) {
  return {
    project_id: projectId, field: 'overview_html', content, overview_digest: digest, can_edit: true,
    max_length: 20000, patch_intent: OVERVIEW_RICH_TEXT_PATCH_INTENT,
  };
}
function fetchedBlock(projectId: number, content: string, digest = digestB) {
  return {
    project_id: projectId, block_key: OVERVIEW_RICH_TEXT_BLOCK_KEY, degraded: !content,
    block: { block_key: OVERVIEW_RICH_TEXT_BLOCK_KEY, block_type: 'rich_text_overview',
      state: content ? 'ready' : 'empty', data: blockData(projectId, content, digest) },
  };
}
type EditingOptions = Parameters<typeof useOverviewRichTextEditing>[0];
type PatchInput = Parameters<NonNullable<EditingOptions['patch']>>[0];
function withEditor(options: Pick<EditingOptions, 'patch' | 'fetchBlock'> = {}) {
  const scope = effectScope();
  const dataset = ref(blockData(7));
  const identity = ref('overview:7');
  const editor = scope.run(() => useOverviewRichTextEditing({
    dataset: () => dataset.value, blockIdentity: () => identity.value, ...options,
  }))!;
  return { scope, dataset, identity, editor };
}
function savedResult(input: PatchInput, values: OverviewRichTextPatchResult = {}): OverviewRichTextPatchResult {
  return {
    ...resultIdentity, project_id: input.projectId, idempotency_key: input.idempotencyKey,
    content_digest_before: input.expectedOverviewDigest, content_after: '<p>已保存</p>',
    length_after: 10, ...values,
  };
}

await test('editing requires the declared intent, permission, project, digest and size', () => {
  for (const patch of [
    { patch_intent: '' }, { patch_intent: 'custom.unbound' }, { can_edit: false }, { field: 'other_html' },
    { project_id: 0 }, { overview_digest: '' }, { max_length: 0 },
  ]) {
    const { scope, dataset, editor } = withEditor();
    dataset.value = { ...blockData(7), ...patch };
    assert.equal(editor.view.value.canEdit, false);
    editor.beginEdit();
    assert.equal(editor.session.value, null);
    scope.stop();
  }
  assert.equal(projectOverviewRichTextBlockData({
    state: 'forbidden', visibility: { allowed: false }, data: blockData(7),
  }).content, '');
});

await test('same draft retries reuse the key and a changed draft uses a new key', async () => {
  const writes: PatchInput[] = [];
  let reads = 0;
  const { scope, editor } = withEditor({
    patch: async input => {
      writes.push(input);
      if (writes.length < 3) throw new Error('transport dropped');
      return savedResult(input);
    },
    fetchBlock: async () => { reads += 1; return {}; },
  });
  editor.beginEdit();
  editor.draft.value = '<p>first</p>';
  await editor.submitDraft();
  await editor.submitDraft();
  assert.equal(writes[0].idempotencyKey, writes[1].idempotencyKey);
  editor.draft.value = '<p>changed</p>';
  await editor.submitDraft();
  assert.notEqual(writes[1].idempotencyKey, writes[2].idempotencyKey);
  assert.equal(writes[2].patchIntent, OVERVIEW_RICH_TEXT_PATCH_INTENT);
  assert.equal(editor.phase.value, 'saved');
  assert.equal(editor.view.value.content, '<p>已保存</p>');
  assert.equal(reads, 0);
  scope.stop();
});

await test('a replay reads the current block and a read failure retries only the read', async () => {
  let writes = 0;
  let reads = 0;
  const { scope, editor } = withEditor({
    patch: async input => { writes += 1; return savedResult(input, { idempotent_replay: true, content_after: undefined }); },
    fetchBlock: async () => {
      reads += 1;
      return reads === 1 ? fetchedBlock(8, '<p>其他项目</p>') : fetchedBlock(7, '', digestC);
    },
  });
  editor.beginEdit();
  editor.draft.value = '<p>恢复</p>';
  await editor.submitDraft();
  assert.equal(editor.reloadRequired.value, true);
  assert.equal(editor.view.value.content, '<p>基线</p>');
  assert.equal(editor.canSubmit.value, false);
  await editor.reloadBaseline();
  assert.equal(editor.reloadRequired.value, false);
  assert.equal(editor.view.value.content, '');
  assert.equal(editor.view.value.digest, digestC);
  assert.equal(writes, 1);
  assert.equal(reads, 2);
  scope.stop();
});

await test('a new baseline preserves the draft and requires explicit resubmission', async () => {
  const writes: PatchInput[] = [];
  const { scope, editor } = withEditor({
    patch: async input => {
      writes.push(input);
      if (writes.length === 1) throw Object.assign(new Error('new version'), { reasonCode: 'BASELINE_MISMATCH' });
      return savedResult(input, { content_digest_after: digestC });
    },
    fetchBlock: async () => fetchedBlock(7, '<p>最新内容</p>'),
  });
  editor.beginEdit();
  editor.draft.value = '<p>本地草稿</p>';
  await editor.submitDraft();
  assert.equal(editor.conflicting.value, true);
  await editor.submitDraft();
  assert.equal(writes.length, 1);
  await editor.reloadBaseline();
  assert.equal(editor.reviewBaseline.value, true);
  assert.equal(editor.draft.value, '<p>本地草稿</p>');
  assert.equal(editor.view.value.content, '<p>最新内容</p>');
  await editor.submitDraft();
  assert.equal(writes[1].expectedOverviewDigest, digestB);
  assert.notEqual(writes[0].idempotencyKey, writes[1].idempotencyKey);
  scope.stop();
});

await test('an explicit write denial stops retries until the projection changes', async () => {
  let writes = 0;
  const { scope, editor, dataset } = withEditor({
    patch: async () => {
      writes += 1;
      return { success: false, reason_code: 'PERMISSION_DENIED' };
    },
  });
  editor.beginEdit();
  editor.draft.value = '<p>保留草稿</p>';
  await editor.submitDraft();
  assert.equal(editor.canEdit.value, false);
  assert.equal(editor.draft.value, '<p>保留草稿</p>');
  assert.equal(editor.session.value?.errorCode, 'PERMISSION_DENIED');
  await editor.submitDraft();
  editor.resetEditor();
  editor.beginEdit();
  assert.equal(editor.session.value, null);
  assert.equal(writes, 1);
  dataset.value = { ...dataset.value };
  assert.equal(editor.canEdit.value, true);
  scope.stop();
});

await test('a late save cannot replace another project or a newer dataset', async () => {
  let resolveSave: (result: OverviewRichTextPatchResult) => void;
  let sent: PatchInput;
  const { scope, dataset, identity, editor } = withEditor({
    patch: input => {
      sent = input;
      return new Promise(resolve => { resolveSave = resolve; });
    },
  });
  editor.beginEdit();
  editor.draft.value = '<p>本地修改</p>';
  const inFlight = editor.submitDraft();
  dataset.value = blockData(7, '<p>权威更新</p>', digestC);
  resolveSave!(savedResult(sent!));
  await inFlight;
  assert.equal(editor.view.value.content, '<p>权威更新</p>');
  assert.equal(editor.session.value?.draft, '<p>本地修改</p>');
  assert.equal(editor.conflicting.value, true);

  await editor.reloadBaseline();
  const another = editor.submitDraft();
  dataset.value = blockData(42, '<p>另一项目</p>');
  identity.value = 'overview:42';
  resolveSave!(savedResult(sent!));
  await another;
  assert.equal(editor.view.value.projectId, 42);
  assert.equal(editor.view.value.content, '<p>另一项目</p>');
  assert.equal(editor.session.value, null);
  scope.stop();
});

console.log('overview_rich_text_model_test: all assertions passed');
