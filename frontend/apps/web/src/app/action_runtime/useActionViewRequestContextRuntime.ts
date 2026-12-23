/* eslint-disable @typescript-eslint/no-unused-vars */
import type { Ref } from 'vue';
import type { ApiDataListContextLayer } from '@sc/schema';
import {
  mergeRequestContext,
  mergeActiveFilter,
  resolveEffectiveFilterContext as resolveEffectiveFilterContextRuntime,
  resolveEffectiveFilterDomain as resolveEffectiveFilterDomainRuntime,
  resolveEffectiveFilterDomainRaw as resolveEffectiveFilterDomainRawRuntime,
  resolveEffectiveRequestContext as resolveEffectiveRequestContextRuntime,
  resolveFilterContext,
  resolveFilterContextRaw,
  resolveFilterDomain,
  resolveFilterDomainRaw,
  resolveGroupByContext as resolveGroupByContextRuntime,
  resolveGroupByContextRaw as resolveGroupByContextRawRuntime,
} from '../runtime/actionViewRequestRuntime';

type Dict = Record<string, unknown>;

type FilterChip = {
  key: string;
  domain: unknown[];
  domainRaw: string;
  context: Dict;
  contextRaw: string;
};

type GroupByChip = {
  field: string;
  context: Dict;
  contextRaw: string;
};

type UseActionViewRequestContextRuntimeOptions = {
  routeDomainRaw: () => string;
  routeContext?: () => Dict;
  menuId: Ref<number | null>;
  activeField: Ref<string>;
  filterValue: Ref<'all' | 'active' | 'archived'>;
  contractFilterChips: Ref<FilterChip[]>;
  activeContractFilterKey: Ref<string>;
  contractSavedFilterChips: Ref<FilterChip[]>;
  activeSavedFilterKey: Ref<string>;
  activeCustomFilterDomain: Ref<unknown[]>;
  activeGroupSummaryDomain: Ref<unknown[]>;
  contractGroupByChips: Ref<GroupByChip[]>;
  activeGroupByField: Ref<string>;
};

export function useActionViewRequestContextRuntime(options: UseActionViewRequestContextRuntimeOptions) {
  function resolveContractFilterDomain() {
    return resolveFilterDomain(options.contractFilterChips.value, options.activeContractFilterKey.value);
  }

  function resolveContractFilterDomainRaw() {
    return resolveFilterDomainRaw(options.contractFilterChips.value, options.activeContractFilterKey.value);
  }

  function resolveContractFilterContext() {
    return resolveFilterContext(options.contractFilterChips.value, options.activeContractFilterKey.value);
  }

  function resolveContractFilterContextRaw() {
    return resolveFilterContextRaw(options.contractFilterChips.value, options.activeContractFilterKey.value);
  }

  function resolveSavedFilterDomain() {
    return resolveFilterDomain(options.contractSavedFilterChips.value, options.activeSavedFilterKey.value);
  }

  function resolveSavedFilterDomainRaw() {
    return resolveFilterDomainRaw(options.contractSavedFilterChips.value, options.activeSavedFilterKey.value);
  }

  function resolveSavedFilterContext() {
    return resolveFilterContext(options.contractSavedFilterChips.value, options.activeSavedFilterKey.value);
  }

  function resolveSavedFilterContextRaw() {
    return resolveFilterContextRaw(options.contractSavedFilterChips.value, options.activeSavedFilterKey.value);
  }

  function resolveEffectiveFilterDomain() {
    return resolveEffectiveFilterDomainRuntime(
      resolveContractFilterDomain(),
      resolveSavedFilterDomain(),
      Array.isArray(options.activeCustomFilterDomain.value) ? options.activeCustomFilterDomain.value : [],
      Array.isArray(options.activeGroupSummaryDomain.value) ? options.activeGroupSummaryDomain.value : [],
    );
  }

  function resolveEffectiveFilterDomainRaw() {
    return [
      options.routeDomainRaw(),
      resolveEffectiveFilterDomainRawRuntime(resolveContractFilterDomainRaw(), resolveSavedFilterDomainRaw()),
    ].map((item) => String(item || '').trim()).filter(Boolean).join(' && ');
  }

  function resolveEffectiveFilterContext() {
    return resolveEffectiveFilterContextRuntime(resolveContractFilterContext(), resolveSavedFilterContext());
  }

  function resolveGroupByContext() {
    return resolveGroupByContextRuntime(options.contractGroupByChips.value, options.activeGroupByField.value);
  }

  function resolveGroupByContextRaw() {
    return resolveGroupByContextRawRuntime(options.contractGroupByChips.value, options.activeGroupByField.value);
  }

  function resolveRouteRequestContext() {
    return options.routeContext?.() ?? {};
  }

  function resolveEffectiveRequestContext() {
    return {
      ...resolveRouteRequestContext(),
      ...resolveEffectiveRequestContextRuntime(resolveEffectiveFilterContext(), resolveGroupByContext()),
    };
  }

  function resolveFilterContextLayers(): ApiDataListContextLayer[] {
    // Each selection contributes structured defaults followed by its native expression.
    const layers = [
      resolveContractFilterContext(), resolveContractFilterContextRaw(),
      resolveSavedFilterContext(), resolveSavedFilterContextRaw(),
      resolveGroupByContext(), resolveGroupByContextRaw(),
    ];
    return layers.filter((layer) => typeof layer === 'string'
      ? !['', '{}'].includes(layer.trim())
      : Object.keys(layer).length > 0);
  }

  function mergeContext(base: Dict | string | undefined, extra?: Dict) {
    return mergeRequestContext({
      base,
      extra,
      routeContext: {},
      menuId: options.menuId.value,
    });
  }

  function mergeActiveFilterDomain(base: unknown) {
    return mergeActiveFilter(base, {
      activeField: options.activeField.value,
      filterValue: options.filterValue.value,
    });
  }

  return {
    resolveContractFilterDomain,
    resolveContractFilterDomainRaw,
    resolveContractFilterContext,
    resolveContractFilterContextRaw,
    resolveSavedFilterDomain,
    resolveSavedFilterDomainRaw,
    resolveSavedFilterContext,
    resolveSavedFilterContextRaw,
    resolveEffectiveFilterDomain,
    resolveEffectiveFilterDomainRaw,
    resolveEffectiveFilterContext,
    resolveGroupByContext,
    resolveGroupByContextRaw,
    resolveEffectiveRequestContext,
    resolveRouteRequestContext,
    resolveFilterContextLayers,
    mergeContext,
    mergeActiveFilterDomain,
  };
}
