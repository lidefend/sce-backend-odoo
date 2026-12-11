import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  combinePickedTime, datetimeParts, localDatetimeWire, readCalendarDate, readUserTimeZone,
  sameTemporalValue, temporalAuthority, temporalOnchangeValue, temporalWireValue, temporalWriteValue,
  type TemporalPolicy,
} from '../src/pages/contract/temporalField';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';

const date: TemporalPolicy = { type: 'date', label: '申请日期', required: true };
const datetime: TemporalPolicy = { type: 'datetime', label: '办理时间', required: false, timezone: 'Asia/Shanghai' };

test('requires the published native temporal authority and a valid account zone', () => {
  assert.equal(temporalAuthority('date', { kind: 'date', timezoneAuthority: 'not_applicable' }), 'not_applicable');
  assert.equal(temporalAuthority('datetime', { kind: 'datetime', timezoneAuthority: 'user' }), 'user');
  assert.equal(temporalAuthority('datetime', { kind: 'datetime', timezoneAuthority: 'record' }), 'record');
  assert.equal(temporalAuthority('datetime', { kind: 'datetime', timezoneAuthority: 'not_applicable' }), null);
  assert.equal(temporalAuthority('date', { kind: 'date', timezoneAuthority: 'user' }), null);
  assert.equal(readUserTimeZone(' Asia/Shanghai '), 'Asia/Shanghai');
  assert.equal(readUserTimeZone('record.unknown'), '');
  assert.equal(readUserTimeZone(undefined), '');
});

test('validates the complete calendar date without truncating or converting zones', () => {
  assert.equal(readCalendarDate('2028-02-29'), '2028-02-29');
  for (const value of ['2026-02-29', '2026-04-31', '2026-01-01T23:00:00Z', '1/2/2026', '0000-01-01']) {
    assert.equal(readCalendarDate(value), null);
  }
  assert.equal(temporalWireValue('2026-12-11', 'date'), '2026-12-11');
});

test('presents Odoo UTC values and offset-qualified receipts in the same account zone', () => {
  const expected = { date: '2026-12-12', time: '01:01:22' };
  assert.deepEqual(datetimeParts('2026-12-11 17:01:22', 'Asia/Shanghai'), expected);
  assert.deepEqual(datetimeParts('2026-12-12T01:01:22+08:00', 'Asia/Shanghai'), expected);
  assert.equal(datetimeParts('2026-12-11 17:01:22', ''), null);
  assert.equal(temporalWireValue('2026-12-12T01:01:22+08:00', 'datetime'), '2026-12-11 17:01:22');
});

test('requires both picker components and preserves the existing second', () => {
  assert.equal(combinePickedTime('07:08', '06:09:42'), '07:08:42');
  assert.equal(combinePickedTime('07:08', ''), '07:08:00');
  assert.equal(combinePickedTime('24:00', ''), null);
  assert.throws(() => localDatetimeWire({ date: '', time: '07:08:00' }, 'Asia/Shanghai', false), /完整有效/);
  assert.throws(() => localDatetimeWire({ date: '2026-12-11', time: '' }, 'Asia/Shanghai', false), /完整有效/);
  assert.equal(localDatetimeWire({ date: '2026-12-11', time: '07:08:42' }, 'Asia/Shanghai', null), '2026-12-10 23:08:42');
});

test('converts fractional-hour offsets independently of the process timezone', () => {
  const value = { date: '2026-12-11', time: '00:15:05' };
  assert.equal(localDatetimeWire(value, 'Asia/Kathmandu', false), '2026-12-10 18:30:05');
  assert.deepEqual(datetimeParts('2026-12-10 18:30:05', 'Asia/Kathmandu'), value);
});

test('refuses nonexistent and ambiguous local times while preserving a known overlap instant', () => {
  const skipped = { date: '2026-03-08', time: '02:30:16' };
  const repeated = { date: '2026-11-01', time: '01:30:16' };
  assert.throws(() => localDatetimeWire(skipped, 'America/New_York', false), /不存在/);
  assert.throws(() => localDatetimeWire(repeated, 'America/New_York', false), /两个时刻/);
  assert.equal(localDatetimeWire(repeated, 'America/New_York', '2026-11-01 05:30:16'), '2026-11-01 05:30:16');
  assert.equal(localDatetimeWire(repeated, 'America/New_York', '2026-11-01 06:30:16'), '2026-11-01 06:30:16');
});

test('distinguishes missing defaults, optional clear and required values', () => {
  assert.equal(temporalWireValue(null, 'date'), undefined);
  assert.equal(temporalWireValue('', 'datetime'), false);
  assert.equal(temporalWriteValue(datetime, false, '2026-12-11 12:00:00', 'write'), false);
  assert.equal(temporalWriteValue(datetime, false, undefined, 'create'), undefined);
  assert.throws(() => temporalWriteValue(date, false, '2026-12-11', 'write'), /请选择/);
  assert.throws(() => temporalWriteValue(undefined, '2026-12-12', '2026-12-11', 'write'), /时间声明/);
});

test('does not perform lossy validation on unchanged historical data', () => {
  assert.throws(() => temporalWireValue('2026-12-11 09:10', 'datetime'), /不符合契约/);
  assert.throws(() => temporalWireValue('2026-12-11T09:10:00.125Z', 'datetime'), /不符合契约/);
  assert.throws(() => temporalWireValue('2026-02-30 09:10:00', 'datetime'), /不符合契约/);
  assert.equal(temporalOnchangeValue('legacy', 'legacy', 'datetime'), undefined);
  assert.equal(temporalOnchangeValue('2026-12-12T01:01:22+08:00', 'legacy', 'datetime'), '2026-12-11 17:01:22');
  assert.equal(sameTemporalValue('2026-12-12T01:01:22+08:00', '2026-12-11 17:01:22', 'datetime'), true);
});

test('saves calendar dates and UTC datetimes while keeping draft values intact on rejection', () => {
  const read = { op: 'read', model: 'x.request', ids: [7], fields: ['id', 'date_requested', 'scheduled_at'] };
  const original = { id: 7, date_requested: '2026-12-11', scheduled_at: '2026-12-11 17:01:22' };
  const baseline = captureRecordPersistence(read, {}, original);
  const fields = new Map([['date_requested', 'date'], ['scheduled_at', 'datetime']]);
  const policies = new Map([['date_requested', date], ['scheduled_at', datetime]]);
  const save = (draft: Record<string, unknown>) => buildMobilePersistence(
    baseline, 'write', 'x.request', 7, draft, fields, {}, new Set(), new Map(), new Map(), policies,
  );
  const draft = { ...original, date_requested: '2026-12-12', scheduled_at: '2026-12-13T01:01:22+08:00' };
  assert.deepEqual(save(draft)?.vals, { date_requested: '2026-12-12', scheduled_at: '2026-12-12 17:01:22' });
  assert.equal(save({ ...original, scheduled_at: '2026-12-12T01:01:22+08:00' }), null);
  const invalid = { ...draft, scheduled_at: '2026-12-13' };
  assert.throws(() => save(invalid), /不符合契约/);
  assert.equal(invalid.scheduled_at, '2026-12-13');
});
