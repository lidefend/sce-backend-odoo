type ReferenceType = 'reference' | 'many2one_reference';

export function isReferenceType(type: string): type is ReferenceType {
  return type === 'reference' || type === 'many2one_reference';
}

function isModel(value: unknown): value is string {
  return typeof value === 'string' && /^[a-zA-Z_][\w]*(?:\.[a-zA-Z_]\w*)*$/.test(value);
}

function positiveId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function referenceDisplay(type: ReferenceType, fieldCode: string, modelField: string, record: Record<string, unknown>): string {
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
