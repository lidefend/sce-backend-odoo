import { attachmentParentReturnFields } from '../../../../../packages/schema/src/attachmentDeleteWire';
import type { InjectionKey } from 'vue';
import type { FileUploadRequest, FileUploadResponse } from '@sc/schema';
import {
  readAttachmentUploadReceipt, resolveUploadEffect, resolveUploadField, type AttachmentUploadResult,
} from '../../../../../packages/schema/src/attachmentUploadWire';
import { ApiError } from '../../api/client';
import { readRecord } from '../../api/data';
import { uploadFile } from '../../api/files';
import type { RecordWritePolicy } from './recordWriteProtocol';
import {
  captureAttachmentMutationScope, createNativeAttachmentVersions, type NativeAttachmentVersions,
} from './nativeAttachmentVersion';

export type UploadParentAttachment = (
  file: FileUploadRequest, ownsOperation: () => boolean,
) => Promise<AttachmentUploadResult | null>;

export const nativeFormAttachmentUpload: InjectionKey<{
  canUpload: () => boolean;
  ownsParentLink: (fieldName: string) => boolean;
  upload: UploadParentAttachment;
}> = Symbol('native-form-attachment-upload');

export function attachmentUploadOwnsParentLink(declaration: unknown, fieldName: string): boolean {
  return resolveUploadField(declaration) === fieldName;
}

export function createNativeAttachmentUpload(options: {
  declaration: () => unknown;
  recordPolicy: () => RecordWritePolicy | null;
  readContext: () => Record<string, unknown>;
  surface: () => string;
  versions?: NativeAttachmentVersions;
  read?: typeof readRecord;
  write?: typeof uploadFile;
}): UploadParentAttachment {
  const read = options.read ?? readRecord;
  const write = options.write ?? uploadFile;
  const versions = options.versions ?? createNativeAttachmentVersions();
  const invalidVersion = '无法读取当前父记录版本，请重新加载后再上传。';

  return async (file, ownsOperation) => {
    if (!ownsOperation()) return null;
    const scope = captureAttachmentMutationScope(options);
    const effect = resolveUploadEffect(scope.declaration);
    const policy = effect === 'versioned_parent_link' ? options.recordPolicy() : null;
    if (effect === 'versioned_parent_link' && !policy) throw new Error('当前表单缺少父记录版本协议。');
    const operation = versions.begin(scope, file);
    const stillOwned = () => ownsOperation() && scope.isCurrent();
    try {
      const previous = policy ? await operation.readVersion(read, policy.tokenField, stillOwned, invalidVersion) : null;
      if (!stillOwned() || !operation.current() || (policy && !previous)) return null;
      let receipt: FileUploadResponse;
      try {
        receipt = await write({ ...file, context: scope.context,
          ...(previous ? { if_match: previous, return_fields: [...attachmentParentReturnFields] } : {}),
        });
      } catch (error) {
        operation.forget();
        if (policy && previous && error instanceof ApiError && error.reasonCode === policy.conflictReasonCode && stillOwned()) {
          try {
            if (!await operation.readVersion(read, policy.tokenField, stillOwned, invalidVersion)) return null;
          } catch {
            throw new Error('父记录已更新，但暂无法重新读取。请重新加载后再上传。');
          }
          throw new Error('父记录已更新，已重新读取版本。请重新选择附件上传。');
        }
        throw error;
      }
      let result;
      try {
        result = readAttachmentUploadReceipt(receipt, file.model, file.res_id, effect, previous);
      } catch (error) {
        operation.forget();
        throw error;
      }
      if (effect !== 'attachment_only' || result.warning) operation.forget();
      if (policy && result.token && stillOwned()) operation.remember(policy.tokenField, result.token);
      return result;
    } finally {
      operation.release();
    }
  };
}
