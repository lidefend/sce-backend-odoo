import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue';
import type { ChatterTimelineEntry } from '../../api/chatter';
import { fileToBase64 } from '../../api/files';
import { createContextRequestOwner, onContextEpochChange } from '../../app/contextEpoch';
import type { UploadParentAttachment } from './nativeAttachmentUpload';
import type { PrepareNativeAttachmentDelete } from './nativeAttachmentDelete';
import { nativeAttachmentMimetypeAllowed } from './collaborationContract';
import { canDeleteCollaborationAttachment } from './professionalCollaborationModel';

export type PendingNativeAttachment = {
  key: string;
  name: string;
  size: number;
  file: File;
};

export type NativeAttachmentViewerLike = {
  close: () => void;
  open: (target: { id: number }, name?: string) => Promise<void> | void;
};

export async function refreshNativeAttachmentRecord(params: {
  ownsOperation: () => boolean;
  isDirty: () => boolean;
  refreshTimeline: () => Promise<void>;
  refreshForm: () => Promise<void>;
  deferFormRefresh: () => void;
}) {
  if (!params.ownsOperation()) return;
  if (params.isDirty()) {
    await params.refreshTimeline();
    if (!params.ownsOperation()) return;
    if (params.isDirty()) {
      params.deferFormRefresh();
      return;
    }
  }
  await params.refreshForm();
}

