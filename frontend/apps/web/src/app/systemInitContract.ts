import {
  SYSTEM_INIT_V2_CONTRACT,
  type AppInitResponse,
} from '@sc/schema';
import { contractGapError } from './contract/contractGap';
import { decodePageOrchestrationContract } from './pageOrchestration';
import { requireErrorStateContract } from './productErrorState';
import { requireStructuredStartupCapabilities } from './productCapabilityCatalogProjection';
import { decodeRecordContextContract } from './recordContextContract';
import {
  normalizeRouteAuthorityContract,
  routeAuthorityForPrincipal,
} from './routeAuthority';
import { parseScenarioSurface } from './scenarioSurface';

const DECLARATION_LAYER = 'P0:smart_core:contracts/schemas/system-init.yaml';

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function gap(path: string, message: string): never {
  throw contractGapError(
    {
      kind: 'contract_defect',
      missing: path,
      requiredDeclarationLayer: DECLARATION_LAYER,
    },
    message,
  );
}

function matchesType(value: unknown, expected: string): boolean {
  switch (expected) {
    case 'array':
      return Array.isArray(value);
    case 'boolean':
      return typeof value === 'boolean';
    case 'integer':
      return typeof value === 'number' && Number.isInteger(value);
    case 'null':
      return value === null;
    case 'number':
      return typeof value === 'number' && Number.isFinite(value);
    case 'object':
      return isRecord(value);
    case 'string':
      return typeof value === 'string';
    default:
      return false;
  }
}

function requireObject(value: unknown, path: string): Record<string, unknown> {
  if (!isRecord(value)) gap(path, `${path} 必须是对象`);
  return value;
}

function decodePageContracts(value: unknown): AppInitResponse['page_contracts'] {
  const source = requireObject(value, '$.page_contracts');
  const decoded: Record<string, unknown> = { ...source };
  if (Object.prototype.hasOwnProperty.call(source, 'pages')) {
    const pages = requireObject(source.pages, '$.page_contracts.pages');
    decoded.pages = Object.fromEntries(
      Object.entries(pages).map(([pageKey, pageValue]) => {
        const path = `$.page_contracts.pages.${pageKey}`;
        const page = { ...requireObject(pageValue, path) };
        if (Object.prototype.hasOwnProperty.call(page, 'page_orchestration')) {
          try {
            page.page_orchestration = decodePageOrchestrationContract(page.page_orchestration);
          } catch (error) {
            gap(`${path}.page_orchestration`, `${path}.page_orchestration 解码失败: ${String(error)}`);
          }
        }
        return [pageKey, page];
      }),
    );
  }
  if (source.error_states !== undefined && source.error_states !== null) {
    decoded.error_states = requireErrorStateContract(source.error_states);
  }
  return decoded as AppInitResponse['page_contracts'];
}

