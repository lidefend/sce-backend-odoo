import type { RecordContextContract, RecordContextOption } from '@sc/schema';
import { optionalDeclaredNumber } from './contract/contractGap';

function asText(value: unknown): string {
  return typeof value === 'string' ? value.trim() : String(value ?? '').trim();
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function normalizeRecordOption(raw: unknown): RecordContextOption | null {
  const row = asRecord(raw);
  const id = Number(row.id || 0);
  if (!Number.isFinite(id) || id <= 0) return null;
  return {
    id,
    name: asText(row.name),
    display_name: asText(row.display_name) || asText(row.name),
    code: asText(row.code),
    company_id: Number(row.company_id || 0) || undefined,
    company_name: asText(row.company_name),
    stage: asText(row.stage),
    owner_id: Number(row.owner_id || 0) || undefined,
    owner_name: asText(row.owner_name),
    operation_strategy: asText(row.operation_strategy),
    operation_strategy_label: asText(row.operation_strategy_label),
    active: row.active === undefined ? undefined : Boolean(row.active),
    request_context: asRecord(row.request_context),
  };
}

function normalizeCompanyOptions(raw: unknown) {
  return Array.isArray(raw)
    ? raw.map((item) => {
      const row = asRecord(item);
      const companyId = Number(row.company_id || 0);
      if (!Number.isFinite(companyId) || companyId <= 0) return null;
      return {
        company_id: companyId,
        company_name: asText(row.company_name),
        active: row.active === undefined ? undefined : Boolean(row.active),
      };
    }).filter(Boolean) as NonNullable<RecordContextContract['company_options']>
    : [];
}

function normalizeOperationOptions(raw: unknown) {
  return Array.isArray(raw)
    ? raw.map((item) => {
      const row = asRecord(item);
      return {
        operation_strategy: asText(row.operation_strategy),
        operation_strategy_label: asText(row.operation_strategy_label),
        active: row.active === undefined ? undefined : Boolean(row.active),
        disabled: row.disabled === undefined ? undefined : Boolean(row.disabled),
        disabled_reason: asText(row.disabled_reason),
      };
    }).filter(Boolean) as NonNullable<RecordContextContract['operation_options']>
    : [];
}

export function decodeRecordContextContract(raw: unknown): RecordContextContract | null {
  const row = asRecord(raw);
  if (!Object.keys(row).length) return null;
  const selector = asRecord(row.selector);
  const persistence = asRecord(row.persistence);
  const selected = normalizeRecordOption(row.selected);
  const options = Array.isArray(row.options)
    ? row.options.map((item) => normalizeRecordOption(item)).filter(Boolean) as RecordContextOption[]
    : [];
  return {
    contract_version: asText(row.contract_version),
    enabled: Boolean(row.enabled),
    source: asText(row.source),
    model: asText(row.model),
    company_id: Number(row.company_id || 0) || selected?.company_id || null,
    company_name: asText(row.company_name) || selected?.company_name || '',
    company_options: normalizeCompanyOptions(row.company_options),
    operation_strategy: asText(row.operation_strategy),
    operation_strategy_label: asText(row.operation_strategy_label),
    operation_options: normalizeOperationOptions(row.operation_options),
    selected,
    options,
    total: Number(row.total || 0),
    query: asText(row.query),
    reason_code: asText(row.reason_code),
    message: asText(row.message),
    request_context: asRecord(row.request_context),
    clear_request_context: asRecord(row.clear_request_context),
    selector: Object.keys(selector).length ? {
      intent: asText(selector.intent),
      search_param: asText(selector.search_param),
      selected_id_param: asText(selector.selected_id_param),
      limit: optionalDeclaredNumber(selector.limit, {
        missing: 'record_context.selector.limit',
        requiredDeclarationLayer: 'P0:smart_core:project_context.build_record_context_contract',
      }),
      label: asText(selector.label),
      all_label: asText(selector.all_label),
      placeholder: asText(selector.placeholder),
      icon: asText(selector.icon),
    } : undefined,
    persistence: Object.keys(persistence).length ? {
      scope: asText(persistence.scope),
      server_preference: Boolean(persistence.server_preference),
    } : undefined,
  };
}
