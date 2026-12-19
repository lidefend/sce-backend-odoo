import { onActivated, onDeactivated, onScopeDispose, ref, watch } from 'vue';
import { intentRequest } from '../api/intents';
import { currentContextEpoch, isCurrentContextEpoch } from '../app/contextEpoch';
import { contractGapError } from '../app/contract/contractGap';
import { useSessionStore } from '../stores/session';

export const ENTERPRISE_INITIALIZATION_CONTRACT = 'enterprise_initialization.v1';

export type EnterpriseInitializationStatus =
  | 'ready'
  | 'not_configured'
  | 'misconfigured'
  | 'runtime_dependent'
  | 'not_applicable'
  | 'forbidden';

export type EnterpriseInitializationAction = {
  key: string;
  label: string;
  target: {
    type: 'action';
    action_xmlid: string;
    action_id: number;
    model?: string;
    view_modes?: string[];
    scene_key?: string;
    entry_target?: {
      type: 'scene';
      scene_key: string;
      route?: string;
    };
  };
};

export type EnterpriseInitializationFact = {
  fact_id: string;
  label: string;
  state: 'satisfied' | 'missing' | 'invalid' | 'runtime_dependent' | 'not_applicable';
  state_label: string;
  observed: unknown;
  observed_label: string;
  requirement: string;
  source_ref: string;
  action_key: string;
};

export type EnterpriseInitializationIssue = {
  code: string;
  title: string;
  severity: 'error' | 'notice' | 'warning';
  severity_label: string;
  blocking: false;
  message: string;
  fact_id: string;
  action_key: string;
  actions: EnterpriseInitializationAction[];
};

export type EnterpriseInitializationCompany = {
  id: number;
  name: string;
};

export type EnterpriseInitializationDomainRef = {
  domain_id: string;
  key: string;
  label: string;
  group_key: string;
  group_label: string;
  sequence: number;
  read_intent: string;
};

export type EnterpriseInitializationCatalog = {
  contract_version: typeof ENTERPRISE_INITIALIZATION_CONTRACT;
  company: EnterpriseInitializationCompany;
  domains: EnterpriseInitializationDomainRef[];
  evaluated_at: string;
};

export type EnterpriseInitializationDomain = {
  contract_version: typeof ENTERPRISE_INITIALIZATION_CONTRACT;
  company: EnterpriseInitializationCompany;
  domain: Omit<EnterpriseInitializationDomainRef, 'read_intent'>;
  status: EnterpriseInitializationStatus;
  status_label: string;
  summary: string;
  facts: EnterpriseInitializationFact[];
  issues: EnterpriseInitializationIssue[];
  actions: EnterpriseInitializationAction[];
  evaluated_at: string;
};

const STATUSES: EnterpriseInitializationStatus[] = [
  'ready', 'not_configured', 'misconfigured',
  'runtime_dependent', 'not_applicable', 'forbidden',
];
const FACT_STATES: EnterpriseInitializationFact['state'][] = [
  'satisfied', 'missing', 'invalid', 'runtime_dependent', 'not_applicable',
];

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error('企业初始化契约对象无效');
  }
  return value as Record<string, unknown>;
}

function text(value: unknown): string {
  const result = typeof value === 'string' ? value.trim() : '';
  if (!result) throw new Error('企业初始化契约缺少文本');
  return result;
}

function integer(value: unknown): number {
  if (typeof value !== 'number' || !Number.isInteger(value) || value <= 0) {
    throw new Error('企业初始化契约标识无效');
  }
  return value;
}

function company(value: unknown): EnterpriseInitializationCompany {
  const row = record(value);
  return { id: integer(row.id), name: text(row.name) };
}

function gap(missing: string): never {
  throw contractGapError({
    kind: 'contract_defect',
    missing,
    requiredDeclarationLayer: 'P1:smart_construction_core:enterprise.initialization',
  }, '企业初始化契约不完整');
}

function enterpriseAction(value: unknown): EnterpriseInitializationAction {
  const row = record(value);
  const target = record(row.target);
  if (target.type !== 'action') gap('enterprise_initialization.domain.actions.target');
  const entryTargetRaw = target.entry_target;
  const entryTarget = entryTargetRaw == null ? undefined : record(entryTargetRaw);
  if (entryTarget && (
    entryTarget.type !== 'scene'
    || typeof entryTarget.scene_key !== 'string'
    || !entryTarget.scene_key.trim()
  )) {
    gap('enterprise_initialization.domain.actions.target.entry_target');
  }
  const model = typeof target.model === 'string' && target.model.trim()
    ? target.model.trim()
    : undefined;
  const viewModes = Array.isArray(target.view_modes)
    ? target.view_modes.filter((item): item is string => typeof item === 'string' && Boolean(item.trim()))
    : undefined;
  return {
    key: text(row.key),
    label: text(row.label),
    target: {
      type: 'action' as const,
      action_xmlid: text(target.action_xmlid),
      action_id: integer(target.action_id),
      ...(model ? { model } : {}),
      ...(viewModes?.length ? { view_modes: viewModes } : {}),
      ...(entryTarget ? {
        entry_target: {
          type: 'scene' as const,
          scene_key: String(entryTarget.scene_key).trim(),
          ...(typeof entryTarget.route === 'string' && entryTarget.route.trim()
            ? { route: entryTarget.route.trim() }
            : {}),
        },
      } : {}),
    },
  };
}

