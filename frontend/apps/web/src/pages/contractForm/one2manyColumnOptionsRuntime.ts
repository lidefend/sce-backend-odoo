import { nativeModifierRelationValue } from '../../app/nativeModifierRelationValue';
import { evaluateNativeValueExpression } from './nativeRelationDomain';
import { contractGapError } from '../../app/contract/contractGap';
import { currentContextEpoch } from '../../app/contextEpoch';
import { one2manyRelationDependencyKey } from '../../components/template/one2manyRelationQuery';
import type { RelationOption } from './types';

export type One2manyColumnOptionsDependencies = {
  dynamicDomainDependencyFields: typeof import('./relationDescriptor').dynamicDomainDependencyFields;
  dynamicRelationDomainFromDescriptor: typeof import('./relationDescriptor').dynamicRelationDomainFromDescriptor;
  relationDomainFromDescriptor: typeof import('./relationDescriptor').relationDomainFromDescriptor;
  relationEntry: typeof import('./relationDescriptor').relationEntry;
  relationOptionsFromRecords: typeof import('./relationDescriptor').relationOptionsFromRecords;
  relationOrder: typeof import('./relationDescriptor').relationOrder;
  relationReadFields: typeof import('./relationDescriptor').relationReadFields;
  relationModelFromDescriptor: typeof import('./relationDescriptor').relationModel;
  relationOptionsLimit: typeof import('./relationDescriptor').relationOptionsLimit;
  relationOptionsSearchLimit: typeof import('./relationDescriptor').relationOptionsSearchLimit;
  fieldType: typeof import('./fieldUtils').fieldType;
  normalizeRelationIds: typeof import('./fieldUtils').normalizeRelationIds;
  formData: Record<string, unknown>;
  parentFieldDescriptor?: (name: string) => import('@sc/schema').FieldDescriptor | undefined;
  route: Pick<import('vue-router').RouteLocationNormalizedLoaded, 'query'>;
  pickContractNavQuery: typeof import('../../app/navigationContext').pickContractNavQuery;
  listContractFormRecords: typeof import('../../app/runtime/contractFormDataRuntime').listContractFormRecords;
  fetchRelationOptionsFromRuntime: ReturnType<typeof import('./useRelationRuntime').useRelationRuntime>['fetchRelationOptions'];
  captureRelationRequest?: ReturnType<typeof import('./useRelationRuntime').useRelationRuntime>['captureRelationRequest'];
  one2manyFieldRows: ReturnType<typeof import('./useOne2manyRuntime').useOne2manyRuntime>['fieldRows'];
  ensureRelationFieldDescriptors: (fieldName: string) => Promise<void>;
  one2manyRelationFieldDescriptor: (fieldName: string, columnName: string) => import('@sc/schema').FieldDescriptor | undefined;
};

