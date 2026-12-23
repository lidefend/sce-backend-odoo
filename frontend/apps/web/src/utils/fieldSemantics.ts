import type { FieldDescriptor } from '@sc/schema';
import { contractGapError } from '../app/contract/contractGap';
import { runtimeIntlLocale } from './localizedDisplay';

/**
 * 字段语义单一权威。
 *
 * 集合（列表）与记录／表单必须消费同一份字段类型归一、空值口径与取值格式化规则；
 * 任何页面不得自行重新分支字段类型或重新定义空值、布尔、日期、附件检测口径。
 * 本模块只承载平台通用表达，不含行业、客户或低代码配置语义。
 */

export type CanonicalFieldType =
  | 'boolean'
  | 'integer'
  | 'float'
  | 'monetary'
  | 'selection'
  | 'many2one'
  | 'one2many'
  | 'many2many'
  | 'date'
  | 'datetime'
  | 'char'
  | 'text'
  | 'html'
  | 'binary'
  | 'json'
  | 'unknown';

const CANONICAL_FIELD_TYPES: ReadonlySet<string> = new Set([
  'boolean',
  'integer',
  'float',
  'monetary',
  'selection',
  'many2one',
  'one2many',
  'many2many',
  'date',
  'datetime',
  'char',
  'text',
  'html',
  'binary',
  // JSON 字段没有任何客户端编辑控件；类型必须在归一后仍可识别，只读展示才能
  // 按契约输出真实 JSON 文本，而不是退化成空文本或 `[object Object]`。
  'json',
]);

export const FIELD_VALUE_EMPTY_TEXT = '--';
export const FIELD_VALUE_TRUE_TEXT = '是';
export const FIELD_VALUE_FALSE_TEXT = '否';

export const ATTACHMENT_REFERENCE_URL_SOURCE = '(?:legacy-file-id|legacy-file|https?|file):\\/\\/|\\/web\\/content\\/';

const ATTACHMENT_REFERENCE_PATTERN = new RegExp(`\\|\\s*(?:${ATTACHMENT_REFERENCE_URL_SOURCE})`, 'i');

const TEMPORAL_PATTERN = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?(?:Z|[+-]\d{2}:?\d{2})?$/;

export type FieldTypeSource =
  | Pick<FieldDescriptor, 'ttype' | 'type'>
  | { ttype?: unknown; type?: unknown }
  | string
  | null
  | undefined;

function firstNonEmptyText(...candidates: unknown[]): string {
  for (const candidate of candidates) {
    if (candidate === null || candidate === undefined) continue;
    const text = String(candidate).trim();
    if (text) return text;
  }
  return '';
}

export function normalizeFieldType(source: FieldTypeSource): CanonicalFieldType {
  // 既有消费方用 `ttype || type` 解析字段类型：`ttype` 为空串时必须回退到 `type`，
  // 否则 `{ ttype: '', type: 'boolean' }` 会丢失布尔语义。
  const raw = typeof source === 'string'
    ? source
    : firstNonEmptyText(
      (source as { ttype?: unknown } | null | undefined)?.ttype,
      (source as { type?: unknown } | null | undefined)?.type,
    );
  const normalized = raw.trim().toLowerCase();
  return (CANONICAL_FIELD_TYPES.has(normalized) ? normalized : 'unknown') as CanonicalFieldType;
}

export function isNumericFieldType(type: string): boolean {
  return type === 'integer' || type === 'float' || type === 'monetary';
}

export function isTemporalFieldType(type: string): boolean {
  return type === 'date' || type === 'datetime';
}

export function isBooleanFieldType(type: string): boolean {
  return type === 'boolean';
}

export function isSelectionFieldType(type: string): boolean {
  return type === 'selection';
}

export function isScalarRelationFieldType(type: string): boolean {
  return type === 'many2one';
}

export function isJsonFieldType(type: string): boolean {
  return type === 'json';
}

export function isRelationCollectionFieldType(type: string): boolean {
  return type === 'one2many' || type === 'many2many';
}

export function isEmptyFieldValue(value: unknown): boolean {
  return value === null || value === undefined || value === '';
}

export function numericFieldValue(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value !== 'string') return null;
  const normalized = value.replace(/,/g, '').trim();
  if (!normalized) return null;
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

