import type { ChatterAttachment, ChatterTimelineEntry, CollaborationUserOption } from '../../api/chatter';
import type { ContractV2CollaborationTimelineScope } from '../../app/contracts/v2/types';
import type { ScIconName } from '../../components/design-system/scIcon';
import { normalizeLocale } from '../../utils/localizedDisplay';
import type { NativeChatterAction } from './types';

export type ProfessionalCollaborationCapability = 'comment' | 'attachment' | 'activity' | 'follower';
export type ProfessionalCollaborationReadiness = 'ready' | 'fail_closed';
export type CollaborationTimelineScopeView = {
  scope: ContractV2CollaborationTimelineScope;
  label: string;
  emptyLabel: string;
  count?: number;
};

const COLLABORATION_SCOPE_PRESENTATION: Readonly<Record<ContractV2CollaborationTimelineScope, {
  label: string;
  emptyLabel: string;
}>> = Object.freeze({
  activity: { label: '动态', emptyLabel: '暂无动态' },
  todo: { label: '待办', emptyLabel: '暂无待办' },
  attachments: { label: '附件', emptyLabel: '暂无附件' },
  audit: { label: '操作记录', emptyLabel: '暂无操作记录' },
});

export function collaborationTimelineScopeViews(input: {
  scopes: readonly ContractV2CollaborationTimelineScope[];
  auditAuthorized: boolean;
  counts?: Partial<Record<ContractV2CollaborationTimelineScope, number>>;
}): CollaborationTimelineScopeView[] {
  return input.scopes
    .filter((scope) => scope !== 'audit' || input.auditAuthorized)
    .map((scope) => {
      const presentation = COLLABORATION_SCOPE_PRESENTATION[scope];
      const count = input.counts?.[scope];
      return {
        scope,
        ...presentation,
        ...(typeof count === 'number' && Number.isInteger(count) && count >= 0 ? { count } : {}),
      };
    });
}

export function collaborationTimelineScopePresentation(scope: ContractV2CollaborationTimelineScope) {
  return COLLABORATION_SCOPE_PRESENTATION[scope];
}

const COLLABORATION_AUTHORITY_ABSENCE_REASONS = new Set([
  'NOT_FOUND',
  'MISSING_RECORD',
  'PERMISSION_DENIED',
  'PROJECT_SCOPE_DENIED',
  'RECORD_SCOPE_DENIED',
]);

/**
 * The collaboration timeline is a rebuildable projection whose authority applies
 * the current business scope. When that authority reports the record as absent or
 * out of scope while the record page itself loaded, the timeline has no content
 * for this record. That must project as a declared neutral state, never as a
 * record-level error: the raw message would tell the user the record does not
 * exist on a page that renders it. Genuine system/network failures stay errors.
 */
export function isCollaborationAuthorityAbsence(cause: unknown): boolean {
  if (!cause || typeof cause !== 'object') return false;
  const reason = String((cause as { reasonCode?: unknown }).reasonCode || '').trim().toUpperCase();
  if (reason && COLLABORATION_AUTHORITY_ABSENCE_REASONS.has(reason)) return true;
  const status = Number((cause as { status?: unknown }).status || 0);
  return status === 403 || status === 404;
}

export function collaborationCapabilityReadiness(input: {
  hasCommentAction: boolean;
  hasAttachmentAuthority: boolean;
  hasActivityAction: boolean;
  hasFollowerAuthority: boolean;
}): Readonly<Record<ProfessionalCollaborationCapability, ProfessionalCollaborationReadiness>> {
  return Object.freeze({
    comment: input.hasCommentAction ? 'ready' : 'fail_closed',
    attachment: input.hasAttachmentAuthority ? 'ready' : 'fail_closed',
    activity: input.hasActivityAction ? 'ready' : 'fail_closed',
    follower: input.hasFollowerAuthority ? 'ready' : 'fail_closed',
  });
}

export function visibleCollaborationTimeline(entries: readonly ChatterTimelineEntry[]): ChatterTimelineEntry[] {
  return entries.filter((entry) => entry.type !== 'audit');
}

export function canDownloadCollaborationAttachment(entry: ChatterTimelineEntry): boolean {
  return entry.type === 'attachment'
    && canDownloadAttachment(entry.attachment);
}

export function canDownloadAttachment(attachment: ChatterAttachment | undefined): boolean {
  return attachment?.can_download === true
    && attachment.download_intent === 'file.download'
    && Number(attachment.id || 0) > 0;
}

export function canDeleteCollaborationAttachment(entry: ChatterTimelineEntry): boolean {
  return entry.type === 'attachment'
    && entry.attachment?.can_delete === true
    && entry.attachment.delete_intent === 'chatter.attachment.delete'
    && Number(entry.attachment.id || entry.id || 0) > 0;
}

