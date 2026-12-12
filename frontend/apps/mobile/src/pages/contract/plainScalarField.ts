export type PlainScalarType = 'boolean' | 'char' | 'text';
export type PlainScalarPolicy = { type: PlainScalarType; label: string; size?: unknown; trim?: unknown; required?: boolean };

export function isPlainScalarType(type: string): type is PlainScalarType {
  return type === 'boolean' || type === 'char' || type === 'text';
}

export function plainScalarControl(type: string, widget: string) {
  if (type === 'boolean') return widget === 'checkbox' ? 'switch' : null;
  if ((type === 'char' || type === 'text') && (widget === 'input' || widget === 'textarea')) {
    return type === 'text' || widget === 'textarea' ? 'textarea' : 'input';
  }
  return null;
}

export function plainTextInput(value: unknown) {
  return typeof value === 'string' ? value : '';
}

export function normalizePlainScalarValue(value: unknown, policy: PlainScalarPolicy): string | boolean | undefined {
  if (value === undefined || value === null) return undefined;
  if (policy.type === 'boolean') {
    if (typeof value === 'boolean') return value;
    throw new Error(`「${policy.label}」只接受开关状态。`);
  }
  if (typeof value !== 'string' && value !== false) throw new Error(`「${policy.label}」只接受文本。`);
  if (policy.trim !== undefined && typeof policy.trim !== 'boolean') {
    throw new Error(`「${policy.label}」的空白处理声明无效。`);
  }
  const text = policy.trim === true ? plainTextInput(value).trim() : plainTextInput(value);
  const size = policy.size;
  if (size !== undefined) {
    if (typeof size !== 'number' || !Number.isSafeInteger(size) || size < 1) {
      throw new Error(`「${policy.label}」的长度声明无效。`);
    }
    if (Array.from(text).length > size) throw new Error(`「${policy.label}」最多允许 ${size} 个字符。`);
  }
  return text;
}

export function matchesPlainScalarBaseline(wire: string | boolean | undefined, original: unknown, type: PlainScalarType) {
  if (wire === original) return true;
  return type !== 'boolean' && wire === '' && (original === false || original === null || original === undefined);
}

export function plainScalarOnchangeValue(value: unknown, original: unknown, policy: PlainScalarPolicy) {
  if (value !== original) return normalizePlainScalarValue(value, policy);
  // The authority already returned this value. Keep original text and omit unrecognized historical shapes.
  if (policy.type === 'boolean') return typeof value === 'boolean' ? value : undefined;
  return typeof value === 'string' || value === false ? value : undefined;
}

export function plainScalarWriteValue(
  value: unknown, original: unknown, policy: PlainScalarPolicy, operation: 'create' | 'write',
): string | boolean | undefined {
  if (operation === 'write' && value === original) return undefined;
  const settled = normalizePlainScalarValue(value, policy);
  if (policy.required && (settled === undefined || (policy.type !== 'boolean' && settled === ''))) {
    throw new Error(`请填写「${policy.label}」。`);
  }
  if ((operation === 'write' || settled === '') && matchesPlainScalarBaseline(settled, original, policy.type)) return undefined;
  return settled;
}