export function formatNumericFieldValue(
  value: unknown,
  type: string,
  options?: { locale?: string; digits?: [number, number] },
): string | null {
  const hasDeclaredDigits = options?.digits !== undefined;
  const declaredScale = Array.isArray(options?.digits) && options.digits.length === 2
    ? Number(options.digits[1])
    : null;
  const validDeclaredScale = declaredScale !== null
    && Number.isInteger(declaredScale)
    && declaredScale >= 0
    && declaredScale <= 20;
  if (type === 'float' && hasDeclaredDigits && !validDeclaredScale) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'field.(float).digits.invalid',
      requiredDeclarationLayer: 'P0:smart_core:field_descriptor_digits_projection',
    }, '浮点字段声明了非法精度 digits');
  }
  const parsed = numericFieldValue(value);
  if (parsed === null) return null;
  const fractionDigits = type === 'integer'
    ? 0
    : validDeclaredScale
      ? declaredScale
      : null;
  const locale = runtimeIntlLocale(options?.locale);
  return parsed.toLocaleString(locale, {
    maximumFractionDigits: fractionDigits ?? 20,
    minimumFractionDigits: fractionDigits ?? 0,
  });
}

/**
 * 日期／时间取值的统一解析与呈现。集合按 compact 保持列表密度，记录／表单按 full 保留秒，
 * 两者共用同一解析规则，差异是声明式的呈现档位而不是各写一套。
 */
export type TemporalDisplayProfile = 'compact' | 'full';
export type TemporalKind = 'date' | 'datetime';

export function formatTemporalFieldValue(
  value: unknown,
  kind: TemporalKind,
  profile: TemporalDisplayProfile = 'compact',
  timeZone = '',
): string {
  const text = String(value ?? '').trim();
  if (!text) return '';
  const match = text.match(TEMPORAL_PATTERN);
  if (!match) return '';
  const [, date, hour = '00', minute = '00', second = '00'] = match;
  if (kind === 'date') return date;
  let displayDate = date;
  let displayHour = hour;
  let displayMinute = minute;
  let displaySecond = second;
  if (timeZone) {
    const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(text)
      ? text.replace(' ', 'T')
      : `${date}T${hour}:${minute}:${second}Z`;
    const instant = new Date(normalized);
    if (Number.isNaN(instant.getTime())) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'field.(datetime).value',
        requiredDeclarationLayer: 'P0:smart_core:temporal_value_projection',
      }, `时间字段值无法按 ISO 时间解释: ${text}`);
    }
    try {
      const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hourCycle: 'h23',
      }).formatToParts(instant);
      const part = (type: Intl.DateTimeFormatPartTypes) => (
        parts.find((item) => item.type === type)?.value || ''
      );
      displayDate = `${part('year')}-${part('month')}-${part('day')}`;
      displayHour = part('hour');
      displayMinute = part('minute');
      displaySecond = part('second');
    } catch {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'runtime.user_timezone',
        requiredDeclarationLayer: 'P0:smart_core:user_timezone_authority',
      }, `运行时用户时区无效: ${timeZone}`);
    }
  }
  return profile === 'full'
    ? `${displayDate} ${displayHour}:${displayMinute}:${displaySecond}`
    : `${displayDate} ${displayHour}:${displayMinute}`;
}

export function formatLocalizedTimestamp(value: string, locale = '', timeZone?: string): string {
  const match = value.match(TEMPORAL_PATTERN);
  if (!match?.[2]) return value;
  // Older Odoo responses carried UTC datetimes without an explicit offset.
  const iso = value.replace(' ', 'T');
  const instant = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`);
  if (Number.isNaN(instant.getTime())) return value;
  return new Intl.DateTimeFormat(runtimeIntlLocale(locale), {
    timeZone,
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).format(instant);
}

export function containsAttachmentReference(value: unknown): boolean {
  return ATTACHMENT_REFERENCE_PATTERN.test(String(value ?? ''));
}

export function containsAttachmentReferenceIn(value: unknown): boolean {
  if (Array.isArray(value)) return value.some((item) => containsAttachmentReference(item));
  return containsAttachmentReference(value);
}

/**
 * Attachment actions are a declared business capability. A URL-shaped string
 * is not enough to turn an ordinary field into an attachment surface.
 */
export function hasDeclaredAttachmentIdentity(source: {
  relation?: unknown;
  attachmentRole?: unknown;
} | null | undefined): boolean {
  const relation = String(source?.relation || '').trim();
  const role = String(source?.attachmentRole || '').trim();
  return relation === 'ir.attachment' && Boolean(role);
}