export function requireEnterpriseInitializationCatalog(
  value: unknown,
): EnterpriseInitializationCatalog {
  const root = record(value);
  if (root.contract_version !== ENTERPRISE_INITIALIZATION_CONTRACT) {
    gap('enterprise_initialization.catalog.contract_version');
  }
  const rows = Array.isArray(root.domains) ? root.domains : gap('enterprise_initialization.catalog.domains');
  const domains = rows.map((raw) => {
    const row = record(raw);
    return {
      domain_id: text(row.domain_id),
      key: text(row.key),
      label: text(row.label),
      group_key: text(row.group_key),
      group_label: text(row.group_label),
      sequence: integer(row.sequence),
      read_intent: text(row.read_intent),
    };
  });
  if (!domains.length || new Set(domains.map(row => row.domain_id)).size !== domains.length) {
    gap('enterprise_initialization.catalog.domains');
  }
  return {
    contract_version: ENTERPRISE_INITIALIZATION_CONTRACT,
    company: company(root.company),
    domains,
    evaluated_at: text(root.evaluated_at),
  };
}

export function requireEnterpriseInitializationDomain(
  value: unknown,
  expectedDomainId = '',
): EnterpriseInitializationDomain {
  const root = record(value);
  if (root.contract_version !== ENTERPRISE_INITIALIZATION_CONTRACT) {
    gap('enterprise_initialization.domain.contract_version');
  }
  const status = text(root.status) as EnterpriseInitializationStatus;
  if (!STATUSES.includes(status)) gap('enterprise_initialization.domain.status');
  const domain = record(root.domain);
  const facts = (Array.isArray(root.facts) ? root.facts : gap('enterprise_initialization.domain.facts'))
    .map((raw) => {
      const row = record(raw);
      const state = text(row.state) as EnterpriseInitializationFact['state'];
      if (!FACT_STATES.includes(state)) gap('enterprise_initialization.domain.facts.state');
      return {
        fact_id: text(row.fact_id),
        label: text(row.label),
        state,
        state_label: text(row.state_label),
        observed: row.observed,
        observed_label: text(row.observed_label),
        requirement: text(row.requirement),
        source_ref: text(row.source_ref),
        action_key: typeof row.action_key === 'string' ? row.action_key : '',
      };
    });
  const issues = (Array.isArray(root.issues) ? root.issues : gap('enterprise_initialization.domain.issues'))
    .map((raw) => {
      const row = record(raw);
      return {
        code: text(row.code),
        title: text(row.title),
        severity: text(row.severity) as EnterpriseInitializationIssue['severity'],
        severity_label: text(row.severity_label),
        blocking: false as const,
        message: text(row.message),
        fact_id: text(row.fact_id),
        action_key: typeof row.action_key === 'string' ? row.action_key : '',
        actions: (Array.isArray(row.actions)
          ? row.actions
          : gap('enterprise_initialization.domain.issues.actions')).map(enterpriseAction),
      };
    });
  const actions = (Array.isArray(root.actions) ? root.actions : gap('enterprise_initialization.domain.actions'))
    .map(enterpriseAction);
  const domainId = text(domain.domain_id);
  const expected = String(expectedDomainId || '').trim();
  if (expected && domainId !== expected) {
    gap('enterprise_initialization.domain.identity');
  }
  if (status === 'forbidden' && (facts.length || issues.length || actions.length)) {
    gap('enterprise_initialization.domain.forbidden_payload');
  }
  if (status !== 'forbidden' && !facts.length) {
    gap('enterprise_initialization.domain.facts');
  }
  return {
    contract_version: ENTERPRISE_INITIALIZATION_CONTRACT,
    company: company(root.company),
    domain: {
      domain_id: domainId,
      key: text(domain.key),
      label: text(domain.label),
      group_key: text(domain.group_key),
      group_label: text(domain.group_label),
      sequence: integer(domain.sequence),
    },
    status,
    status_label: text(root.status_label),
    summary: text(root.summary),
    facts,
    issues,
    actions,
    evaluated_at: text(root.evaluated_at),
  };
}