export function canUpdateCollaborationActivity(
  entry: ChatterTimelineEntry,
  action: 'done' | 'cancel',
): boolean {
  if (entry.type !== 'activity'
    || entry.activity?.update_intent !== 'chatter.activity.update'
    || Number(entry.activity.id || entry.id || 0) <= 0) return false;
  return action === 'done'
    ? entry.activity?.can_complete === true
    : entry.activity?.can_cancel === true;
}

export function canReplyCollaborationMessage(entry: ChatterTimelineEntry): boolean {
  return entry.type === 'message'
    && entry.message?.can_reply === true
    && entry.message.reply_intent === 'chatter.post'
    && Number(entry.message.id || entry.id || 0) > 0;
}

export function canDeleteCollaborationMessage(entry: ChatterTimelineEntry): boolean {
  return entry.type === 'message'
    && entry.message?.can_delete === true
    && entry.message.delete_intent === 'chatter.message.delete'
    && Number(entry.message.id || entry.id || 0) > 0;
}

export function mergeCollaborationUserOptions(
  previous: CollaborationUserOption[],
  incoming: CollaborationUserOption[],
  selectedIds: number[],
) {
  const selected = new Set(selectedIds.map((id) => Number(id)).filter((id) => id > 0));
  const merged = new Map<number, CollaborationUserOption>();
  previous.forEach((item) => {
    const id = Number(item.id || 0);
    if (id > 0 && selected.has(id)) merged.set(id, item);
  });
  incoming.forEach((item) => {
    const id = Number(item.id || 0);
    if (id > 0) merged.set(id, item);
  });
  return Array.from(merged.values());
}

export function canExecuteCollaborationCreateAction(
  action: NativeChatterAction | null | undefined,
  mode: string,
): boolean {
  const expectedIntent = mode === 'activity'
    ? 'chatter.activity.schedule'
    : mode === 'message' || mode === 'note'
      ? 'chatter.post'
      : '';
  return Boolean(
    action?.enabled === true
    && expectedIntent
    && action.mode === mode
    && action.payload?.execute_intent === expectedIntent
  );
}

export function collaborationActionAllowsNotificationRecipients(
  action: NativeChatterAction | null | undefined,
): boolean {
  return action?.mode === 'message'
    && action.payload?.allows_notification_recipients === true;
}

export function collaborationActionDeclaresField(
  action: NativeChatterAction | null | undefined,
  name: string,
): boolean {
  const fields = action?.payload?.fields;
  return Array.isArray(fields) && fields.some((field) => (
    Boolean(field)
    && typeof field === 'object'
    && !Array.isArray(field)
    && (field as Record<string, unknown>).name === name
  ));
}

export function formatCollaborationTimelineMeta(value: string, locale = 'zh-CN'): string {
  const resolvedLocale = (normalizeLocale(locale) || 'zh_CN').replace('_', '-');
  return String(value || '').replace(
    /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?/g,
    (raw) => {
      const parsed = new Date(raw);
      if (Number.isNaN(parsed.getTime())) return raw;
      return new Intl.DateTimeFormat(resolvedLocale, {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hour12: false,
      }).format(parsed);
    },
  );
}

