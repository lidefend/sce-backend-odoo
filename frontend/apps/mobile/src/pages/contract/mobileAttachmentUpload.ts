import { attachmentParentReturnFields } from '../../../../../packages/schema/src/attachmentDeleteWire';
import { readAttachmentUploadReceipt, resolveUploadEffect } from '../../../../../packages/schema/src/attachmentUploadWire';
import { readAttachmentParentVersion, type attachmentTimelineTarget } from './attachmentTimeline';
import { asDict } from './primaryRecordSource';
import { mobileRecordVersionPolicy } from './recordPersistence';

type Dict = Record<string, unknown>;

export function resolveMobileAttachmentUpload(runtime: Dict, declaration: unknown) {
  const attachment = asDict(asDict(runtime.collaboration).attachments);
  const upload = asDict(attachment.upload);
  const { max_bytes: maxBytes, accepted_types: types } = upload;
  if (attachment.enabled !== true || upload.enabled !== true || upload.intent !== 'file.upload'
    || typeof maxBytes !== 'number' || !Number.isSafeInteger(maxBytes) || maxBytes <= 0
    || !Array.isArray(types) || types.some(type => typeof type !== 'string' || !type.trim())) return null;
  try {
    const effect = resolveUploadEffect(declaration);
    const version = effect === 'versioned_parent_link' ? mobileRecordVersionPolicy(runtime) : null;
    return effect && (effect !== 'versioned_parent_link' || version)
      ? { effect, version, maxBytes, types: [...new Set<string>(types.map(type => type.trim().toLowerCase()))] } : null;
  } catch {
    return null;
  }
}

export type MobileAttachmentUpload = NonNullable<ReturnType<typeof resolveMobileAttachmentUpload>>;
export type SelectedAttachmentFile = { name: string; mimetype: string; size: number; readBase64: () => Promise<string> };

export async function uploadMobileAttachment(input: {
  target: NonNullable<ReturnType<typeof attachmentTimelineTarget>>;
  policy: MobileAttachmentUpload;
  file: SelectedAttachmentFile;
  token: string | null;
  rememberVersion: (token: string | null) => void;
  owns: () => boolean;
  request: (request: { intent: string; params: Dict; context?: Dict }) => Promise<unknown>;
}) {
  const { target, policy, file, owns, request, rememberVersion } = input;
  const mimetype = file.mimetype.split(';', 1)[0].trim().toLowerCase() || 'application/octet-stream';
  if (!file.name.trim() || !Number.isSafeInteger(file.size) || file.size <= 0 || file.size > policy.maxBytes) {
    throw new Error('请选择非空且符合上传大小限制的文件。');
  }
  if (policy.types.length && !policy.types.some(type => type === mimetype
    || (type.endsWith('/*') && mimetype.startsWith(type.slice(0, -1))))) {
    throw new Error('该文件类型不在当前表单允许的上传范围内。');
  }
  if (!owns()) return null;
  const data = await file.readBase64();
  if (!owns()) return null;
  const padding = data.endsWith('==') ? 2 : data.endsWith('=') ? 1 : 0;
  if (data.length !== Math.ceil(file.size / 3) * 4 || data.length / 4 * 3 - padding !== file.size
    || !/^[A-Za-z0-9+/]+={0,2}$/.test(data)) throw new Error('读取文件内容失败，请重新选择。');

  const { version } = policy;
  const scope = target.scope;
  const previous = version ? (input.token ?? await readAttachmentParentVersion(target, version.tokenField, owns, request)) : null;
  if (!owns() || (version && !previous)) return null;
  let result;
  try {
    const reply = await request({
      intent: 'file.upload', context: asDict(scope.context),
      params: { ...scope, model: target.model, res_id: target.id, name: file.name, mimetype, data,
        ...(previous ? { if_match: previous, return_fields: [...attachmentParentReturnFields] } : {}) },
    });
    if (!owns()) return null;
    result = readAttachmentUploadReceipt(reply, target.model, target.id, policy.effect, previous);
  } catch (error) {
    if (!owns()) return null;
    if (version) rememberVersion(null);
    if (version && asDict(error).reason_code === version.conflictReasonCode) {
      try {
        const fresh = await readAttachmentParentVersion(target, version.tokenField, owns, request);
        if (!fresh) return null;
        rememberVersion(fresh);
      } catch {
        throw new Error('父记录已更新，但暂无法重新读取。请重新加载后再上传。');
      }
      throw new Error('父记录已更新，已重新读取版本。请重新选择附件上传。');
    }
    throw error;
  }
  if (version) rememberVersion(result.token ?? null);
  return result;
}
