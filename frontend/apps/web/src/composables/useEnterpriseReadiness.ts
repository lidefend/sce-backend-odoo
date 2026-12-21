import { onActivated, onDeactivated, onScopeDispose, ref, watch } from 'vue';
import { intentRequest } from '../api/intents';
import { currentContextEpoch, isCurrentContextEpoch } from '../app/contextEpoch';
import { contractGapError } from '../app/contract/contractGap';
import {
  classifyRouteFailure,
  routeFailurePresentation,
} from '../app/routeFailure';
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
      type: 'scene' | 'admin_surface';
      scene_key?: string;
      surface?: string;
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
  required_for_start: boolean;
};

export type EnterpriseInitializationIssue = {
  code: string;
  title: string;
  severity: 'error' | 'notice' | 'warning';
  severity_label: string;
  blocking: boolean;
  blocking_label: string;
  blocking_reason: string;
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

export type EnterpriseInitializationCatalogDomain = EnterpriseInitializationDomainRef & {
  status: EnterpriseInitializationStatus;
  status_label: string;
  summary: string;
  facts: EnterpriseInitializationFact[];
  facts_toggle_label: string;
  issues: EnterpriseInitializationIssue[];
  primary_action: EnterpriseInitializationAction | null;
};

export type EnterpriseInitializationCatalog = {
  contract_version: typeof ENTERPRISE_INITIALIZATION_CONTRACT;
  company: EnterpriseInitializationCompany;
  domains: EnterpriseInitializationCatalogDomain[];
  blocking_issue_count: number;
  start_ready: boolean;
  presentation: {
    title: string;
    description: string;
    company_context: string;
    refresh_label: string;
    rechecking_label: string;
    loading_label: string;
    error_label: string;
    retry_label: string;
    forbidden_label: string;
    issues_label: string;
    blocking_notice: string;
    start: {
      label: string;
      title: string;
      description: string;
    };
  };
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

function boolean(value: unknown, missing: string): boolean {
  if (typeof value !== 'boolean') gap(missing);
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
  if (
    entryTarget
    && entryTarget.type !== 'scene'
    && entryTarget.type !== 'admin_surface'
  ) {
    gap('enterprise_initialization.domain.actions.target.entry_target');
  }
  if (entryTarget?.type === 'scene' && (
    typeof entryTarget.scene_key !== 'string'
    || !entryTarget.scene_key.trim()
  )) {
    gap('enterprise_initialization.domain.actions.target.entry_target.scene');
  }
  if (entryTarget?.type === 'admin_surface' && (
    typeof entryTarget.surface !== 'string'
    || !entryTarget.surface.trim()
    || typeof entryTarget.route !== 'string'
    || !entryTarget.route.trim().startsWith('/')
  )) {
    gap('enterprise_initialization.domain.actions.target.entry_target.surface');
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
        entry_target: entryTarget.type === 'scene'
          ? {
              type: 'scene' as const,
              scene_key: String(entryTarget.scene_key).trim(),
              ...(typeof entryTarget.route === 'string' && entryTarget.route.trim()
                ? { route: entryTarget.route.trim() }
                : {}),
            }
          : {
              type: 'admin_surface' as const,
              surface: String(entryTarget.surface).trim(),
              route: String(entryTarget.route).trim(),
            },
      } : {}),
    },
  };
}

function enterpriseFact(value: unknown): EnterpriseInitializationFact {
  const row = record(value);
  const state = text(row.state) as EnterpriseInitializationFact['state'];
  if (!FACT_STATES.includes(state)) gap('enterprise_initialization.facts.state');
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
    required_for_start: boolean(
      row.required_for_start,
      'enterprise_initialization.facts.required_for_start',
    ),
  };
}

function enterpriseIssue(value: unknown): EnterpriseInitializationIssue {
  const row = record(value);
  return {
    code: text(row.code),
    title: text(row.title),
    severity: text(row.severity) as EnterpriseInitializationIssue['severity'],
    severity_label: text(row.severity_label),
    blocking: boolean(
      row.blocking,
      'enterprise_initialization.issues.blocking',
    ),
    blocking_label: text(row.blocking_label),
    blocking_reason: typeof row.blocking_reason === 'string'
      ? row.blocking_reason
      : '',
    message: text(row.message),
    fact_id: text(row.fact_id),
    action_key: typeof row.action_key === 'string' ? row.action_key : '',
    actions: (Array.isArray(row.actions)
      ? row.actions
      : gap('enterprise_initialization.issues.actions')).map(enterpriseAction),
  };
}

function enterpriseDomainReference(
  value: unknown,
): EnterpriseInitializationDomainRef {
  const row = record(value);
  return {
    domain_id: text(row.domain_id),
    key: text(row.key),
    label: text(row.label),
    group_key: text(row.group_key),
    group_label: text(row.group_label),
    sequence: integer(row.sequence),
    read_intent: text(row.read_intent),
  };
}

