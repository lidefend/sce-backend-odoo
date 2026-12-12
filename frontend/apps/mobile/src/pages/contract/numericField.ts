export type NumericFieldType = 'integer' | 'float' | 'monetary';
export type NumericFieldPolicy = { type: NumericFieldType; label: string; digits?: unknown; required?: boolean };

export function isNumericFieldType(type: string): type is NumericFieldType {
  return type === 'integer' || type === 'float' || type === 'monetary';
}

function decimalNotation(value: number): string {
  const [coefficient, exponent] = String(Math.abs(value)).split('e');
  const sign = value < 0 ? '-' : '';
  if (exponent === undefined) return sign + coefficient;
  const [whole, fraction = ''] = coefficient.split('.');
  const digits = whole + fraction;
  const point = whole.length + Number(exponent);
  if (point <= 0) return `${sign}0.${'0'.repeat(-point)}${digits}`;
  if (point >= digits.length) return sign + digits.padEnd(point, '0');
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`;
}

function decimalParts(text: string) {
  const match = /^([+-]?)(\d*)(?:\.(\d*))?$/.exec(text);
  if (!match || !(match[2] || match[3])) return null;
  const whole = match[2].replace(/^0+/, '');
  const fraction = (match[3] ?? '').replace(/0+$/, '');
  const sign = match[1] === '-' && (whole || fraction) ? '-' : '';
  return { whole, fraction, normalized: sign + (whole || '0') + (fraction ? `.${fraction}` : '') };
}

export function normalizeNumericValue(value: unknown, policy: NumericFieldPolicy): number | false | undefined {
  if (value === undefined || value === null) return undefined;
  if (value === false || (typeof value === 'string' && !value.trim())) return false;
  const message = `「${policy.label}」请输入有效的${policy.type === 'integer' ? '整数' : '数值'}。`;
  if (typeof value !== 'string' && !(typeof value === 'number' && Number.isFinite(value))) throw new Error(message);
  const parsed = decimalParts(typeof value === 'number' ? decimalNotation(value) : value.trim());
  if (!parsed) throw new Error(message);
  const numeric = Number(parsed.normalized);
  if (!Number.isFinite(numeric) || decimalNotation(numeric) !== parsed.normalized) {
    throw new Error(`「${policy.label}」超出可准确提交的数值范围。`);
  }
  if (policy.type === 'integer' && (parsed.fraction.length || !Number.isSafeInteger(numeric))) throw new Error(message);
  if (policy.digits !== undefined && policy.type !== 'integer') {
    const [precision, scale] = Array.isArray(policy.digits) ? policy.digits : [];
    if (!Array.isArray(policy.digits) || policy.digits.length !== 2
      || !Number.isSafeInteger(precision) || !Number.isSafeInteger(scale) || precision < 1 || scale < 0 || scale > precision) {
      throw new Error(`「${policy.label}」的精度声明无效。`);
    }
    if (parsed.fraction.length > scale || parsed.whole.length > precision - scale) {
      throw new Error(`「${policy.label}」最多允许 ${precision - scale} 位整数和 ${scale} 位小数。`);
    }
  }
  return numeric;
}

export function matchesNumericBaseline(wireValue: number | false | undefined, original: unknown, policy: NumericFieldPolicy) {
  try {
    return wireValue === normalizeNumericValue(original, { ...policy, digits: undefined });
  } catch {
    return false;
  }
}

export function numericWriteValue(
  value: unknown, original: unknown, policy: NumericFieldPolicy, operation: 'create' | 'write',
): number | false | undefined {
  if (operation === 'write' && value === original) return undefined;
  const wire = normalizeNumericValue(value, policy);
  if (policy.required && (wire === undefined || wire === false)) {
    throw new Error(`请填写「${policy.label}」。`);
  }
  if ((operation === 'write' || wire === false) && matchesNumericBaseline(wire, original, policy)) return undefined;
  return wire;
}

export function numericOnchangeValue(value: unknown, original: unknown, policy: NumericFieldPolicy): number | false | undefined {
  // The producer owns values already read from the record, including older precision.
  if (value !== original) return normalizeNumericValue(value, policy);
  try {
    return normalizeNumericValue(value, { ...policy, digits: undefined });
  } catch {
    return undefined;
  }
}

export function numericInputText(value: unknown): string {
  if (typeof value === 'number' && Number.isFinite(value)) return decimalNotation(value);
  return typeof value === 'string' ? value : '';
}
