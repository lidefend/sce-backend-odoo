import { onScopeDispose, ref, watch } from 'vue';
import { intentRequest } from '../api/intents';
import {
  currentContextEpoch,
  isCurrentContextEpoch,
  onContextEpochChange,
} from '../app/contextEpoch';
import { contractGapError } from '../app/contract/contractGap';
import { useSessionStore } from '../stores/session';

export type ScenarioAction = { key: string; label: string; enabled: boolean };
export type ScenarioActor = {
  user_id: number;
  login: string;
  name: string;
  can_manage_enterprise_configuration: boolean;
  platform_admin: boolean;
  read_only_notice: string;
  source: string;
};
export type ScenarioTargetScope = {
  kind: string;
  company_id: number;
  company_name: string;
  is_global_product_release: boolean;
  source: string;
  target_role_scope: {
    mode: string;
    target_role_key: string;
    reason_code: string;
    meaning: string;
  };
};
export type ScenarioProductQualification = {
  status: string;
  label: string;
  reason_code: string;
  evidence: {
    product_key?: string;
    qualified?: boolean;
    snapshot_id?: number;
    version?: string;
    fingerprint?: string;
    applied?: boolean;
    source?: string;
    qualification_authority?: string;
    products?: Array<Record<string, unknown>>;
    [key: string]: unknown;
  };
};
export type ScenarioMenu = {
  menu_xmlid: string;
  enablement_scope: string;
  label: string;
  sequence: number;
  configured_enabled: boolean;
  effective_enabled: boolean;
  status_label: string;
  actions: ScenarioAction[];
};
export type ScenarioCenterPlacement = {
  center_key: string;
  center_label: string;
  center_sequence: number;
  menus: ScenarioMenu[];
  released_menu_count: number;
  effective_menu_count: number;
  effective_enabled: boolean;
  status_label: string;
};
export type BusinessScenario = {
  scene_key: string; name: string; enablement_scope: string;
  status_label: string; release_label: string;
  product_qualification: ScenarioProductQualification;
  enablement_blockers: string[];
  enable_allowed: boolean;
  scenario_sequence: number;
  configured_enabled: boolean;
  effective_enabled: boolean;
  released_menu_count?: number;
  placements: ScenarioCenterPlacement[];
  center_keys: string[];
  cross_center: boolean;
  cross_center_label: string;
  actions: ScenarioAction[];
};
export type ScenarioBusinessCenter = {
  key: string;
  name: string;
  sequence: number;
  scene_keys: string[];
  scene_count: number;
  enabled_scene_count: number;
  configured_enabled: boolean;
  status: 'enabled' | 'partial' | 'selected' | 'not_enabled' | 'blocked';
  status_label: string;
  recommended: boolean;
  enable_allowed: boolean;
};
export type ScenarioCenterActivation = {
  contract_version: string;
  title: string;
  description: string;
  selection_label: string;
  selection_count_label: string;
  apply_label: string;
  intent: string;
  selection_confirmed: boolean;
  recommended_center_keys: string[];
};
export type ScenarioCenterItem = {
  row: BusinessScenario;
  placement: ScenarioCenterPlacement;
};
export type ScenarioCenterGroup = {
  center: ScenarioBusinessCenter;
  scenarios: ScenarioCenterItem[];
};
export type ScenarioCatalogCardinality = {
  published_page_count: number;
  scenario_bound_page_count: number;
  unscenarioized_published_page_count: number;
  center_count: number;
  business_scenario_count: number;
  configured_business_scenario_count: number;
  effective_business_scenario_count: number;
  placement_scenario_count: number;
  actionable_business_scenario_count: number;
};
export type ScenarioCatalogPresentation = {
  title: string;
  summary: string;
  empty_label: string;
};
export type ScenarioReadback = {
  menu_xmlid?: string;
  scene_key: string;
  stored_scene_key: string;
  enablement_scope: string;
  enabled: boolean;
  target_scope: ScenarioTargetScope;
  catalog_readback: {
    company_id: number;
    scene_key: string;
    menu_xmlid?: string;
    configured_enabled: boolean;
    effective_enabled: boolean;
    effective_business_scene_count: number;
  } | null;
  readback: {
    enabled: boolean;
    company_id: number;
    requested_scene_key: string;
    menu_xmlid?: string;
    stored_scene_key: string;
    enablement_scope: string;
    target_state: boolean;
    source: string;
    storage_key: string;
    write_committed: boolean;
    access_granted: boolean;
  };
};
export type ScenarioCenterReadback = {
  contract_version: string;
  company_id: number;
  update_mode: 'center' | 'bulk';
  center_keys: string[];
  affected_center_keys: string[];
  center_updates: Array<{
    center_key: string;
    configured_enabled: boolean;
    scene_count: number;
    enabled_scene_count: number;
  }>;
  scene_keys: string[];
  enabled_scene_count: number;
  readback: {
    company_id: number;
    update_mode: 'center' | 'bulk';
    center_keys: string[];
    affected_center_keys: string[];
    center_updates: ScenarioCenterReadback['center_updates'];
    scene_keys: string[];
    enabled_scene_count: number;
    source: string;
    write_committed: boolean;
    access_granted: boolean;
  };
};
let retainedScenarioReadback: {
  epoch: number;
  token: string | null;
  companyId: number;
  actorId: number;
  value: ScenarioReadback;
} | null = null;
let retainedCenterReadback: {
  epoch: number;
  token: string | null;
  companyId: number;
  actorId: number;
  value: ScenarioCenterReadback;
} | null = null;
type Catalog = {
  contract_version: string;
  published_page_count: number;
  published_snapshot: {
    snapshot_id: number;
    version: string;
    fingerprint: string;
    applied: boolean;
  };
  catalog_status: string;
  catalog_blockers: string[];
  catalog_presentation: ScenarioCatalogPresentation;
  catalog_cardinality: ScenarioCatalogCardinality;
  company_id: number;
  actor: ScenarioActor;
  target_scope: ScenarioTargetScope;
  business_scenarios: BusinessScenario[];
  business_centers: ScenarioBusinessCenter[];
  center_activation: ScenarioCenterActivation;
};

