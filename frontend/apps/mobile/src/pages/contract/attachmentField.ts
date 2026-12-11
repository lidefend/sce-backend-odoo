import { readAttachmentMemberLabels } from '../../../../../packages/schema/src/attachmentMemberLabels';

type Dict = Record<string, unknown>;

export function isAttachmentField(type: unknown, relation?: unknown) {
  return type === 'binary' || relation === 'ir.attachment';
}

function owns(data: Dict, key: string) {
  return Object.prototype.hasOwnProperty.call(data, key);
}

function isAttachmentId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

function fileLabel(value: unknown) {
  return typeof value === 'string' ? value.trim() : '';
}

export function attachmentFieldText(type: string, field: string, filename: unknown, record: Dict): string {
  if (!owns(record, field) || record[field] === undefined) return '未提供';
  const value = record[field];
  if (value === false || value === null || (type === 'binary' && value === '')) return '无附件';
  if (type === 'binary') {
    if (typeof value !== 'string') return '附件信息不可用';
    const label = typeof filename === 'string' && filename !== field && owns(record, filename)
      ? fileLabel(record[filename]) : '';
    return label || '已附文件';
  }
  if (type === 'many2one') {
    const id = Array.isArray(value) ? value[0] : value;
    if (!isAttachmentId(id)) return '附件信息不可用';
    return (Array.isArray(value) ? fileLabel(value[1]) : '') || '1 份附件';
  }
  if ((type !== 'many2many' && type !== 'one2many') || !Array.isArray(value)) return '附件信息不可用';
  if (!value.length) return '无附件';
  if (!value.every(isAttachmentId)) return '附件信息不可用';
  const ids = new Set(value);
  const count = `${ids.size} 份附件`;
  const names = readAttachmentMemberLabels(field, [...ids].slice(0, 3), record.__display_values).map(({ label }) => label);
  return names.length ? `${names.join('、')}（${count}）` : count;
}
