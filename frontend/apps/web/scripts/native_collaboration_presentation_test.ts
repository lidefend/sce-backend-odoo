import assert from 'node:assert/strict';
import { computed, ref, type ComputedRef } from 'vue';
import { shouldShowNativeCollaborationPanel } from '../src/pages/contractForm/collaborationPresentation';
import { nativeCollaborationUnavailableMessage, resolveNativeFollowerContract } from '../src/pages/contractForm/collaborationContract';
import { useRecordCollaborationPresentation } from '../src/pages/contractForm/useRecordCollaborationPresentation';
import { useRecordActionPresentation } from '../src/pages/contractForm/useRecordActionPresentation';

assert.equal(shouldShowNativeCollaborationPanel({
  hasChatterActions: true,
  hasAttachments: true,
  isIntakeCreateMode: false,
}), true, 'saved records keep collaboration visible');

assert.equal(shouldShowNativeCollaborationPanel({
  hasChatterActions: true,
  hasAttachments: false,
  isIntakeCreateMode: true,
}), true, 'intake create keeps collaboration panel when model declares chatter support');

assert.equal(shouldShowNativeCollaborationPanel({
  hasChatterActions: false,
  hasAttachments: true,
  isIntakeCreateMode: true,
}), true, 'intake create exposes pending attachment upload');

assert.equal(shouldShowNativeCollaborationPanel({
  hasChatterActions: true,
  hasAttachments: true,
  isIntakeCreateMode: true,
}), true, 'attachment capability keeps the panel visible when chatter is also declared');

assert.equal(shouldShowNativeCollaborationPanel({
  hasChatterActions: false,
  hasAttachments: false,
  isIntakeCreateMode: false,
}), true, 'saved records always keep collaboration panel for audit history');

assert.equal(resolveNativeFollowerContract({}), null, 'missing follower authority fails closed');
assert.equal(resolveNativeFollowerContract({
  followers: { enabled: true, list_intent: 'wrong', update_intent: 'chatter.followers.update' },
}), null, 'unexpected follower intent cannot create a frontend capability');
assert.deepEqual(resolveNativeFollowerContract({
  followers: {
    enabled: true,
    label: '业务关注者',
    list_intent: 'chatter.followers.list',
    update_intent: 'chatter.followers.update',
    actions: {
      follow: { enabled: true, label: '关注业务' },
      unfollow: { enabled: false, label: '取消关注' },
    },
  },
}), {
  enabled: true,
  label: '业务关注者',
  listIntent: 'chatter.followers.list',
  updateIntent: 'chatter.followers.update',
  actions: {
    follow: { enabled: true, label: '关注业务' },
    unfollow: { enabled: false, label: '取消关注' },
  },
}, 'exact backend intents and action authority project into the professional component');

assert.equal(nativeCollaborationUnavailableMessage({
  recordId: 1, model: 'res.users', renderProfile: 'detail', hasAttachments: true, saveLabel: '保存草稿',
}), '', 'a loaded record keeps the collaboration panel without an unavailable message');
assert.equal(nativeCollaborationUnavailableMessage({
  recordId: 1, model: 'res.users', renderProfile: 'detail', hasAttachments: true, saveLabel: '保存草稿', authorityDenied: true,
}), '当前记录不在所选业务范围内，暂不显示协作日志。', 'an authority-absent record projects the declared neutral state instead of a record-level error');
assert.ok(nativeCollaborationUnavailableMessage({
  recordId: 0,
  model: 'res.users',
  renderProfile: 'create',
  hasAttachments: true,
  saveLabel: '暂存',
}).includes('暂存或提交'), 'create-flow collaboration copy must consume the declared save label');

let wiredSaveLabel: ComputedRef<string> | undefined;
const emptyHook = () => ({});
const actionPresentationDependencies = new Proxy<Record<string, unknown>>({
  contractSaveAction: computed(() => ({ label: '暂存' })),
  useRecordCollaborationPresentation: (context: { saveLabel: ComputedRef<string> }) => {
    wiredSaveLabel = context.saveLabel;
    return {};
  },
  useRecordContractSemantics: emptyHook,
  useRecordFormLayout: emptyHook,
  useRecordFormFieldSchemas: emptyHook,
}, {
  get: (target, key) => Reflect.get(target, key),
});
useRecordActionPresentation(actionPresentationDependencies);
assert.equal(wiredSaveLabel?.value, '暂存', 'the action presentation layer passes the declared save label to collaboration');
const wiredCreateMessage = nativeCollaborationUnavailableMessage({
  recordId: 0,
  model: 'res.users',
  renderProfile: 'create',
  hasAttachments: true,
  saveLabel: wiredSaveLabel?.value || '',
});
assert.ok(wiredCreateMessage.includes('暂存或提交'), 'the wired create-flow copy keeps the contract save label');
assert.equal(wiredCreateMessage.includes('[object Object]'), false, 'the save action object is never stringified into user copy');

const persistedId = ref(17);
const effective = ref<{ create: boolean; write?: boolean }>({ create: true, write: false });
const preview = ref(false);
const status = ref({ pageVisible: true, pageAuth: 'edit' });
const uploadPresentation = useRecordCollaborationPresentation({
  recordId: persistedId,
  configurationPreview: computed(() => preview.value),
  v2ContractStore: computed(() => ({
    snapshot: {
      statusContract: { globalStatus: { ...status.value, effectiveRecordCapabilities: effective.value } },
      runtimeContract: { collaboration: { attachments: { enabled: true, upload: {
        intent: 'file.upload', enabled: true, max_bytes: 20, accepted_types: ['text/plain'],
      } } } },
    },
  })),
} as unknown as Parameters<typeof useRecordCollaborationPresentation>[0]);

assert.equal(uploadPresentation.nativeAttachmentUploadEnabled.value, false, 'edit presentation does not grant record write');
effective.value = { create: true };
assert.equal(uploadPresentation.nativeAttachmentUploadEnabled.value, false, 'missing record write fails closed');
persistedId.value = 0;
assert.equal(uploadPresentation.nativeAttachmentUploadEnabled.value, true, 'authorized create can stage files');
persistedId.value = 17;
effective.value = { create: false, write: true };
assert.equal(uploadPresentation.nativeAttachmentUploadEnabled.value, true, 'saved record uses current write authority');
preview.value = true;
assert.equal(uploadPresentation.nativeAttachmentUploadEnabled.value, false, 'preview mode cannot upload');
preview.value = false;
status.value.pageVisible = false;
assert.equal(uploadPresentation.nativeAttachmentUploadEnabled.value, false, 'page access denial takes priority');

console.log('native collaboration presentation tests passed');
