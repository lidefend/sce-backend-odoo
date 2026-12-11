import { isReferenceType, referenceDisplay } from '../../../../../packages/schema/src/referenceWire';
export { referenceDisplay };

type Dict = Record<string, unknown>;
type StructuredDataType = 'json' | 'properties';

export function isStructuredDataType(type: string): type is StructuredDataType {
  return type === 'json' || type === 'properties';
}

export function isReadonlyStructuredType(type: string) {
  return isStructuredDataType(type) || isReferenceType(type) || type === 'properties_definition';
}

export function isReadableStructuredField(field: { fieldType: string; visible: boolean; technical: boolean; widgetAuth: string }) {
  return isReadonlyStructuredType(field.fieldType) && field.fieldType !== 'properties_definition'
    && field.visible && !field.technical && (field.widgetAuth === '' || ['read', 'edit', 'admin'].includes(field.widgetAuth));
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
