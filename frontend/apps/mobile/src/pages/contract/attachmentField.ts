import { asDict } from './primaryRecordSource';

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
  const display = asDict(record.__display_values);
  const rows = owns(display, field) ? display[field] : undefined;
  const labels = new Map<number, string>();
  if (Array.isArray(rows)) {
    for (const item of rows) {
      const row = asDict(item);
      const label = fileLabel(row.label);
      if (label && isAttachmentId(row.id) && ids.has(row.id) && !labels.has(row.id)) labels.set(row.id, label);
    }
  }
  const count = `${ids.size} 份附件`;
  const names = [...ids].slice(0, 3).flatMap(id => labels.get(id) || []);
  return names.length ? `${names.join('、')}（${count}）` : count;
}
