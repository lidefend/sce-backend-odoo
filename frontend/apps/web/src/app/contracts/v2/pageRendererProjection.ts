import { contractGapError } from '../../contract/contractGap';
import type {
  PageOrchestrationBlock,
  PageOrchestrationContract,
  PageOrchestrationZone,
} from '../../pageOrchestration';
import type {
  ContractV2Container,
  ContractV2Snapshot,
  ContractV2Widget,
} from './types';

export interface ContractV2PageRendererView {
  contract: PageOrchestrationContract;
  datasets: Record<string, unknown>;
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function requiredText(value: unknown, path: string): string {
  const resolved = text(value);
  if (!resolved) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: path,
      requiredDeclarationLayer: 'P0:smart_core:page_orchestration_contract',
    }, `Composite page is missing required declaration at ${path}`);
  }

  return resolved;
}

function projectWidget(widget: ContractV2Widget, path: string): PageOrchestrationBlock {
  const key = requiredText(widget.fieldCode, `${path}.fieldCode`);
  const blockType = requiredText(
    widget.componentConfig?.blockType,
    `${path}.componentConfig.blockType`,
  );
  const dataSource = requiredText(
    widget.componentConfig?.dataSource,
    `${path}.componentConfig.dataSource`,
  );
  return {
    key,
    block_type: blockType,
    title: text(widget.label),
    data_source: dataSource,
  };
}

function projectContainer(container: ContractV2Container): PageOrchestrationZone {
  const containerId = requiredText(container.containerId, 'layoutContract.containerTree[].containerId');
  const zoneType = requiredText(container.zone, `layoutContract.${containerId}.zone`);
  const displayMode = requiredText(
    container.styleToken,
    `layoutContract.${containerId}.styleToken`,
  );
  if (!Array.isArray(container.widgetList)) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: `layoutContract.${containerId}.widgetList`,
      requiredDeclarationLayer: 'P0:smart_core:page_orchestration_contract',
    }, `Composite page is missing required declaration at layoutContract.${containerId}.widgetList`);
  }
  const blocks = container.widgetList
    .map((widget, index) => projectWidget(widget, `layoutContract.${containerId}.widgetList.${index}`));
  return {
    key: containerId,
    title: text(container.title),
    zone_type: zoneType,
    display_mode: displayMode,
    blocks,
  };
}

/**
 * Presentation-only projection from the final Contract V2.
 *
 * This function does not create page semantics: Scene identity, renderer
 * ordering, block type, labels and values are all already declared by the
 * backend contract. It only adapts the shared contract store to the existing
 * PageRenderer input shape.
 */
export function projectContractV2PageRendererView(
  snapshot: ContractV2Snapshot,
): ContractV2PageRendererView {
  const sceneKey = requiredText(
    snapshot.sceneEnvelope?.identity?.key,
    'sceneEnvelope.identity.key',
  );
  const pageId = requiredText(snapshot.pageInfo.pageId, 'pageInfo.pageId');
  const viewType = requiredText(snapshot.pageInfo.viewType, 'pageInfo.viewType');
  const layoutType = requiredText(snapshot.pageInfo.layoutType, 'pageInfo.layoutType');
  if (!Array.isArray(snapshot.layoutContract.containerTree)) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'layoutContract.containerTree',
      requiredDeclarationLayer: 'P0:smart_core:page_orchestration_contract',
    }, 'Composite page is missing required declaration at layoutContract.containerTree');
  }
  const source = snapshot.dataContract?.dataSource;
  const sourceIsObject = source !== null && typeof source === 'object' && !Array.isArray(source);
  if (!sourceIsObject) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'dataContract.dataSource',
      requiredDeclarationLayer: 'P0:smart_core:page_orchestration_contract',
    }, 'Composite page is missing required declaration at dataContract.dataSource');
  }
  const zones = snapshot.layoutContract.containerTree.map(projectContainer);
  return {
    contract: {
      scene_key: sceneKey,
      page: {
        key: pageId,
        title: snapshot.pageInfo.pageName,
        page_type: viewType,
        layout_mode: layoutType,
      },
      zones,
      data_sources: { ...source },
    },
    datasets: { ...source },
  };
}