function validAction(action: ScenarioAction): boolean {
  return Boolean(action && typeof action.key === 'string' && action.key
    && typeof action.label === 'string' && action.label && typeof action.enabled === 'boolean');
}

function validMenu(menu: ScenarioMenu): boolean {
  return Boolean(menu && typeof menu.menu_xmlid === 'string' && menu.menu_xmlid
    && menu.enablement_scope === 'business.menu.v1'
    && typeof menu.label === 'string' && menu.label
    && Number.isInteger(menu.sequence) && menu.sequence > 0
    && typeof menu.configured_enabled === 'boolean'
    && typeof menu.effective_enabled === 'boolean'
    && typeof menu.status_label === 'string' && menu.status_label
    && Array.isArray(menu.actions) && menu.actions.every(validAction));
}

function validPlacement(placement: ScenarioCenterPlacement): boolean {
  return Boolean(placement
    && typeof placement.center_key === 'string' && placement.center_key
    && typeof placement.center_label === 'string' && placement.center_label
    && Number.isInteger(placement.center_sequence) && placement.center_sequence > 0
    && Array.isArray(placement.menus) && placement.menus.every(validMenu)
    && Number.isInteger(placement.released_menu_count) && placement.released_menu_count >= 0
    && placement.released_menu_count === placement.menus.length
    && Number.isInteger(placement.effective_menu_count) && placement.effective_menu_count >= 0
    && placement.effective_menu_count <= placement.released_menu_count
    && placement.effective_menu_count
      === placement.menus.filter(menu => menu.effective_enabled).length
    && typeof placement.effective_enabled === 'boolean'
    && placement.effective_enabled === (placement.effective_menu_count > 0)
    && typeof placement.status_label === 'string' && placement.status_label);
}

