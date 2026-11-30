import { resolveContractV2CalendarProfile } from './v2/store';
import type { ContractV2NormalizedStore } from './v2/types';

type Dict = Record<string, unknown>;
const SUPPORTED_CALENDAR_SCALES = new Set(['month']);

export type CalendarSurfaceModel = {
  ok: boolean;
  reasonCode: string;
  dateStart: string;
  dateStop: string;
  color: string;
  defaultScale: string;
  eventOpenPopup: boolean;
  fieldNames: string[];
  events: CalendarSurfaceEvent[];
  invalidDateCount: number;
  sourceAuthority: Dict;
};

export type CalendarSurfaceEvent = {
  key: string;
  recordId: number | string;
  title: string;
  start: Date;
  end: Date;
  colorValue: string;
  record: Dict;
};

function asDict(value: unknown): Dict {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Dict : {};
}

function text(value: unknown): string {
  return String(value ?? '').trim();
}

function displayTitle(record: Dict, fieldNames: string[]): string {
  const preferred = ['display_name', 'name', ...fieldNames];
  for (const field of preferred) {
    const value = record[field];
    const label = Array.isArray(value) ? text(value[1]) : text(value);
    if (label) return label;
  }
  return `#${text(record.id)}`;
}

function parseDateValue(value: unknown): Date | null {
  const raw = text(value);
  if (!raw) return null;
  const parsed = new Date(raw.includes(' ') ? raw.replace(' ', 'T') : `${raw}T00:00:00`);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function resolveCalendarSurfaceModel(
  store: ContractV2NormalizedStore | null,
  records: Dict[],
): CalendarSurfaceModel {
  const profile = resolveContractV2CalendarProfile(store);
  const authority = asDict(profile.sourceAuthority);
  const fieldNames = Array.isArray(profile.fieldNames)
    ? profile.fieldNames.map(text).filter(Boolean)
    : [];
  const dateStart = text(profile.dateStart);
  const dateStop = text(profile.dateStop);
  const color = text(profile.color);
  const defaultScale = text(profile.defaultScale);
  const scaleSupported = SUPPORTED_CALENDAR_SCALES.has(defaultScale);
  const expectedAuthorities = ['ir.ui.view', 'ir.model.fields', 'ir.actions.act_window'];
  const authorityOk = authority.kind === 'native_calendar_view_projection'
    && authority.runtime_carrier === 'ui.contract.v2.layoutContract.calendarProfile'
    && authority.projection_only === true
    && authority.no_business_fact_authority === true
    && Array.isArray(authority.authorities)
    && authority.authorities.length === expectedAuthorities.length
    && authority.authorities.every((value, index) => value === expectedAuthorities[index]);
  const events: CalendarSurfaceEvent[] = [];
  let invalidDateCount = 0;
  records.forEach((record, index) => {
    const start = parseDateValue(record[dateStart]);
    if (!start) {
      invalidDateCount += 1;
      return;
    }
    const stop = parseDateValue(record[dateStop]) || start;
    const end = stop.getTime() >= start.getTime() ? stop : start;
    const rawColor = record[color];
    events.push({
      key: `${text(record.id) || index}:${start.toISOString()}`,
      recordId: record.id as number | string,
      title: displayTitle(record, fieldNames),
      start,
      end,
      colorValue: Array.isArray(rawColor) ? text(rawColor[0]) : text(rawColor),
      record,
    });
  });
  events.sort((left, right) => left.start.getTime() - right.start.getTime()
    || left.title.localeCompare(right.title));
  const ok = Boolean(
    dateStart
    && dateStop
    && dateStart !== dateStop
    && authorityOk
    && scaleSupported,
  );
  return {
    ok,
    reasonCode: !dateStart || !dateStop || dateStart === dateStop
      ? 'CALENDAR_DATE_SLOTS_MISSING'
      : !authorityOk
        ? 'CALENDAR_SOURCE_AUTHORITY_MISSING'
        : !scaleSupported ? 'CALENDAR_SCALE_UNSUPPORTED' : '',
    dateStart,
    dateStop,
    color,
    defaultScale,
    eventOpenPopup: profile.eventOpenPopup === true,
    fieldNames,
    events: ok ? events : [],
    invalidDateCount,
    sourceAuthority: authority,
  };
}