export function useEnterpriseReadiness() {
  const session = useSessionStore();
  const catalog = ref<EnterpriseInitializationCatalog | null>(null);
  const selectedDomainId = ref('');
  const detail = ref<EnterpriseInitializationDomain | null>(null);
  const catalogState = ref<'loading' | 'ready' | 'error' | 'forbidden'>('loading');
  const detailState = ref<'idle' | 'loading' | 'ready' | 'error' | 'forbidden'>('idle');
  const catalogError = ref('');
  const detailError = ref('');
  const busy = ref(false);
  const domainBusy = ref(false);
  let catalogSequence = 0;
  let detailSequence = 0;
  let disposed = false;
  let deactivated = false;
  const contextKey = () => JSON.stringify([
    session.token,
    session.recordContext?.company_id,
    session.recordContext?.selected?.company_id,
  ]);

  function current(key: string, epoch: number, request: number, domain = false) {
    return !disposed && !deactivated
      && key === contextKey() && isCurrentContextEpoch(epoch)
      && session.initStatus === 'ready'
      && (domain ? request === detailSequence : request === catalogSequence);
  }

  async function loadCatalog() {
    const request = ++catalogSequence;
    const key = contextKey();
    const epoch = currentContextEpoch();
    catalog.value = null;
    catalogError.value = '';
    catalogState.value = 'loading';
    if (!session.token || deactivated) return;
    if (session.initStatus === 'error') {
      catalogState.value = 'error';
      catalogError.value = session.initError || '会话初始化失败，请刷新重试';
      return;
    }
    if (session.initStatus !== 'ready') return;
    busy.value = true;
    try {
      const result = await intentRequest<unknown>({
        intent: 'enterprise.initialization.catalog.get',
        params: {},
      });
      if (!current(key, epoch, request)) return;
      const data = requireEnterpriseInitializationCatalog(result);
      const contextCompany = session.recordContext?.company_id
        ?? session.recordContext?.selected?.company_id;
      if (contextCompany && data.company.id !== contextCompany) {
        throw new Error('企业初始化目录公司与当前上下文不一致');
      }
      catalog.value = data;
      catalogState.value = 'ready';
    } catch (error) {
      if (!current(key, epoch, request)) return;
      const status = Number((error as { status?: unknown })?.status || 0);
      catalogState.value = status === 403 ? 'forbidden' : 'error';
      catalogError.value = error instanceof Error ? error.message : '企业初始化目录读取失败';
    } finally {
      if (request === catalogSequence) busy.value = false;
    }
  }

  async function loadDomain(domainId = selectedDomainId.value) {
    if (!domainId) return;
    const request = ++detailSequence;
    const key = contextKey();
    const epoch = currentContextEpoch();
    selectedDomainId.value = domainId;
    detail.value = null;
    detailError.value = '';
    detailState.value = 'loading';
    if (!session.token || deactivated || session.initStatus !== 'ready') return;
    domainBusy.value = true;
    try {
      const result = await intentRequest<unknown>({
        intent: 'enterprise.initialization.domain.get',
        params: { domain_id: domainId },
      });
      if (!current(key, epoch, request, true)) return;
      const data = requireEnterpriseInitializationDomain(result, domainId);
      if (catalog.value && data.company.id !== catalog.value.company.id) {
        throw new Error('企业初始化领域公司与当前目录不一致');
      }
      detail.value = data;
      detailState.value = 'ready';
    } catch (error) {
      if (!current(key, epoch, request, true)) return;
      const status = Number((error as { status?: unknown })?.status || 0);
      detailState.value = status === 403 ? 'forbidden' : 'error';
      detailError.value = error instanceof Error ? error.message : '企业初始化领域读取失败，请重试';
    } finally {
      if (request === detailSequence) domainBusy.value = false;
    }
  }

  function closeDomain() {
    detailSequence += 1;
    selectedDomainId.value = '';
    detail.value = null;
    detailState.value = 'idle';
    detailError.value = '';
    domainBusy.value = false;
  }

  watch(() => [contextKey(), session.initStatus], () => {
    closeDomain();
    void loadCatalog();
  }, { immediate: true });
  onDeactivated(() => {
    deactivated = true;
    catalogSequence += 1;
    detailSequence += 1;
    catalog.value = null;
    detail.value = null;
  });
  onActivated(() => {
    if (!deactivated) return;
    deactivated = false;
    void loadCatalog();
    if (selectedDomainId.value) void loadDomain(selectedDomainId.value);
  });
  onScopeDispose(() => {
    disposed = true;
    catalogSequence += 1;
    detailSequence += 1;
  });
  return {
    catalog,
    selectedDomainId,
    detail,
    catalogState,
    detailState,
    catalogError,
    detailError,
    busy,
    domainBusy,
    loadCatalog,
    loadDomain,
    closeDomain,
  };
}