function enterpriseCatalogDomain(
  value: unknown,
): EnterpriseInitializationCatalogDomain {
  const row = record(value);
  const reference = enterpriseDomainReference(row);
  const status = text(row.status) as EnterpriseInitializationStatus;
  if (!STATUSES.includes(status)) gap('enterprise_initialization.domains.status');
  const facts = (Array.isArray(row.facts)
    ? row.facts
    : gap('enterprise_initialization.domains.facts')).map(enterpriseFact);
  if (!facts.length) gap('enterprise_initialization.domains.facts');
  return {
    ...reference,
    status,
    status_label: text(row.status_label),
    summary: text(row.summary),
    facts,
    facts_toggle_label: text(row.facts_toggle_label),
    issues: (Array.isArray(row.issues)
      ? row.issues
      : gap('enterprise_initialization.domains.issues')).map(enterpriseIssue),
    primary_action: row.primary_action == null
      ? null
      : enterpriseAction(row.primary_action),
  };
}

function enterpriseCatalogPresentation(
  value: unknown,
): EnterpriseInitializationCatalog['presentation'] {
  const row = record(value);
  const start = record(row.start);
  return {
    title: text(row.title),
    description: text(row.description),
    company_context: text(row.company_context),
    refresh_label: text(row.refresh_label),
    rechecking_label: text(row.rechecking_label),
    loading_label: text(row.loading_label),
    error_label: text(row.error_label),
    retry_label: text(row.retry_label),
    forbidden_label: text(row.forbidden_label),
    issues_label: text(row.issues_label),
    blocking_notice: typeof row.blocking_notice === 'string'
      ? row.blocking_notice
      : gap('enterprise_initialization.presentation.blocking_notice'),
    start: {
      label: text(start.label),
      title: text(start.title),
      description: text(start.description),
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
  const domains = rows.map(enterpriseCatalogDomain);
  if (!domains.length || new Set(domains.map(row => row.domain_id)).size !== domains.length) {
    gap('enterprise_initialization.catalog.domains');
  }
  if (
    typeof root.blocking_issue_count !== 'number'
    || !Number.isInteger(root.blocking_issue_count)
    || root.blocking_issue_count < 0
  ) {
    gap('enterprise_initialization.catalog.blocking_issue_count');
  }
  return {
    contract_version: ENTERPRISE_INITIALIZATION_CONTRACT,
    company: company(root.company),
    domains,
    blocking_issue_count: root.blocking_issue_count,
    start_ready: boolean(
      root.start_ready,
      'enterprise_initialization.catalog.start_ready',
    ),
    presentation: enterpriseCatalogPresentation(root.presentation),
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
    .map(enterpriseFact);
  const issues = (Array.isArray(root.issues) ? root.issues : gap('enterprise_initialization.domain.issues'))
    .map(enterpriseIssue);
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
  const catalogState = ref<'loading' | 'ready' | 'error' | 'forbidden'>('loading');
  const catalogError = ref('');
  const busy = ref(false);
  let catalogSequence = 0;
  let loadedContextKey = '';
  let disposed = false;
  let deactivated = false;
  const contextKey = () => JSON.stringify([
    session.token,
    session.recordContext?.company_id,
    session.recordContext?.selected?.company_id,
  ]);

  function current(key: string, epoch: number, request: number) {
    return !disposed && !deactivated
      && key === contextKey() && isCurrentContextEpoch(epoch)
      && session.initStatus === 'ready'
      && request === catalogSequence;
  }

  async function loadCatalog() {
    const request = ++catalogSequence;
    const key = contextKey();
    const epoch = currentContextEpoch();
    catalogError.value = '';
    if (catalog.value && loadedContextKey === key) {
      catalogState.value = 'ready';
    } else {
      catalog.value = null;
      catalogState.value = 'loading';
      loadedContextKey = '';
    }
    if (!session.token || deactivated) return;
    if (session.initStatus === 'error') {
      catalogState.value = 'error';
      catalogError.value = (
        session.initError
        || routeFailurePresentation('unknown').message
      );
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
      loadedContextKey = key;
      catalogState.value = 'ready';
    } catch (error) {
      if (!current(key, epoch, request)) return;
      const failure = classifyRouteFailure(error);
      catalogState.value = failure.kind === 'forbidden'
        ? 'forbidden'
        : 'error';
      catalogError.value = routeFailurePresentation(failure.kind).message;
    } finally {
      if (request === catalogSequence) busy.value = false;
    }
  }

  watch(() => [contextKey(), session.initStatus], () => {
    void loadCatalog();
  }, { immediate: true });
  onDeactivated(() => {
    deactivated = true;
    catalogSequence += 1;
    catalog.value = null;
    loadedContextKey = '';
  });
  onActivated(() => {
    if (!deactivated) return;
    deactivated = false;
    void loadCatalog();
  });
  onScopeDispose(() => {
    disposed = true;
    catalogSequence += 1;
    catalog.value = null;
    loadedContextKey = '';
  });
  return {
    catalog,
    catalogState,
    catalogError,
    busy,
    loadCatalog,
  };
}