export function useNativeAttachmentRuntime(params: {
  model: () => string;
  recordId: () => number | null;
  active: () => boolean;
  surfaceIdentity: () => string;
  maxBytes: () => number;
  acceptedTypes: () => string[];
  canUpload: () => boolean;
  resolveLabel: (key: string, fallback: string) => string;
  refreshRecord: (recordId: number, model: string, ownsOperation: () => boolean) => Promise<void>;
  dismissConfirmation: (owner: object) => void;
  uploadAttachment: UploadParentAttachment;
  prepareDelete: PrepareNativeAttachmentDelete;
  canDelete: (attachmentId: number) => boolean;
  refreshTimeline: (recordId: number, model: string) => Promise<void>;
  viewerRef: Ref<NativeAttachmentViewerLike | null>;
  onPendingUploadFailed: (message: string) => void;
}) {
  const uploading = ref(false);
  const deletingIds = ref<number[]>([]);
  const error = ref('');
  const pendingAttachments = ref<PendingNativeAttachment[]>([]);

  const requests = createContextRequestOwner(() => ({
    surface: params.surfaceIdentity(), model: params.model(), recordId: params.recordId(), active: params.active(),
  }));
  const confirmationOwners = new Set<object>();
  let pendingBatch: { recordId: number; running: boolean } | null = null;

  function clearError() {
    error.value = '';
  }

  function clearPendingAttachments() {
    if (pendingBatch?.running) {
      requests.invalidate('pending-upload');
      uploading.value = false;
    }
    pendingBatch = null;
    pendingAttachments.value = [];
  }

  function invalidateRequests() {
    requests.invalidate();
    uploading.value = false;
    deletingIds.value = [];
    confirmationOwners.forEach((owner) => params.dismissConfirmation(owner));
    confirmationOwners.clear();
    params.viewerRef.value?.close();
  }

  function resetSurface() {
    invalidateRequests();
    clearPendingAttachments();
    clearError();
  }

  function removePendingAttachment(key: string) {
    pendingAttachments.value = pendingAttachments.value.filter((item) => item.key !== key);
  }

  function validateUpload(file: File) {
    if (!params.canUpload()) {
      error.value = '当前页面未授权上传附件';
      return false;
    }
    return validateAttachment(file);
  }

  async function onAttachmentSelected(file: File | null) {
    const model = params.model();
    if (!file || !model || !params.active() || uploading.value || !params.canUpload()) return;
    clearError();
    if (!validateAttachment(file)) return;
    const recordId = params.recordId();
    if (!recordId) {
      pendingAttachments.value = [
        ...pendingAttachments.value,
        { key: `${Date.now()}-${Math.random().toString(36).slice(2)}`, name: file.name, size: file.size, file },
      ];
      return;
    }
    const request = requests.begin('upload');
    const ownsUpload = () => requests.isCurrent(request);
    uploading.value = true;
    try {
      const encoded = await fileToBase64(file);
      if (!ownsUpload() || !validateUpload(file)) return;
      const uploaded = await params.uploadAttachment({ model, res_id: recordId, name: file.name, ...encoded },
        () => ownsUpload() && validateUpload(file));
      if (!uploaded || !ownsUpload()) return;
      if (uploaded.effect === 'attachment_only') await params.refreshTimeline(recordId, model);
      else await params.refreshRecord(recordId, model, ownsUpload);
      if (ownsUpload() && uploaded.warning) error.value = uploaded.warning;
    } catch (err) {
      if (ownsUpload()) {
        error.value = err instanceof Error ? err.message : params.resolveLabel('upload_failed', '附件上传失败');
      }
    } finally {
      if (ownsUpload()) uploading.value = false;
    }
  }

  async function uploadPendingAttachments(recordId: number, ownsSave: () => boolean): Promise<boolean> {
    const model = params.model();
    if (!params.active() || !ownsSave()) return false;
    if (!pendingAttachments.value.length) return true;
    if (!model || !Number.isInteger(recordId) || recordId <= 0 || params.recordId()
      || uploading.value || pendingBatch?.running) return false;
    if (pendingBatch && pendingBatch.recordId !== recordId) {
      error.value = '待上传附件已绑定另一条新建记录，请在原记录核对附件。';
      params.onPendingUploadFailed(error.value);
      return false;
    }
    const batch = pendingBatch ?? { recordId, running: false };
    pendingBatch = batch;
    const request = requests.begin('pending-upload');
    const ownsUpload = () => requests.isCurrent(request) && ownsSave();
    batch.running = true;
    uploading.value = true;
    clearError();
    try {
      for (const item of [...pendingAttachments.value]) {
        const stillQueued = () => pendingAttachments.value.includes(item);
        if (!stillQueued()) continue;
        if (!validateUpload(item.file)) {
          params.onPendingUploadFailed(error.value);
          return false;
        }
        const encoded = await fileToBase64(item.file);
        if (!ownsUpload()) return false;
        if (!stillQueued()) continue;
        if (!validateUpload(item.file)) {
          params.onPendingUploadFailed(error.value);
          return false;
        }
        const uploaded = await params.uploadAttachment({ model, res_id: recordId, name: item.name, ...encoded },
          () => ownsUpload() && stillQueued() && validateUpload(item.file));
        if (!uploaded) return false;
        // A confirmed file may retire only from the exact queue which issued it.
        if (pendingBatch === batch && stillQueued()) removePendingAttachment(item.key);
        if (!ownsUpload()) return false;
        if (uploaded.warning) {
          error.value = uploaded.warning;
          params.onPendingUploadFailed(error.value);
          return false;
        }
      }
      return true;
    } catch (err) {
      if (ownsUpload()) {
        error.value = err instanceof Error ? err.message : params.resolveLabel('upload_failed', '附件上传失败');
        params.onPendingUploadFailed(error.value);
      }
      return false;
    } finally {
      batch.running = false;
      if (requests.isCurrent(request)) uploading.value = false;
    }
  }

  async function openAttachment(att: { id?: number; name?: string; mimetype?: string; can_download?: boolean; download_intent?: string }) {
    if (!params.active() || !att?.id || att.can_download !== true || att.download_intent !== 'file.download') return;
    const request = requests.begin('preview');
    clearError();
    try {
      await params.viewerRef.value?.open({ id: Number(att.id) }, att.name);
    } catch (err) {
      if (requests.isCurrent(request)) {
        error.value = err instanceof Error ? err.message : params.resolveLabel('download_failed', '附件下载失败');
      }
    }
  }

  async function deleteAttachment(
    entry: ChatterTimelineEntry, requestConfirmation: (owner: object) => Promise<boolean>,
  ) {
    const attachmentId = Number(entry.attachment?.id || entry.id || 0);
    const intent = entry.attachment?.delete_intent;
    const model = params.model();
    const recordId = params.recordId();
    if (!params.active() || !model || !recordId || !attachmentId || intent !== 'chatter.attachment.delete'
      || !canDeleteCollaborationAttachment(entry) || !params.canDelete(attachmentId) || deletingIds.value.includes(attachmentId)) return;
    const request = requests.begin(`delete:${attachmentId}`);
    const ownsDelete = () => requests.isCurrent(request);
    clearError();
    deletingIds.value = [...deletingIds.value, attachmentId];
    try {
      const execute = params.prepareDelete({ intent, model, res_id: recordId, attachment_id: attachmentId });
      confirmationOwners.add(request);
      try {
        if (!await requestConfirmation(request) || !ownsDelete()) return;
      } finally {
        confirmationOwners.delete(request);
      }
      const result = await execute(ownsDelete, () => params.canDelete(attachmentId));
      if (!result || !ownsDelete()) return;
      if (result.effect === 'attachment_only' && !result.warning) await params.refreshTimeline(recordId, model);
      else await params.refreshRecord(recordId, model, ownsDelete);
      if (result.warning && ownsDelete()) error.value = result.warning;
    } catch (err) {
      if (ownsDelete()) {
        error.value = err instanceof Error ? err.message : params.resolveLabel('delete_failed', '附件删除失败');
      }
    } finally {
      if (ownsDelete()) deletingIds.value = deletingIds.value.filter((id) => id !== attachmentId);
    }
  }

  let unsubscribeContext: (() => void) | undefined;
  onMounted(() => {
    // The form wires its computed route identity after constructing this runtime.
    let lastActiveIdentity = params.active() ? params.surfaceIdentity() : null;
    watch(() => params.active() ? params.surfaceIdentity() : null, (identity) => {
      if (identity === null) {
        invalidateRequests();
        return;
      }
      if (lastActiveIdentity !== null && identity !== lastActiveIdentity) resetSurface();
      lastActiveIdentity = identity;
    }, { flush: 'sync' });
    unsubscribeContext = onContextEpochChange(resetSurface);
  });
  onBeforeUnmount(() => {
    requests.dispose();
    invalidateRequests();
    unsubscribeContext?.();
  });

  function validateAttachment(file: File) {
    if (file.size > params.maxBytes()) {
      error.value = params.resolveLabel('size_exceeded', '文件过大');
      return false;
    }
    if (!nativeAttachmentMimetypeAllowed(file.type || 'application/octet-stream', params.acceptedTypes())) {
      error.value = params.resolveLabel('type_not_allowed', '文件类型不允许');
      return false;
    }
    return true;
  }

  return {
    uploading,
    deletingIds,
    error,
    pendingAttachments,
    clearError,
    clearPendingAttachments,
    onAttachmentSelected,
    removePendingAttachment,
    uploadPendingAttachments,
    openAttachment,
    deleteAttachment,
  };
}
