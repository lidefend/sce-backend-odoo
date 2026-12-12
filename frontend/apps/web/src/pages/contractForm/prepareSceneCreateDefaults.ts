import { defaultContractFormRecord, type TakeCreateDefaultsRead } from '../../app/runtime/contractFormDataRuntime';
import {
  collectContractV2ButtonStatusById,
  resolveContractV2ActionRules,
  resolveContractV2ContainerTree,
  resolveContractV2EffectiveFormCapabilities,
  resolveContractV2FormFieldMap,
  resolveContractV2MainData,
  resolveContractV2ModifierValues,
  resolveContractV2PageAccessVerdict,
  resolveContractV2VisibleFieldCodes,
} from '../../app/contracts/v2/store';
import type { ContractV2NormalizedStore } from '../../app/contracts/v2/types';
import { buildContractFormActions } from './contractActionPresentation';
import { resolveCreateDefaultGetRequest } from './createDefaults';
import { resolveFormPersistenceAuthorityError } from './formPersistenceAuthority';
import {
  collectDeclaredFormDataFieldNames,
  normalizeContractV2ContainersForNativeForm,
  type NativeLayoutLikeNode,
} from './nativeLayoutUtils';
import { resolveRecordWritePolicy } from './recordWriteProtocol';

export function prepareSceneCreateDefaults(store: ContractV2NormalizedStore): TakeCreateDefaultsRead | undefined {
  const { model, viewType } = store.snapshot.pageInfo;
  const capabilities = resolveContractV2EffectiveFormCapabilities(store);
  if (viewType !== 'form' || store.snapshot.statusContract.globalStatus?.effectiveRenderProfile !== 'create'
    || !capabilities?.read || !capabilities.create || resolveContractV2PageAccessVerdict(store).blocked) return;

  try {
    const fields = resolveContractV2FormFieldMap(store);
    const declaredNames = collectDeclaredFormDataFieldNames({
      fields,
      rawNativeLayoutNodes: normalizeContractV2ContainersForNativeForm(
        resolveContractV2ContainerTree(store) as unknown as NativeLayoutLikeNode[],
      ),
      layoutFieldNames: [],
      visibleFields: resolveContractV2VisibleFieldCodes(store),
      statusField: '',
      mainData: resolveContractV2MainData(store),
    });
    // The renderer can add fields from its presentation, but only from the same
    // descriptors. Start early when none of those additions can change the read.
    if (!declaredNames.length) return;
    const source = { primaryDataSource: store.primaryDataSource || {}, model };
    const tokenField = resolveRecordWritePolicy(store.snapshot.runtimeContract.recordVersionPolicy)?.tokenField;
    const knownFieldNames = [...declaredNames, 'display_name'].filter(name => name !== tokenField);
    const additionalNames = Object.keys(fields).filter(name => name !== tokenField);
    const request = resolveCreateDefaultGetRequest({ ...source, fieldNames: knownFieldNames });
    const possible = resolveCreateDefaultGetRequest({ ...source, fieldNames: [...knownFieldNames, ...additionalNames] });
    if (!request || request.fields.length !== possible?.fields.length) return;

    const save = buildContractFormActions({
      model,
      recordId: 0,
      renderProfile: 'create',
      v2ActionRuleList: resolveContractV2ActionRules(store) as unknown as Array<Record<string, unknown>>,
      v2ButtonStatus: collectContractV2ButtonStatusById(store),
      values: resolveContractV2ModifierValues(store, {}),
    }).find(action => action.authorityActionId === 'form.save');
    if (resolveFormPersistenceAuthorityError(save ?? null, 'create')) return;

    const identity = JSON.stringify(request);
    const read = defaultContractFormRecord(request);
    void read.catch(() => {});
    let taken = false;
    return (requested) => {
      if (taken || JSON.stringify(requested) !== identity) return undefined;
      taken = true;
      return read;
    };
  } catch {
    // The form lifecycle owns the error presentation for an invalid contract.
    return undefined;
  }
}
