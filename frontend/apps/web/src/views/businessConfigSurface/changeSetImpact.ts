import type {
  BusinessConfigChangeSet,
  BusinessConfigChangeSetItem,
} from '../../api/businessConfig';

export type BusinessConfigChangeSetImpact = {
  itemCount: number;
  pageCount: number;
  roleCount: number;
  highRiskCount: number;
  companyId: number;
  pages: string[];
  roles: string[];
  configTypes: string[];
};

const CONFIG_TYPE_LABELS: Record<BusinessConfigChangeSetItem['config_type'], string> = {
  form: '表单',
  list: '列表',
  search: '搜索',
  analysis: '分析',
  menu: '菜单',
};

function pageIdentity(item: BusinessConfigChangeSetItem): string {
  const sceneKey = String(item.scene_key || '').trim();
  if (sceneKey) return sceneKey;
  const model = String(item.model || '').trim() || '未声明模型';
  const action = item.action_id ? `入口 ${item.action_id}` : '通用入口';
  const view = String(item.view_type || '').trim() || (item.view_id ? `视图 ${item.view_id}` : '默认视图');
  return `${model} · ${action} · ${view}`;
}

function unique(values: string[]): string[] {
  return [...new Set(values.filter(Boolean))];
}

export function resolveBusinessConfigChangeSetImpact(
  changeSet: BusinessConfigChangeSet | null | undefined,
): BusinessConfigChangeSetImpact | null {
  if (!changeSet) return null;
  const pages = unique(changeSet.items.map(pageIdentity));
  const roles = unique(changeSet.items.map((item) => String(item.role_key || '').trim() || '未限定角色'));
  const configTypes = unique(changeSet.items.map((item) => CONFIG_TYPE_LABELS[item.config_type]));
  return {
    itemCount: Number(changeSet.item_count || changeSet.items.length || 0),
    pageCount: pages.length,
    roleCount: roles.length,
    highRiskCount: changeSet.items.filter((item) => item.risk_level === 'high').length,
    companyId: Number(changeSet.company_id || 0),
    pages,
    roles,
    configTypes,
  };
}