function requireCatalog(value: Catalog): Catalog {
  if (!value || value.contract_version !== 'scenario_activation_catalog.v7'
    || !Number.isInteger(value.published_page_count) || value.published_page_count < 0
    || !value.published_snapshot
    || !Number.isInteger(value.published_snapshot.snapshot_id)
    || typeof value.published_snapshot.version !== 'string'
    || typeof value.published_snapshot.fingerprint !== 'string'
    || typeof value.published_snapshot.applied !== 'boolean'
    || !['ready', 'blocked'].includes(value.catalog_status)
    || !Array.isArray(value.catalog_blockers)
    || value.catalog_blockers.some((item: unknown) => typeof item !== 'string')
    || !value.catalog_presentation
    || ['title', 'summary', 'empty_label'].some(
      key => typeof value.catalog_presentation[key as keyof ScenarioCatalogPresentation] !== 'string'
        || !value.catalog_presentation[key as keyof ScenarioCatalogPresentation],
    )
    || !value.catalog_cardinality
    || !Number.isInteger(value.catalog_cardinality.published_page_count)
    || value.catalog_cardinality.published_page_count !== value.published_page_count
    || !Number.isInteger(value.catalog_cardinality.scenario_bound_page_count)
    || value.catalog_cardinality.scenario_bound_page_count < 0
    || !Number.isInteger(value.catalog_cardinality.unscenarioized_published_page_count)
    || value.catalog_cardinality.unscenarioized_published_page_count < 0
    || !Number.isInteger(value.catalog_cardinality.center_count)
    || value.catalog_cardinality.center_count < 0
    || !Number.isInteger(value.catalog_cardinality.business_scenario_count)
    || value.catalog_cardinality.business_scenario_count !== value.business_scenarios.length
    || !Number.isInteger(value.catalog_cardinality.configured_business_scenario_count)
    || value.catalog_cardinality.configured_business_scenario_count < 0
    || value.catalog_cardinality.configured_business_scenario_count > value.catalog_cardinality.business_scenario_count
    || !Number.isInteger(value.catalog_cardinality.effective_business_scenario_count)
    || value.catalog_cardinality.effective_business_scenario_count < 0
    || value.catalog_cardinality.effective_business_scenario_count > value.catalog_cardinality.business_scenario_count
    || !Number.isInteger(value.catalog_cardinality.placement_scenario_count)
    || value.catalog_cardinality.placement_scenario_count < value.catalog_cardinality.business_scenario_count
    || !Number.isInteger(value.catalog_cardinality.actionable_business_scenario_count)
    || value.catalog_cardinality.actionable_business_scenario_count < 0
    || !Number.isInteger(value.company_id) || value.company_id <= 0
    || !value.actor || !Number.isInteger(value.actor.user_id) || value.actor.user_id <= 0
    || typeof value.actor.can_manage_enterprise_configuration !== 'boolean'
    || typeof value.actor.read_only_notice !== 'string'
    || (!value.actor.can_manage_enterprise_configuration && !value.actor.read_only_notice.trim())
    || !value.target_scope || value.target_scope.company_id !== value.company_id
    || value.target_scope.is_global_product_release !== false
    || typeof value.target_scope.target_role_scope?.mode !== 'string'
    || !Array.isArray(value.business_scenarios)
    || value.business_scenarios.some(row => !row || ['scene_key', 'name', 'enablement_scope', 'status_label', 'release_label']
      .some(key => typeof row[key as keyof BusinessScenario] !== 'string' || !row[key as keyof BusinessScenario])
      || !Number.isInteger(row.scenario_sequence) || row.scenario_sequence <= 0
      || typeof row.configured_enabled !== 'boolean' || typeof row.effective_enabled !== 'boolean'
      || !Array.isArray(row.actions) || !row.actions.every(validAction)
      || !Array.isArray(row.placements) || !row.placements.length
      || !row.placements.every(validPlacement)
      || row.effective_enabled !== row.placements.some(placement => placement.effective_enabled)
      || new Set(row.placements.map(placement => placement.center_key)).size !== row.placements.length
      || !Array.isArray(row.center_keys) || row.center_keys.length !== row.placements.length
      || [...row.center_keys].sort().join('\n') !== row.placements.map(placement => placement.center_key).sort().join('\n')
      || typeof row.cross_center !== 'boolean'
      || (row.placements.length > 1 && !row.cross_center)
      || typeof row.cross_center_label !== 'string'
      || (row.cross_center ? !row.cross_center_label.trim() : Boolean(row.cross_center_label))
      || new Set(row.placements.flatMap(placement => placement.menus.map(menu => menu.menu_xmlid))).size
        !== row.placements.flatMap(placement => placement.menus).length
      || !row.product_qualification || typeof row.product_qualification.status !== 'string'
      || typeof row.product_qualification.label !== 'string' || !row.product_qualification.label
      || typeof row.product_qualification.reason_code !== 'string'
      || !row.product_qualification.evidence || typeof row.product_qualification.evidence !== 'object'
      || !Array.isArray(row.enablement_blockers)
      || row.enablement_blockers.some((item: unknown) => typeof item !== 'string')
      || typeof row.enable_allowed !== 'boolean')
    || !Array.isArray(value.business_centers) || !value.business_centers.length
    || value.business_centers.some(center => !center
      || typeof center.key !== 'string' || !center.key
      || typeof center.name !== 'string' || !center.name
      || !Number.isInteger(center.sequence)
      || !Array.isArray(center.scene_keys)
      || center.scene_keys.some((key: unknown) => typeof key !== 'string' || !key)
      || !Number.isInteger(center.scene_count)
      || center.scene_count !== center.scene_keys.length
      || !Number.isInteger(center.enabled_scene_count)
      || center.enabled_scene_count < 0 || center.enabled_scene_count > center.scene_count
      || typeof center.configured_enabled !== 'boolean'
      || !['enabled', 'partial', 'selected', 'not_enabled', 'blocked'].includes(center.status)
      || typeof center.status_label !== 'string' || !center.status_label
      || typeof center.recommended !== 'boolean'
      || typeof center.enable_allowed !== 'boolean')
    || new Set(value.business_centers.map(center => center.key)).size !== value.business_centers.length
    || value.business_centers.some(center => center.scene_keys.some(
      key => !value.business_scenarios.some(row => row.scene_key === key),
    ))
    || new Set(value.business_scenarios.map(row => row.scene_key)).size !== value.business_scenarios.length
    || value.business_centers.reduce((count, center) => count + center.scene_count, 0)
      !== value.business_scenarios.reduce((count, row) => count + row.placements.length, 0)
    || value.business_scenarios.some(row => row.placements.some(placement => (
      !value.business_centers.some(
        center => center.key === placement.center_key && center.scene_keys.includes(row.scene_key),
      )
    )))
    || value.business_centers.some(center => center.scene_keys.some(
      key => !value.business_scenarios.some(
        row => row.scene_key === key
          && row.placements.some(placement => placement.center_key === center.key),
      ),
    ))
    || value.business_centers.some(center => (
      center.enabled_scene_count !== value.business_scenarios.reduce(
        (count, row) => count + row.placements.filter(placement => (
          placement.center_key === center.key && placement.effective_enabled
        )).length,
        0,
      )
    ))
    || value.catalog_cardinality.placement_scenario_count
      !== value.business_centers.reduce((count, center) => count + center.scene_count, 0)
    || value.catalog_cardinality.configured_business_scenario_count
      !== value.business_scenarios.filter(row => row.configured_enabled).length
    || value.catalog_cardinality.effective_business_scenario_count
      !== value.business_scenarios.filter(row => row.effective_enabled).length
    || !value.center_activation
    || value.center_activation.contract_version !== 'scenario_center_activation.v3'
    || ['title', 'description', 'selection_label', 'selection_count_label',
      'apply_label', 'intent'].some(
      key => typeof value.center_activation[key as keyof ScenarioCenterActivation] !== 'string'
        || !value.center_activation[key as keyof ScenarioCenterActivation],
    )
    || typeof value.center_activation.selection_confirmed !== 'boolean'
    || !Array.isArray(value.center_activation.recommended_center_keys)
    || value.center_activation.recommended_center_keys.some(
      key => typeof key !== 'string' || !value.business_centers.some(center => center.key === key),
    )) {
    throw contractGapError({ kind: 'contract_defect', missing: 'business_scenarios',
      requiredDeclarationLayer: 'P1:smart_construction_scene:scenario.activation.catalog.get' }, '业务场景目录契约不完整');
  }
  return value;
}

