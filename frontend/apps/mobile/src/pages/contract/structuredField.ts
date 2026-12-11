type Dict = Record<string, unknown>;
type StructuredDataType = 'json' | 'properties';
type ReferenceType = 'reference' | 'many2one_reference';

export function isStructuredDataType(type: string): type is StructuredDataType {
  return type === 'json' || type === 'properties';
}

function isReferenceType(type: string): type is ReferenceType {
  return type === 'reference' || type === 'many2one_reference';
}

export function isReadonlyStructuredType(type: string) {
  return isStructuredDataType(type) || isReferenceType(type) || type === 'properties_definition';
}

export function isReadableStructuredField(field: { fieldType: string; visible: boolean; technical: boolean; widgetAuth: string }) {
  return isReadonlyStructuredType(field.fieldType) && field.fieldType !== 'properties_definition'
    && field.visible && !field.technical && (field.widgetAuth === '' || ['read', 'edit', 'admin'].includes(field.widgetAuth));
}

function isModel(value: unknown): value is string {
  return typeof value === 'string' && /^[a-zA-Z_][\w]*(?:\.[a-zA-Z_]\w*)*$/.test(value);
}

function positiveId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function referenceDisplay(type: ReferenceType, fieldCode: string, modelField: string, record: Dict): string {
  if (!Object.prototype.hasOwnProperty.call(record, fieldCode)) return '未提供';
  const value = record[fieldCode];
  if (value === undefined || value === null || value === false || value === '') return '—';
  if (type === 'reference') {
    const parts = typeof value === 'string' ? /^([^,]+),([1-9]\d*)$/.exec(value) : null;
    if (!parts || !isModel(parts[1]) || !positiveId(Number(parts[2]))) return '引用值无效';
    return `${parts[1]} #${parts[2]}`;
  }
  if (value === 0) return '—';
  if (!positiveId(value)) return '引用值无效';
  const declaredField = modelField !== fieldCode && /^[A-Za-z_][A-Za-z0-9_]*$/.test(modelField);
  const model = declaredField && Object.prototype.hasOwnProperty.call(record, modelField) ? record[modelField] : undefined;
  return isModel(model) ? `${model} #${value}` : `#${value}（缺少目标模型）`;
}

export function structuredFieldText(type: string, fieldCode: string, modelField: string, record: Dict): string {
  if (isReferenceType(type)) return referenceDisplay(type, fieldCode, modelField, record);
  if (!Object.prototype.hasOwnProperty.call(record, fieldCode) || record[fieldCode] === undefined) return '未提供';
  const value = record[fieldCode];
  if (Array.isArray(value)) return `${value.length} 项`;
  if (value && typeof value === 'object') return '对象';
  return value === null ? 'null' : typeof value === 'string' ? '字符串' : String(value);
}

export function canInspectStructuredValue(type: string, record: Dict, name: string) {
  return isStructuredDataType(type) && Object.prototype.hasOwnProperty.call(record, name) && record[name] !== undefined;
}

export function structuredValuePages(value: unknown, pageSize = 4096): string[] {
  if (!Number.isSafeInteger(pageSize) || pageSize < 2) return [];
  const text = JSON.stringify(value, null, 2);
  if (text === undefined) return [];
  const pages: string[] = [];
  for (let start = 0; start < text.length;) {
    let end = Math.min(start + pageSize, text.length);
    if (end < text.length && /[\uD800-\uDBFF]/.test(text[end - 1]) && /[\uDC00-\uDFFF]/.test(text[end])) end--;
    pages.push(text.slice(start, end));
    start = end;
  }
  return pages;
}