function decodeSceneReadyContract(value: unknown): Record<string, unknown> {
  const source = requireObject(value, '$.scene_ready_contract');
  const decoded = { ...source };
  const seenSceneKeys = new Set<string>();
  let sceneRows: unknown[] = [];
  if (Object.prototype.hasOwnProperty.call(source, 'scenes')) {
    if (!Array.isArray(source.scenes)) {
      gap('$.scene_ready_contract.scenes', '$.scene_ready_contract.scenes 必须是数组');
    }
    sceneRows = source.scenes;
    sceneRows.forEach((scene, index) => {
      const path = `$.scene_ready_contract.scenes[${index}]`;
      const row = requireObject(scene, path);
      const sceneDescriptor = Object.prototype.hasOwnProperty.call(row, 'scene')
        ? requireObject(row.scene, `${path}.scene`)
        : {};
      const page = Object.prototype.hasOwnProperty.call(row, 'page')
        ? requireObject(row.page, `${path}.page`)
        : {};
      const sceneKey = sceneDescriptor.key;
      const pageSceneKey = page.scene_key;
      if (sceneKey !== undefined && typeof sceneKey !== 'string') {
        gap(`${path}.scene.key`, `${path}.scene.key 必须是字符串`);
      }
      if (pageSceneKey !== undefined && typeof pageSceneKey !== 'string') {
        gap(`${path}.page.scene_key`, `${path}.page.scene_key 必须是字符串`);
      }
      const normalizedSceneKey = String(sceneKey || '').trim();
      const normalizedPageSceneKey = String(pageSceneKey || '').trim();
      if (
        normalizedSceneKey
        && normalizedPageSceneKey
        && normalizedSceneKey !== normalizedPageSceneKey
      ) {
        gap(
          `${path}.page.scene_key`,
          `${path}.scene.key 与 ${path}.page.scene_key 必须声明同一 Scene 身份`,
        );
      }
      const identity = normalizedSceneKey || normalizedPageSceneKey;
      if (!identity) {
        gap(`${path}.scene.key`, `${path} 必须声明 scene.key 或 page.scene_key`);
      }
      if (seenSceneKeys.has(identity)) {
        gap(`${path}.scene.key`, `${path} 重复声明 Scene 身份 ${identity}`);
      }
      seenSceneKeys.add(identity);
    });
    decoded.scenes = sceneRows;
  }
  if (Object.prototype.hasOwnProperty.call(source, 'meta')) {
    const meta = requireObject(source.meta, '$.scene_ready_contract.meta');
    if (Object.prototype.hasOwnProperty.call(meta, 'scene_count')) {
      if (!Number.isInteger(meta.scene_count) || Number(meta.scene_count) !== sceneRows.length) {
        gap(
          '$.scene_ready_contract.meta.scene_count',
          '$.scene_ready_contract.meta.scene_count 必须等于 scenes 长度',
        );
      }
    }
  }
  const activeSceneKey = source.active_scene_key;
  if (activeSceneKey !== undefined && typeof activeSceneKey !== 'string') {
    gap('$.scene_ready_contract.active_scene_key', '$.scene_ready_contract.active_scene_key 必须是字符串');
  }
  const normalizedActiveSceneKey = String(activeSceneKey || '').trim();
  if (normalizedActiveSceneKey && !seenSceneKeys.has(normalizedActiveSceneKey)) {
    gap(
      '$.scene_ready_contract.active_scene_key',
      `$.scene_ready_contract.active_scene_key 未指向已声明 Scene ${normalizedActiveSceneKey}`,
    );
  }
  return decoded;
}

function applyModeRules(
  data: Record<string, unknown>,
  mode: unknown,
  rules: Record<string, { required: readonly string[]; forbidden: readonly string[] }>,
  path: string,
): void {
  const key = String(mode || '').trim();
  const rule = rules[key];
  if (!rule) gap(path, `${path} 声明了未知模式 ${key || '<empty>'}`);
  for (const field of rule.required) {
    if (!Object.prototype.hasOwnProperty.call(data, field)) {
      gap(`$.${field}`, `${path}=${key} 时缺少必需字段 ${field}`);
    }
  }
  for (const field of rule.forbidden) {
    if (Object.prototype.hasOwnProperty.call(data, field)) {
      gap(`$.${field}`, `${path}=${key} 时禁止字段 ${field}`);
    }
  }
}

/**
 * Validate the complete system.init data envelope before the session store
 * applies any producer-owned state.
 */