export function groupScenariosByCenter(
  rows: BusinessScenario[],
  centers: ScenarioBusinessCenter[],
): ScenarioCenterGroup[] {
  const centerByKey = new Map(centers.map(center => [center.key, center]));
  for (const row of rows) {
    for (const placement of row.placements) {
      if (!centerByKey.has(placement.center_key)) {
        throw contractGapError({
          kind: 'contract_defect',
          missing: `business_scenarios.${row.scene_key}.placements.${placement.center_key}`,
          requiredDeclarationLayer: 'P1:smart_construction_scene:scenario.activation.catalog.get',
        }, `业务场景 ${row.name} 的发布中心 ${placement.center_label} 未声明`);
      }
    }
  }
  return centers
    .filter(center => rows.some(row => row.placements.some(placement => placement.center_key === center.key)))
    .slice()
    .sort((left, right) => left.sequence - right.sequence || left.name.localeCompare(right.name))
    .map(center => ({
      center,
      scenarios: rows
        .flatMap(row => row.placements
          .filter(placement => placement.center_key === center.key)
          .map(placement => ({ row, placement })))
        .slice()
        .sort((left, right) => (
          left.row.scenario_sequence - right.row.scenario_sequence
          || left.row.name.localeCompare(right.row.name)
          || left.row.scene_key.localeCompare(right.row.scene_key)
        )),
    }));
}

export function requireScenarioCenterReadback(
  value: ScenarioCenterReadback,
  expected: {
    companyId: number;
    updateMode: 'center' | 'bulk';
    knownCenterKeys: string[];
    allowedSceneKeys: string[];
    centerKeys?: string[];
    centerKey?: string;
    targetEnabled?: boolean;
  },
): ScenarioCenterReadback {
  const sceneKeys = value?.scene_keys;
  const allowedScenes = new Set(expected.allowedSceneKeys);
  const knownCenters = new Set(expected.knownCenterKeys);
  const readback = value?.readback;
  const selectedCenters = new Set(value?.center_keys || []);
  const expectedAffected = expected.updateMode === 'center'
    ? [expected.centerKey || '']
    : [...expected.knownCenterKeys].sort();
  const updatesMatch = Array.isArray(value?.center_updates)
    && value.center_updates.length === expectedAffected.length
    && value.center_updates.every(update => update
      && knownCenters.has(update.center_key)
      && update.configured_enabled === selectedCenters.has(update.center_key)
      && Number.isInteger(update.scene_count) && update.scene_count >= 0
      && Number.isInteger(update.enabled_scene_count)
      && update.enabled_scene_count >= 0
      && update.enabled_scene_count <= update.scene_count);
  const affectedMatches = [...(value?.affected_center_keys || [])].sort().join('\n')
    === [...expectedAffected].sort().join('\n');
  const modeMatches = expected.updateMode === 'center'
    ? Boolean(expected.centerKey)
      && selectedCenters.has(expected.centerKey!) === expected.targetEnabled
      && value?.center_updates?.some(update => (
        update.center_key === expected.centerKey
        && update.configured_enabled === expected.targetEnabled
      ))
    : [...selectedCenters].sort().join('\n')
      === [...(expected.centerKeys || [])].sort().join('\n');
  const valid = value
    && value.contract_version === 'scenario_center_activation.v3'
    && value.company_id === expected.companyId
    && value.update_mode === expected.updateMode
    && Array.isArray(value.center_keys)
    && new Set(value.center_keys).size === value.center_keys.length
    && value.center_keys.every(key => knownCenters.has(key))
    && affectedMatches && updatesMatch && modeMatches
    && Array.isArray(sceneKeys) && new Set(sceneKeys).size === sceneKeys.length
    && sceneKeys.every(key => allowedScenes.has(key))
    && value.enabled_scene_count === sceneKeys.length
    && readback
    && readback.company_id === expected.companyId
    && readback.update_mode === value.update_mode
    && [...(readback.center_keys || [])].sort().join('\n')
      === [...value.center_keys].sort().join('\n')
    && [...(readback.affected_center_keys || [])].sort().join('\n')
      === [...value.affected_center_keys].sort().join('\n')
    && JSON.stringify(readback.center_updates) === JSON.stringify(value.center_updates)
    && Array.isArray(readback.scene_keys)
    && [...readback.scene_keys].sort().join('\n') === [...sceneKeys].sort().join('\n')
    && readback.enabled_scene_count === sceneKeys.length
    && readback.source === 'ir.config_parameter'
    && readback.write_committed === true
    && readback.access_granted === false;
  if (!valid) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'scenario.activation.centers.set.readback',
      requiredDeclarationLayer: 'P1:smart_construction_scene:scenario.activation.centers.set',
    }, '业务中心启用回读与本次公司、中心或场景集合不一致');
  }
  return value;
}

