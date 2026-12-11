import { asDict } from './primaryRecordSource';

export type TemporalFieldType = 'date' | 'datetime';
export type TemporalParts = { date: string; time: string };
export type TemporalPolicy = { type: TemporalFieldType; label: string; required: boolean; timezone?: string };

export function isTemporalFieldType(type: string): type is TemporalFieldType {
  return type === 'date' || type === 'datetime';
}

export function temporalAuthority(type: string, raw: unknown) {
  const declaration = asDict(raw);
  if (declaration.kind !== type) return null;
  if (type === 'date' && declaration.timezoneAuthority === 'not_applicable') return 'not_applicable';
  if (type === 'datetime' && (declaration.timezoneAuthority === 'user' || declaration.timezoneAuthority === 'record')) {
    return declaration.timezoneAuthority;
  }
  return null;
}

const timeZoneFormatters = new Map<string, Intl.DateTimeFormat>();
function zoneFormatter(timeZone: string): Intl.DateTimeFormat {
  const existing = timeZoneFormatters.get(timeZone);
  if (existing) return existing;
  const formatter = new Intl.DateTimeFormat('en-GB', {
    timeZone, calendar: 'gregory', numberingSystem: 'latn', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  });
  // Some terminals expose Intl but do not support zoned date parts.
  if (typeof formatter.formatToParts !== 'function' || !formatter.resolvedOptions().timeZone) {
    throw new Error('当前终端缺少时区转换能力。');
  }
  timeZoneFormatters.set(timeZone, formatter);
  return formatter;
}

export function readUserTimeZone(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) return '';
  const zone = value.trim();
  try {
    zoneFormatter(zone);
    return zone;
  } catch {
    return '';
  }
}

export function readCalendarDate(value: unknown): string | null {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000')) return null;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value ? value : null;
}

function readClockTime(value: unknown): string | null {
  return typeof value === 'string' && /^(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d$/.test(value) ? value : null;
}

export function combinePickedTime(value: unknown, previous: string): string | null {
  if (typeof value !== 'string' || !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value)) return null;
  return `${value}:${readClockTime(previous)?.slice(-2) ?? '00'}`;
}

function readInstant(value: unknown): number | null {
  if (typeof value !== 'string') return null;
  const match = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(?:\.0+)?(Z|[+-]\d{2}:?\d{2})?$/.exec(value);
  if (!match || !readCalendarDate(match[1]) || !readClockTime(match[2])) return null;
  const parsed = Date.parse(`${match[1]}T${match[2]}${match[3] || 'Z'}`);
  if (!Number.isFinite(parsed)) return null;
  const year = new Date(parsed).getUTCFullYear();
  return year >= 1 && year <= 9999 ? parsed : null;
}

function wireInstant(ms: number): string {
  const date = new Date(ms);
  if (date.getUTCFullYear() < 1 || date.getUTCFullYear() > 9999) throw new Error('日期时间超出可提交范围。');
  return date.toISOString().slice(0, 19).replace('T', ' ');
}

function partsAt(ms: number, formatter: Intl.DateTimeFormat): TemporalParts {
  const parts = Object.fromEntries(formatter.formatToParts(ms).map(part => [part.type, part.value]));
  const hour = parts.hour === '24' ? '00' : parts.hour;
  return { date: `${parts.year.padStart(4, '0')}-${parts.month}-${parts.day}`, time: `${hour}:${parts.minute}:${parts.second}` };
}

export function datetimeParts(value: unknown, timezone: string): TemporalParts | null {
  const instant = readInstant(value);
  if (instant === null || !timezone) return null;
  try {
    const parts = partsAt(instant, zoneFormatter(timezone));
    return readCalendarDate(parts.date) && readClockTime(parts.time) ? parts : null;
  } catch {
    return null;
  }
}

export function localDatetimeWire(parts: TemporalParts, timezone: string, previous: unknown): string {
  if (!timezone) throw new Error('日期时间缺少可用的用户时区。');
  if (!readCalendarDate(parts.date) || !readClockTime(parts.time)) throw new Error('请选择完整有效的日期和时间。');
  const formatter = zoneFormatter(timezone);
  const old = readInstant(previous);
  const wallTime = `${parts.date} ${parts.time}`;
  const asUtc = Date.parse(`${parts.date}T${parts.time}Z`);
  const matches = (ms: number) => {
    const local = partsAt(ms, formatter);
    return `${local.date} ${local.time}` === wallTime;
  };
  // An unchanged wall time retains the already known instant in an overlap.
  if (old !== null && matches(old)) return wireInstant(old);

  const offsets = new Set<number>();
  const hour = 3600000;
  for (const step of [-36, -24, -12, 0, 12, 24, 36]) {
    const probe = asUtc + step * hour;
    const local = partsAt(probe, formatter);
    offsets.add(Date.parse(`${local.date}T${local.time}Z`) - probe);
  }
  const possible = [...offsets].map(offset => asUtc - offset).filter(ms => Number.isFinite(ms) && matches(ms));
  if (!possible.length) throw new Error('该本地时间因时区切换而不存在，请选择其他时间。');
  if (possible.length > 1) throw new Error('该本地时间因时区切换对应两个时刻，请选择其他时间。');
  return wireInstant(possible[0]);
}

export function temporalEmpty(value: unknown): boolean {
  return value === undefined || value === null || value === false || value === '';
}

export function temporalWireValue(value: unknown, type: TemporalFieldType): string | false | undefined {
  if (value === undefined || value === null) return undefined;
  if (value === false || value === '') return false;
  const instant = type === 'datetime' ? readInstant(value) : null;
  const wire = type === 'date' ? readCalendarDate(value) : instant === null ? null : wireInstant(instant);
  if (!wire) throw new Error(type === 'date' ? '日期值不符合契约。' : '日期时间值不符合契约。');
  return wire;
}

export function sameTemporalValue(left: unknown, right: unknown, type: TemporalFieldType) {
  if (left === right) return true;
  if (temporalEmpty(left) && temporalEmpty(right)) return true;
  try {
    return temporalWireValue(left, type) === temporalWireValue(right, type);
  } catch {
    return false;
  }
}

export function temporalOnchangeValue(value: unknown, original: unknown, type: TemporalFieldType) {
  try {
    return temporalWireValue(value, type);
  } catch (error) {
    if (value !== original) throw error;
    return undefined;
  }
}

export function temporalWriteValue(
  policy: TemporalPolicy | undefined, value: unknown, original: unknown, operation: 'create' | 'write',
): string | false | undefined {
  if (operation === 'write' && value === original) return undefined;
  if (!policy) {
    if (value === original || (value === undefined && original === undefined)) return undefined;
    throw new Error('当前日期字段缺少有效的时间声明。');
  }
  const wire = temporalWireValue(value, policy.type);
  if (policy.required && !wire) throw new Error(`请选择「${policy.label}」。`);
  if (wire === false && temporalEmpty(original)) return undefined;
  if (operation === 'write' && sameTemporalValue(wire, original, policy.type)) return undefined;
  return wire;
}