export function createOne2manyColumnOptionsRuntime(
  dependencies: One2manyColumnOptionsDependencies,
) {
  const {
    dynamicDomainDependencyFields,
    dynamicRelationDomainFromDescriptor,
    ensureRelationFieldDescriptors,
    fetchRelationOptionsFromRuntime,
    fieldType,
    formData,
    listContractFormRecords,
    normalizeRelationIds,
    one2manyFieldRows,
    one2manyRelationFieldDescriptor,
    pickContractNavQuery,
    relationDomainFromDescriptor,
    relationEntry,
    relationModelFromDescriptor,
    relationOptionsFromRecords,
    relationOptionsLimit,
    relationOptionsSearchLimit,
    relationOrder,
    relationReadFields,
    route,
  } = dependencies;

  const rowValuesFor = (fieldName: string, rowKey: string) => {
    const row = one2manyFieldRows(fieldName).find(
      (item: { key?: string }) => item.key === rowKey,
    );
    return row?.values && typeof row.values === 'object' ? row.values : {};
  };
  const hasDependencyValue = (value: unknown) => (
    value !== undefined && value !== null && value !== '' && value !== false
  );
  const parentDependencyValue = (
    descriptor: import('@sc/schema').FieldDescriptor | undefined,
    fieldName: string,
  ) => {
    const current = formData[fieldName];
    if (hasDependencyValue(current)) return current;
    const context = descriptor?.context;
    const projected = context && typeof context === 'object' && !Array.isArray(context)
      ? (context as Record<string, unknown>)[fieldName]
      : undefined;
    return hasDependencyValue(projected) ? projected : current;
  };

  async function queryOne2manyColumnOptions(
    fieldName: string,
    rowKey: string,
    column: { name: string; key?: string; widget?: string; nativeFieldDescriptor?: import('@sc/schema').FieldDescriptor },
    keyword = '',
  ): Promise<RelationOption[]> {
    const key = `${fieldName}:${rowKey}:${column.key || column.name}`;
    const pageOwnsRequest = dependencies.captureRelationRequest?.(`one2many-column-options:${key}`) ?? (() => true);
    const contextEpoch = currentContextEpoch();
    const isCurrent = () => pageOwnsRequest() && currentContextEpoch() === contextEpoch;
    if (!isCurrent()) return [];
    try {
      await ensureRelationFieldDescriptors(fieldName);
    } catch (error) {
      if (!isCurrent()) return [];
      throw error;
    }
    if (!isCurrent()) return [];
    const descriptor = column.nativeFieldDescriptor || one2manyRelationFieldDescriptor(fieldName, column.name);
    const relation = relationModelFromDescriptor(descriptor);
    const entry = relationEntry(descriptor);
    if (!relation || entry?.canRead !== true) return [];
    const rowValues = rowValuesFor(fieldName, rowKey);
    const effectiveContext: Record<string, unknown> = {
      ...pickContractNavQuery(route.query as Record<string, unknown>),
      ...(descriptor?.context || {}),
    };
    const fieldNameForContext = fieldName;
    for (const deferred of descriptor?.nativeContextStages || []) {
      if ('values' in deferred) { Object.assign(effectiveContext, deferred.values); continue; }
      const expression = deferred.expression;
      const evaluated = evaluateNativeValueExpression(expression, expression.raw, (name) => {
        const parent = deferred.scope === 'parent' || name.startsWith('parent.');
        const fieldName = name.startsWith('parent.') ? name.slice(7) : name;
        const value = parent
          ? parentDependencyValue(descriptor, fieldName)
          : rowValues[fieldName];
        const field = parent ? dependencies.parentFieldDescriptor?.(fieldName)
          : one2manyRelationFieldDescriptor(fieldNameForContext, fieldName);
        if (!field && Array.isArray(value)) throw contractGapError({kind: 'contract_defect',
          missing: `relation.context_dependency_type.${fieldName}`, requiredDeclarationLayer: 'P0:smart_core:native_context'},
        '关系上下文依赖缺少类型声明');
        return nativeModifierRelationValue(value, fieldType(field));
      });
      if (!evaluated || typeof evaluated !== 'object' || Array.isArray(evaluated)) {
        throw contractGapError({ kind: 'contract_defect', missing: 'relation.context_expression',
          requiredDeclarationLayer: 'P0:smart_core:native_context' }, '关系上下文声明不可求值');
      }
      Object.assign(effectiveContext, evaluated);
    }
    const dynamicDomain = dynamicRelationDomainFromDescriptor({
      descriptor,
      context: effectiveContext,
      resolveDependencyValue: (dependencyName: string) => {
        const normalized = String(dependencyName || '').trim();
        if (normalized.startsWith('parent.')) {
          return parentDependencyValue(descriptor, normalized.slice('parent.'.length));
        }
        return rowValues[normalized];
      },
      normalizeDependencyValue: (dependencyName: string, value: unknown) => {
        const dependency = dependencyName.startsWith('parent.')
          ? dependencies.parentFieldDescriptor?.(dependencyName.slice('parent.'.length))
          : one2manyRelationFieldDescriptor(fieldName, dependencyName);
        if (!dependency && Array.isArray(value)) throw contractGapError({ kind: 'contract_defect', missing: `relation.domain_dependency_type.${dependencyName}`,
          requiredDeclarationLayer: 'P0:smart_core:relation_domain' }, '关系筛选依赖类型未提供，无法加载可选内容');
        if (fieldType(dependency) === 'many2one' && Array.isArray(value)) return normalizeRelationIds(value)[0] ?? false;
        return ['many2many', 'one2many'].includes(fieldType(dependency))
          ? normalizeRelationIds(value)
          : value;
      },
      currentFieldValue: (dependencyName: string) => rowValues[dependencyName],
    });
    const domain = relationDomainFromDescriptor({
      descriptor,
      dynamicDomain,
      routeDefaultType: String(route.query.default_type || '').trim(),
    });
    return fetchRelationOptionsFromRuntime({
      relation,
      canRead: entry.canRead,
      keyword,
      optionsLimit: relationOptionsLimit(entry),
      optionsSearchLimit: relationOptionsSearchLimit(entry),
      fetchOptions: async (search: string, limit: number) => {
        const listed = await listContractFormRecords({
          model: relation,
          fields: relationReadFields(descriptor),
          limit,
          order: relationOrder(descriptor),
          domain,
          search_term: search || undefined,
          search_mode: search && column.widget === 'many2one_barcode' ? 'native_name' : undefined,
          context: effectiveContext,
          silentErrors: true,
        });
        if (!isCurrent()) return [];
        return relationOptionsFromRecords(listed?.records, descriptor);
      },
    });
  }

  function one2manyColumnQueryScope(
    fieldName: string,
    rowKey: string,
    column: { name: string; relationDomainSupported?: boolean; nativeFieldDescriptor?: import('@sc/schema').FieldDescriptor },
  ) {
    const descriptor = column.nativeFieldDescriptor || one2manyRelationFieldDescriptor(fieldName, column.name);
    const relation = relationModelFromDescriptor(descriptor);
    const entry = relationEntry(descriptor);
    const dependencies = [...dynamicDomainDependencyFields(descriptor)];
    for (const deferred of descriptor?.nativeContextStages || []) {
      if ('values' in deferred) continue;
      for (const name of (deferred.expression.dependencies || []) as string[]) {
        const scopedName = deferred.scope === 'parent' && !name.startsWith('parent.') ? `parent.${name}` : name;
        if (!dependencies.includes(scopedName)) dependencies.push(scopedName);
      }
    }
    const rowValues = rowValuesFor(fieldName, rowKey);
    const resolveDependencyValue = (dependencyName: string) => {
      const normalized = String(dependencyName || '').trim();
      return normalized.startsWith('parent.')
        ? parentDependencyValue(descriptor, normalized.slice('parent.'.length))
        : rowValues[normalized];
    };
    return one2manyRelationDependencyKey({
      relation,
      canRead: entry?.canRead === true,
      domainSupported: column.relationDomainSupported !== false,
      dependencies,
      resolveValue: resolveDependencyValue,
    });
  }

  return { one2manyColumnQueryScope, queryOne2manyColumnOptions };
}