export function requireScenarioReadback(
  value: ScenarioReadback,
  expected: {
    companyId: number;
    sceneKey: string;
    menuXmlid?: string;
    enablementScope: string;
    targetState: boolean;
  },
): ScenarioReadback {
  const readback = value?.readback;
  const catalogReadback = value?.catalog_readback;
  const businessScope = expected.enablementScope === 'business.v1'
    || expected.enablementScope === 'business.menu.v1';
  const valid = value
    && value.scene_key === expected.sceneKey
    && value.menu_xmlid === expected.menuXmlid
    && typeof value.stored_scene_key === 'string'
    && value.stored_scene_key.trim().length > 0
    && value.enablement_scope === expected.enablementScope
    && value.enabled === expected.targetState
    && value.target_scope
    && value.target_scope.kind === 'enterprise_scenario_enablement'
    && value.target_scope.company_id === expected.companyId
    && value.target_scope.is_global_product_release === false
    && typeof value.target_scope.target_role_scope?.mode === 'string'
    && readback
    && readback.company_id === expected.companyId
    && readback.requested_scene_key === expected.sceneKey
    && readback.menu_xmlid === expected.menuXmlid
    && readback.stored_scene_key === value.stored_scene_key
    && readback.enablement_scope === expected.enablementScope
    && readback.enabled === expected.targetState
    && readback.target_state === expected.targetState
    && readback.source === 'ir.config_parameter'
    && typeof readback.storage_key === 'string'
    && readback.storage_key.trim().length > 0
    && readback.write_committed === true
    && readback.access_granted === false;
  const catalogValid = !businessScope || Boolean(
    catalogReadback
    && catalogReadback.company_id === expected.companyId
    && catalogReadback.scene_key === expected.sceneKey
    && catalogReadback.menu_xmlid === expected.menuXmlid
    && catalogReadback.configured_enabled === expected.targetState
    && typeof catalogReadback.effective_enabled === 'boolean'
    && Number.isInteger(catalogReadback.effective_business_scene_count)
    && catalogReadback.effective_business_scene_count >= 0,
  );
  if (!valid || !catalogValid) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'scenario.activation.set.readback',
      requiredDeclarationLayer: 'P1:smart_construction_scene:scenario.activation.set',
    }, '企业场景写入回读与本次公司、场景、作用域或目标状态不一致');
  }
  return value;
}