export function decodeSystemInitResponse(value: unknown): AppInitResponse {
  if (!isRecord(value)) gap('$', 'system.init data 必须是对象');
  const data = value;
  const allowed = new Set<string>(SYSTEM_INIT_V2_CONTRACT.allowed);
  const required = new Set<string>(SYSTEM_INIT_V2_CONTRACT.required);

  for (const field of required) {
    if (!Object.prototype.hasOwnProperty.call(data, field)) {
      gap(`$.${field}`, `system.init 缺少顶层字段 ${field}`);
    }
  }
  for (const field of Object.keys(data)) {
    if (!allowed.has(field)) {
      gap(`$.${field}`, `system.init 返回未声明顶层字段 ${field}`);
    }
  }
  for (const [field, expectedTypes] of Object.entries(SYSTEM_INIT_V2_CONTRACT.types)) {
    if (!Object.prototype.hasOwnProperty.call(data, field)) continue;
    const fieldValue = data[field];
    if (!expectedTypes.some((expected) => matchesType(fieldValue, expected))) {
      gap(`$.${field}`, `system.init.${field} 类型不符合 ${expectedTypes.join('|')}`);
    }
  }
  requireStructuredStartupCapabilities(data.capabilities);

  applyModeRules(
    data,
    data.contract_mode,
    SYSTEM_INIT_V2_CONTRACT.contractModes,
    '$.contract_mode',
  );

  const user = requireObject(data.user, '$.user');
  if (!Number.isInteger(user.id) || Number(user.id) <= 0 || typeof user.name !== 'string' || !user.name.trim()) {
    gap('$.user', 'system.init.user 必须声明正整数 id 和非空 name');
  }
  const version = requireObject(data.version, '$.version');
  if (
    typeof version.contract_version !== 'string'
    || typeof version.schema_version !== 'string'
    || typeof version.scene_version !== 'string'
  ) {
    gap('$.version', 'system.init.version 必须声明 contract_version、schema_version 和 scene_version');
  }

  const navigation = requireObject(data.navigation, '$.navigation');
  if (!Array.isArray(navigation.nav)) gap('$.navigation.nav', 'system.init.navigation.nav 必须是数组');
  const integrity = requireObject(navigation.integrity, '$.navigation.integrity');
  const visibleActionCount = Number(integrity.visible_action_count);
  const authorizedActionCount = Number(integrity.authorized_action_count);
  if (
    !Number.isInteger(visibleActionCount)
    || visibleActionCount < 0
    || !Number.isInteger(authorizedActionCount)
    || authorizedActionCount < visibleActionCount
    || Number(integrity.missing_authority_count) !== 0
  ) {
    gap('$.navigation.integrity', 'system.init.navigation.integrity 未通过闭包校验');
  }

  const roleSurface = requireObject(data.role_surface, '$.role_surface');
  const recordContext = decodeRecordContextContract(data.record_context);
  const normalizedAuthority = normalizeRouteAuthorityContract(navigation.route_authority);
  if (!normalizedAuthority) gap('$.navigation.route_authority', 'system.init.navigation.route_authority 缺失');
  const companyId = Number(recordContext?.company_id || 0);
  const scopedAuthority = routeAuthorityForPrincipal(normalizedAuthority, {
    userId: Number(user.id),
    roleCode: String(roleSurface.role_code || '').trim(),
    companyId,
  });
  if (!scopedAuthority) {
    gap('$.navigation.route_authority.principal_scope', 'Route Authority 主体与当前 user/company/role 不一致');
  }
  if (
    Object.prototype.hasOwnProperty.call(navigation, 'scenario_surface')
    && !parseScenarioSurface(navigation.scenario_surface)
  ) {
    gap('$.navigation.scenario_surface', 'Scenario Surface 存在时必须声明 ok=true 和 tree.centers 数组');
  }

  const workspaceHomeRef = requireObject(data.workspace_home_ref, '$.workspace_home_ref');
  if (typeof workspaceHomeRef.loaded !== 'boolean') {
    gap('$.workspace_home_ref.loaded', 'workspace_home_ref.loaded 必须是布尔值');
  }
  if (Object.prototype.hasOwnProperty.call(data, 'workspace_home') && workspaceHomeRef.loaded !== true) {
    gap('$.workspace_home_ref.loaded', 'workspace_home 已交付时 workspace_home_ref.loaded 必须为 true');
  }
  if (Object.prototype.hasOwnProperty.call(data, 'startup_inspect')) {
    const inspect = requireObject(data.startup_inspect, '$.startup_inspect');
    if (!isRecord(inspect.scene_governance)) {
      gap('$.startup_inspect.scene_governance', 'debug startup_inspect.scene_governance 必须是对象');
    }
  }
  return {
    ...data,
    record_context: recordContext,
    page_contracts: decodePageContracts(data.page_contracts),
    scene_ready_contract: decodeSceneReadyContract(data.scene_ready_contract),
  } as unknown as AppInitResponse;
}