// 文件大小格式化
export function formatFileSize(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// 文件类型友好显示
const MIMETYPE_LABELS: Record<string, string> = {
  'text/plain': '文本文件',
  'text/csv': 'CSV 表格',
  'text/html': 'HTML 页面',
  'application/pdf': 'PDF 文档',
  'application/msword': 'Word 文档',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'Word 文档',
  'application/vnd.ms-excel': 'Excel 表格',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'Excel 表格',
  'application/vnd.ms-powerpoint': 'PPT 演示',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'PPT 演示',
  'application/json': 'JSON 数据',
  'application/xml': 'XML 数据',
  'application/zip': 'ZIP 压缩包',
  'application/x-rar-compressed': 'RAR 压缩包',
  'application/x-tar': 'TAR 归档',
  'application/gzip': 'GZIP 压缩',
  'image/png': 'PNG 图片',
  'image/jpeg': 'JPEG 图片',
  'image/gif': 'GIF 图片',
  'image/svg+xml': 'SVG 矢量图',
  'image/webp': 'WebP 图片',
  'audio/mpeg': 'MP3 音频',
  'audio/wav': 'WAV 音频',
  'video/mp4': 'MP4 视频',
  'video/webm': 'WebM 视频',
};

export function formatMimeType(mimetype?: string): string {
  if (!mimetype) return '文件';
  return MIMETYPE_LABELS[mimetype] || mimetype.split('/')[1]?.toUpperCase() || '文件';
}

const MIMETYPE_ICONS: Record<string, ScIconName> = {
  'text/plain': 'file-text',
  'text/csv': 'file-csv',
  'application/pdf': 'file-pdf',
  'application/msword': 'file-word',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'file-word',
  'application/vnd.ms-excel': 'file-excel',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'file-excel',
  'application/vnd.ms-powerpoint': 'file-powerpoint',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'file-powerpoint',
  'application/zip': 'file-zip',
  'application/x-rar-compressed': 'file-zip',
  'image/png': 'file-image',
  'image/jpeg': 'file-image',
  'image/gif': 'file-image',
  'audio/mpeg': 'music',
  'video/mp4': 'video',
};

export function getFileIcon(mimetype?: string): ScIconName {
  if (!mimetype) return 'attach';
  return MIMETYPE_ICONS[mimetype] || 'attach';
}

// 解析附件条目信息（从 body/title 中提取文件名、类型、大小）
export interface ParsedAttachmentInfo {
  name: string;
  mimetype?: string;
  size?: number;
  sizeLabel?: string;
  typeLabel?: string;
  icon: ScIconName;
}

export function parseAttachmentEntry(entry: ChatterTimelineEntry): ParsedAttachmentInfo {
  const attachment = entry.attachment;
  const name = attachment?.name || entry.title || entry.body || '未命名文件';

  // 尝试从 body 中解析 mimetype 和大小（格式："filename mimetype · size"）
  let mimetype = attachment?.mimetype;
  let size: number | undefined;

  if (!mimetype || !size) {
    const bodyText = entry.body || '';
    const mimetypeMatch = bodyText.match(/([a-z]+\/[a-z0-9.+-]+)/i);
    if (mimetypeMatch && !mimetype) {
      mimetype = mimetypeMatch[1];
    }
    const sizeMatch = bodyText.match(/·\s*(\d+)\s*$/);
    if (sizeMatch) {
      size = parseInt(sizeMatch[1], 10);
    }
  }

  return {
    name,
    mimetype,
    size,
    sizeLabel: size !== undefined ? formatFileSize(size) : undefined,
    typeLabel: formatMimeType(mimetype),
    icon: getFileIcon(mimetype),
  };
}

// 消息条目解析
export interface ParsedMessageInfo {
  author: string;
  body: string;
  changes: ParsedMessageChange[];
  attachments: ParsedMessageAttachment[];
  at?: string;
  atLabel?: string;
  icon: ScIconName;
}

export interface ParsedMessageAttachment {
  id: number;
  name: string;
  mimetype: string;
  sizeLabel?: string;
  typeLabel: string;
  icon: ScIconName;
}

export interface ParsedMessageChange {
  field: string;
  label: string;
  oldLabel: string;
  newLabel: string;
}

function formatTrackingValue(value: string | null | undefined): string {
  return value == null || String(value).trim() === '' ? '空' : String(value);
}

export function parseMessageEntry(entry: ChatterTimelineEntry, locale = 'zh-CN'): ParsedMessageInfo {
  // Author and body are independent server fields; absent optional author stays blank.
  return {
    author: entry.message?.author_name ?? '',
    body: entry.body ?? '',
    changes: (entry.changes ?? []).map((change) => ({
      field: change.field,
      label: change.label,
      oldLabel: formatTrackingValue(change.old),
      newLabel: formatTrackingValue(change.new),
    })),
    attachments: (entry.message?.attachments ?? [])
      .filter((attachment) => Number(attachment.id || 0) > 0)
      .map((attachment) => ({
        id: Number(attachment.id),
        name: String(attachment.name || '未命名文件'),
        mimetype: String(attachment.mimetype || ''),
        sizeLabel: attachment.file_size && attachment.file_size > 0
          ? formatFileSize(attachment.file_size)
          : undefined,
        typeLabel: formatMimeType(attachment.mimetype),
        icon: getFileIcon(attachment.mimetype),
      })),
    at: entry.at,
    atLabel: entry.at ? formatCollaborationTimelineMeta(entry.at, locale) : undefined,
    icon: 'chat',
  };
}

// 活动条目解析
export interface ParsedActivityInfo {
  title: string;
  assignee?: string;
  deadline?: string;
  deadlineLabel?: string;
  activityType?: string;
  canComplete: boolean;
  canCancel: boolean;
  at?: string;
  atLabel?: string;
  icon: ScIconName;
  status: 'pending' | 'overdue' | 'unknown';
  statusLabel: string;
}

export function parseActivityEntry(entry: ChatterTimelineEntry, locale = 'zh-CN'): ParsedActivityInfo {
  const activity = entry.activity || {};
  const title = entry.title || entry.body || '待办活动';
  const deadline = activity.deadline ? new Date(activity.deadline) : undefined;
  const status: ParsedActivityInfo['status'] = activity.status === 'pending' || activity.status === 'overdue'
    ? activity.status
    : 'unknown';
  const statusLabel = activity.status_label || '状态未知';

  return {
    title,
    assignee: activity.assignee_name,
    deadline: activity.deadline,
    deadlineLabel: deadline ? formatCollaborationTimelineMeta(activity.deadline!, locale) : undefined,
    activityType: activity.activity_type,
    canComplete: Boolean(activity.can_complete),
    canCancel: Boolean(activity.can_cancel),
    at: entry.at,
    atLabel: entry.at ? formatCollaborationTimelineMeta(entry.at, locale) : undefined,
    icon: 'calendar',
    status,
    statusLabel,
  };
}