export function useScenarioActivation(enabled: () => boolean = () => true) {
  const session = useSessionStore();
  const retainedCompanyId = Number(
    session.recordContext?.company_id
      ?? session.recordContext?.selected?.company_id
      ?? 0,
  );
  const retainedEpoch = currentContextEpoch();
  const initialScenarioRetention = retainedScenarioReadback
    && retainedCompanyId > 0
    && Boolean(session.token)
    && retainedScenarioReadback.token === session.token
    && retainedScenarioReadback.epoch === retainedEpoch
    && retainedScenarioReadback.companyId === retainedCompanyId
    ? retainedScenarioReadback
    : null;
  const initialCenterRetention = retainedCenterReadback
    && retainedCompanyId > 0
    && Boolean(session.token)
    && retainedCenterReadback.token === session.token
    && retainedCenterReadback.epoch === retainedEpoch
    && retainedCenterReadback.companyId === retainedCompanyId
    ? retainedCenterReadback
    : null;
  retainedScenarioReadback = null;
  retainedCenterReadback = null;
  const rows = ref<BusinessScenario[]>([]);
  const businessCenters = ref<ScenarioBusinessCenter[]>([]);
  const centerActivation = ref<ScenarioCenterActivation | null>(null);
  const selectedCenterKeys = ref<string[]>([]);
  const catalogCardinality = ref<ScenarioCatalogCardinality | null>(null);
  const catalogPresentation = ref<ScenarioCatalogPresentation | null>(null);
  const catalogStatus = ref('');
  const catalogBlockers = ref<string[]>([]);
  const actor = ref<ScenarioActor | null>(null);
  const targetScope = ref<ScenarioTargetScope | null>(null);
  const readback = ref<ScenarioReadback | null>(initialScenarioRetention?.value ?? null);
  const centerReadback = ref<ScenarioCenterReadback | null>(initialCenterRetention?.value ?? null);
  const state = ref<'loading' | 'ready' | 'error'>('loading');
  const errorMessage = ref('');
  const busy = ref(false);
  let companyId = 0;
  let catalogKey = '';
  let catalogEpoch = -1;
  let sequence = 0;
  let mutation = 0;
  let disposed = false;
  let refreshRequired = false;
  let readbackEpoch = initialScenarioRetention?.epoch ?? -1;
  let readbackActorId = initialScenarioRetention?.actorId ?? 0;
  let centerReadbackEpoch = initialCenterRetention?.epoch ?? -1;
  let centerReadbackActorId = initialCenterRetention?.actorId ?? 0;
  const contextKey = () => JSON.stringify([enabled(), session.token, session.recordContext?.company_id,
    session.recordContext?.selected?.company_id]);
  const current = (key: string, epoch: number) => !disposed && contextKey() === key && isCurrentContextEpoch(epoch);
  const removeContextEpochListener = onContextEpochChange(() => {
    if (readback.value && !isCurrentContextEpoch(readbackEpoch)) {
      readback.value = null;
      readbackEpoch = -1;
      readbackActorId = 0;
    }
    if (centerReadback.value && !isCurrentContextEpoch(centerReadbackEpoch)) {
      centerReadback.value = null;
      centerReadbackEpoch = -1;
      centerReadbackActorId = 0;
    }
  });

  async function load() {
    const request = ++sequence;
    rows.value = [];
    businessCenters.value = [];
    centerActivation.value = null;
    selectedCenterKeys.value = [];
    catalogCardinality.value = null;
    catalogPresentation.value = null;
    catalogStatus.value = '';
    catalogBlockers.value = [];
    actor.value = null;
    targetScope.value = null;
    companyId = 0;
    state.value = 'loading';
    errorMessage.value = '';
    if (!enabled() || !session.token) return;
    if (session.initStatus === 'error') {
      state.value = 'error';
      errorMessage.value = session.initError || '会话初始化失败，请刷新重试';
      return;
    }
    if (session.initStatus !== 'ready') return;
    const key = contextKey();
    const epoch = currentContextEpoch();
    const company = session.recordContext?.company_id ?? session.recordContext?.selected?.company_id;
    try {
      const response = await intentRequest<Catalog>({ intent: 'scenario.activation.catalog.get',
        params: company ? { company_id: company } : {} });
      if (!current(key, epoch) || request !== sequence) return;
      const catalog = requireCatalog(response);
      if (company && catalog.company_id !== company) {
        readback.value = null;
        readbackEpoch = -1;
        readbackActorId = 0;
        centerReadback.value = null;
        centerReadbackEpoch = -1;
        centerReadbackActorId = 0;
        throw new Error('场景目录公司与当前上下文不一致');
      }
      catalogCardinality.value = catalog.catalog_cardinality;
      catalogPresentation.value = catalog.catalog_presentation;
      catalogStatus.value = catalog.catalog_status;
      catalogBlockers.value = catalog.catalog_blockers;
      rows.value = catalog.business_scenarios;
      businessCenters.value = catalog.business_centers;
      centerActivation.value = catalog.center_activation;
      selectedCenterKeys.value = catalog.business_centers
        .filter(center => center.configured_enabled)
        .map(center => center.key);
      actor.value = catalog.actor;
      targetScope.value = catalog.target_scope;
      companyId = catalog.company_id;
      if (readback.value) {
        const receipt = readback.value;
        const scene = catalog.business_scenarios.find(
          row => row.scene_key === receipt.scene_key,
        );
        const menu = receipt.menu_xmlid
          ? scene?.placements.flatMap(placement => placement.menus)
            .find(row => row.menu_xmlid === receipt.menu_xmlid)
          : undefined;
        const currentStateMatches = !receipt.catalog_readback || Boolean(
          receipt.catalog_readback.company_id === catalog.company_id
          && receipt.catalog_readback.scene_key === receipt.scene_key
          && receipt.catalog_readback.menu_xmlid === receipt.menu_xmlid
          && (receipt.menu_xmlid
            ? menu
              && menu.configured_enabled === receipt.catalog_readback.configured_enabled
              && menu.effective_enabled === receipt.catalog_readback.effective_enabled
            : scene
              && scene.configured_enabled === receipt.catalog_readback.configured_enabled
              && scene.effective_enabled === receipt.catalog_readback.effective_enabled)
        );
        if (
          receipt.readback.company_id !== catalog.company_id
          || readbackActorId !== catalog.actor.user_id
          || !isCurrentContextEpoch(readbackEpoch)
          || !scene
          || (receipt.menu_xmlid && !menu)
          || !currentStateMatches
        ) {
          readback.value = null;
          readbackEpoch = -1;
          readbackActorId = 0;
        }
      }
      if (centerReadback.value) {
        const receipt = centerReadback.value;
        const currentCenterKeys = catalog.business_centers
          .filter(center => center.configured_enabled)
          .map(center => center.key)
          .sort();
        const currentSceneKeys = catalog.business_scenarios
          .filter(row => row.effective_enabled)
          .map(row => row.scene_key)
          .sort();
        const selectionMatches = currentCenterKeys.join('\n')
          === [...receipt.center_keys].sort().join('\n');
        const sceneKeysMatch = currentSceneKeys.join('\n')
          === [...receipt.scene_keys].sort().join('\n');
        const updatesBelong = receipt.center_updates.every(update => {
          const center = catalog.business_centers.find(
            row => row.key === update.center_key,
          );
          return Boolean(
            center
            && center.configured_enabled === update.configured_enabled
            && center.scene_count === update.scene_count
            && center.enabled_scene_count === update.enabled_scene_count
            && new Set(receipt.affected_center_keys).has(update.center_key),
          );
        });
        if (
          receipt.company_id !== catalog.company_id
          || centerReadbackActorId !== catalog.actor.user_id
          || !isCurrentContextEpoch(centerReadbackEpoch)
          || !selectionMatches
          || !sceneKeysMatch
          || !updatesBelong
        ) {
          centerReadback.value = null;
          centerReadbackEpoch = -1;
          centerReadbackActorId = 0;
        }
      }
      catalogKey = key;
      catalogEpoch = epoch;
      state.value = 'ready';
    } catch (error) {
      if (!current(key, epoch) || request !== sequence) return;
      errorMessage.value = error instanceof Error ? error.message : '场景目录读取失败';
      state.value = 'error';
    }
  }

  function toggleCenter(centerKey: string) {
    if (busy.value || state.value !== 'ready') return;
    const center = businessCenters.value.find(row => row.key === centerKey);
    if (!center || !center.enable_allowed) return;
    const selected = new Set(selectedCenterKeys.value);
    if (selected.has(centerKey)) selected.delete(centerKey);
    else selected.add(centerKey);
    selectedCenterKeys.value = [...selected];
    centerReadback.value = null;
    centerReadbackEpoch = -1;
    centerReadbackActorId = 0;
    errorMessage.value = '';
  }

  async function commitCenterUpdate(
    params: Record<string, unknown>,
    expected: Parameters<typeof requireScenarioCenterReadback>[1],
    fallbackSelection: string[],
  ) {
    if (busy.value || refreshRequired || state.value !== 'ready' || session.initStatus !== 'ready'
      || !centerActivation.value || !current(catalogKey, catalogEpoch)) return false;
    const key = contextKey();
    const epoch = currentContextEpoch();
    const operation = ++mutation;
    busy.value = true;
    errorMessage.value = '';
    centerReadback.value = null;
    centerReadbackEpoch = -1;
    centerReadbackActorId = 0;
    readback.value = null;
    readbackEpoch = -1;
    readbackActorId = 0;
    let verifiedReadback: ScenarioCenterReadback | null = null;
    try {
      const response = await intentRequest<ScenarioCenterReadback>({
        intent: centerActivation.value.intent,
        params,
      });
      if (!current(key, epoch) || operation !== mutation) return false;
      refreshRequired = true;
      verifiedReadback = requireScenarioCenterReadback(response, expected);
      centerReadback.value = verifiedReadback;
      centerReadbackEpoch = epoch;
      centerReadbackActorId = actor.value?.user_id ?? 0;
      selectedCenterKeys.value = verifiedReadback.center_keys;
      await session.loadAppInit({ force: true });
      if (current(key, epoch) && operation === mutation) {
        refreshRequired = false;
        await load();
      }
      return state.value === 'ready';
    } catch (error) {
      if (!current(key, epoch) || operation !== mutation) return false;
      if (!verifiedReadback && !refreshRequired) {
        selectedCenterKeys.value = fallbackSelection;
        state.value = 'ready';
        errorMessage.value = `业务中心启用失败，已恢复原状态：${
          error instanceof Error ? error.message : '业务中心启用失败'
        }`;
        return false;
      }
      centerReadback.value = verifiedReadback;
      state.value = 'error';
      const message = error instanceof Error ? error.message : '业务中心启用失败';
      errorMessage.value = refreshRequired && verifiedReadback
        ? `业务中心状态已保存，但导航刷新失败。请点击刷新恢复：${message}`
        : refreshRequired
          ? `业务中心写入结果尚未确认，请点击刷新只读恢复：${message}`
          : message;
      return false;
    } finally {
      if (operation === mutation) busy.value = false;
    }
  }

  async function applyCenters() {
    if (busy.value || state.value !== 'ready') return false;
    const centers = businessCenters.value.filter(center => selectedCenterKeys.value.includes(center.key));
    if (centers.some(center => !center.enable_allowed)) return false;
    const authoritativeSelection = businessCenters.value
      .filter(center => center.configured_enabled)
      .map(center => center.key);
    return commitCenterUpdate(
      {
        company_id: companyId,
        update_mode: 'bulk',
        center_keys: centers.map(center => center.key),
      },
      {
        companyId,
        updateMode: 'bulk',
        centerKeys: centers.map(center => center.key),
        knownCenterKeys: businessCenters.value.map(center => center.key),
        allowedSceneKeys: rows.value.map(row => row.scene_key),
      },
      authoritativeSelection,
    );
  }

  async function setCenterEnabled(centerKey: string, enabled: boolean) {
    if (busy.value || state.value !== 'ready') return false;
    const center = businessCenters.value.find(row => row.key === centerKey);
    if (!center || selectedCenterKeys.value.includes(centerKey) === enabled
      || (enabled && !center.enable_allowed)) return false;
    const priorSelection = selectedCenterKeys.value.slice();
    const selected = new Set(selectedCenterKeys.value);
    if (enabled) selected.add(centerKey);
    else selected.delete(centerKey);
    selectedCenterKeys.value = [...selected];
    centerReadback.value = null;
    errorMessage.value = '';
    return commitCenterUpdate(
      {
        company_id: companyId,
        update_mode: 'center',
        center_key: centerKey,
        enabled,
      },
      {
        companyId,
        updateMode: 'center',
        centerKey,
        targetEnabled: enabled,
        knownCenterKeys: businessCenters.value.map(center => center.key),
        allowedSceneKeys: rows.value.map(row => row.scene_key),
      },
      priorSelection,
    );
  }

  async function execute(row: BusinessScenario, action: ScenarioAction, menu?: ScenarioMenu) {
    if (busy.value || refreshRequired || state.value !== 'ready' || session.initStatus !== 'ready'
      || !current(catalogKey, catalogEpoch) || !rows.value.includes(row)
      || (menu
        ? !row.placements.some(placement => placement.menus.includes(menu)) || !menu.actions.includes(action)
        : !row.actions.includes(action))) return;
    const key = contextKey();
    const epoch = currentContextEpoch();
    const operation = ++mutation;
    busy.value = true;
    errorMessage.value = '';
    readback.value = null;
    readbackEpoch = -1;
    readbackActorId = 0;
    centerReadback.value = null;
    centerReadbackEpoch = -1;
    centerReadbackActorId = 0;
    let verifiedReadback: ScenarioReadback | null = null;
    const prior = {
      rows: rows.value,
      businessCenters: businessCenters.value,
      centerActivation: centerActivation.value,
      selectedCenterKeys: selectedCenterKeys.value,
      catalogCardinality: catalogCardinality.value,
      catalogPresentation: catalogPresentation.value,
      catalogStatus: catalogStatus.value,
      catalogBlockers: catalogBlockers.value,
    };
    try {
      const expected = { companyId, sceneKey: row.scene_key, menuXmlid: menu?.menu_xmlid,
        enablementScope: menu?.enablement_scope ?? row.enablement_scope, targetState: action.enabled };
      const response = await intentRequest<ScenarioReadback>({ intent: 'scenario.activation.set', params: { company_id: companyId,
        scene_key: row.scene_key, ...(menu && { menu_xmlid: menu.menu_xmlid }),
        enablement_scope: expected.enablementScope, enabled: action.enabled } });
      if (!current(key, epoch) || operation !== mutation) return;
      refreshRequired = true;
      verifiedReadback = requireScenarioReadback(response, expected);
      readback.value = verifiedReadback;
      readbackEpoch = epoch;
      readbackActorId = actor.value?.user_id ?? 0;
      centerReadback.value = null;
      await session.loadAppInit({ force: true });
      if (current(key, epoch) && operation === mutation) {
        refreshRequired = false;
        await load();
      }
    } catch (error) {
      if (!current(key, epoch) || operation !== mutation) return;
      if (!verifiedReadback && !refreshRequired) {
        rows.value = prior.rows;
        businessCenters.value = prior.businessCenters;
        centerActivation.value = prior.centerActivation;
        selectedCenterKeys.value = prior.selectedCenterKeys;
        catalogCardinality.value = prior.catalogCardinality;
        catalogPresentation.value = prior.catalogPresentation;
        catalogStatus.value = prior.catalogStatus;
        catalogBlockers.value = prior.catalogBlockers;
        state.value = 'ready';
        errorMessage.value = `场景操作失败，已恢复原状态：${
          error instanceof Error ? error.message : '场景操作失败'
        }`;
        return;
      }
      rows.value = [];
      businessCenters.value = [];
      centerActivation.value = null;
      selectedCenterKeys.value = [];
      catalogCardinality.value = null;
      catalogPresentation.value = null;
      catalogStatus.value = '';
      catalogBlockers.value = [];
      catalogCardinality.value = null;
      readback.value = verifiedReadback;
      state.value = 'error';
      const message = error instanceof Error ? error.message : '场景操作失败';
      errorMessage.value = refreshRequired && verifiedReadback
        ? `场景状态已保存，但导航刷新失败。请点击刷新恢复：${message}`
        : refreshRequired
          ? `场景写入结果尚未确认，请点击刷新只读恢复：${message}`
          : message;
    } finally {
      if (operation === mutation) busy.value = false;
    }
  }

  async function refresh() {
    if (!enabled() || busy.value) return;
    if (!session.token) { await load(); return; }
    const key = contextKey();
    const epoch = currentContextEpoch();
    const operation = ++mutation;
    busy.value = true;
    state.value = 'loading';
    rows.value = [];
    businessCenters.value = [];
    centerActivation.value = null;
    selectedCenterKeys.value = [];
    catalogCardinality.value = null;
    catalogPresentation.value = null;
    catalogStatus.value = '';
    catalogBlockers.value = [];
    catalogCardinality.value = null;
    catalogPresentation.value = null;
    try {
      // Read-only recovery: never replay scenario.activation.set after a
      // successful write whose following navigation refresh failed.
      if (refreshRequired || session.initStatus !== 'ready') await session.loadAppInit({ force: true });
      if (!current(key, epoch) || operation !== mutation) return;
      refreshRequired = false;
      await load();
    } catch (error) {
      if (!current(key, epoch) || operation !== mutation) return;
      state.value = 'error';
      errorMessage.value = error instanceof Error ? error.message : '场景刷新失败';
    } finally {
      if (operation === mutation) busy.value = false;
    }
  }

  watch(contextKey, () => {
    mutation += 1;
    busy.value = false;
    refreshRequired = false;
    readback.value = null;
    readbackEpoch = -1;
    readbackActorId = 0;
    centerReadback.value = null;
    centerReadbackEpoch = -1;
    centerReadbackActorId = 0;
    rows.value = [];
    businessCenters.value = [];
    centerActivation.value = null;
    selectedCenterKeys.value = [];
    catalogCardinality.value = null;
    catalogPresentation.value = null;
    catalogStatus.value = '';
    catalogBlockers.value = [];
    catalogCardinality.value = null;
    actor.value = null;
    targetScope.value = null;
  });
  watch(() => [contextKey(), session.initStatus], () => {
    if (busy.value) {
      sequence += 1;
      rows.value = [];
      businessCenters.value = [];
      centerActivation.value = null;
      selectedCenterKeys.value = [];
      catalogCardinality.value = null;
      catalogPresentation.value = null;
      catalogStatus.value = '';
      catalogBlockers.value = [];
      catalogCardinality.value = null;
      state.value = 'loading';
      return;
    }
    // A successful independent bootstrap also satisfies the pending refresh.
    if (session.initStatus === 'ready') refreshRequired = false;
    void load();
  }, { immediate: true });
  onScopeDispose(() => {
    if (
      refreshRequired
      && session.initStatus === 'loading'
    ) {
      if (readback.value && isCurrentContextEpoch(readbackEpoch)) {
        retainedScenarioReadback = {
          epoch: readbackEpoch,
          token: session.token,
          companyId: readback.value.readback.company_id,
          actorId: readbackActorId,
          value: readback.value,
        };
      }
      if (centerReadback.value && isCurrentContextEpoch(centerReadbackEpoch)) {
        retainedCenterReadback = {
          epoch: centerReadbackEpoch,
          token: session.token,
          companyId: centerReadback.value.company_id,
          actorId: centerReadbackActorId,
          value: centerReadback.value,
        };
      }
    }
    removeContextEpochListener();
    disposed = true;
    sequence += 1;
    mutation += 1;
  });
  return {
    rows, businessCenters, centerActivation, selectedCenterKeys, catalogCardinality,
    catalogPresentation, catalogStatus, catalogBlockers, actor, targetScope,
    readback, centerReadback, state, errorMessage, busy,
    load, refresh, execute, toggleCenter, applyCenters, setCenterEnabled,
  };
}
