import { computed, inject, onBeforeUnmount, type InjectionKey, type Ref } from 'vue';
import type { ContractActionButton } from './useActionViewContractActionButtonRuntime';
import type { RecordActionInvocation } from './useActionViewActionRuntime';
import type { HierarchyDict } from './hierarchyCollectionDataSource';

type HierarchyCommand = {
  key: string;
  label: string;
  method: string;
  authorityActionId: string;
  placement: 'toolbar' | 'overflow';
  availabilityField: string;
};

type HierarchyCommandSurface = {
  actions: Readonly<Ref<ContractActionButton[]>>;
  busy: Readonly<Ref<boolean>>;
  feedback: Readonly<Ref<string>>;
  run: (action: ContractActionButton, invocation: RecordActionInvocation) => Promise<void>;
};

export const hierarchyCommandSurface: InjectionKey<HierarchyCommandSurface> = Symbol('hierarchyCommandSurface');

export function readHierarchyCommands(value: unknown): HierarchyCommand[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap(raw => {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return [];
    const row = raw as HierarchyDict;
    const key = String(row.key || '').trim();
    const label = String(row.label || '').trim();
    const method = String(row.method || '').trim();
    if (!key || !label || !method || row.kind !== 'object') return [];
    return [{
      key, label, method,
      authorityActionId: String(row.authority_action_id || row.authorityActionId || '').trim(),
      placement: row.placement === 'overflow' ? 'overflow' as const : 'toolbar' as const,
      availabilityField: String(row.availability_field || row.availabilityField || '').trim(),
    }];
  });
}

export function resolveHierarchyCommandAction(command: HierarchyCommand, actions: readonly ContractActionButton[], model: string) {
  const matches = actions.filter(action => action.nativeButton
    && action.sourceChannel === 'native_tree_toolbar_action'
    && action.kind === 'object'
    && action.model === model
    && action.methodName === command.method
    && (!command.authorityActionId || action.contractActionId === command.authorityActionId));
  return matches.length === 1 ? matches[0] : undefined;
}

export function hierarchyCommandDisabledReason(
  command: HierarchyCommand, action: ContractActionButton | undefined, record: HierarchyDict | null,
): string {
  if (!action || !['record', 'recordset'].includes(action.executionScope || '') || !action.refreshPolicy) {
    return '当前页面契约未提供此命令的执行规则';
  }
  if (!action.authorityEnabled) return action.hint || '当前契约未授予此操作';
  const id = Number(record?.id);
  if (!record || !Number.isInteger(id) || id <= 0) return '请先选择记录';
  if (command.availabilityField && record[command.availabilityField] !== true) return '当前记录不允许此操作';
  return '';
}

export function useHierarchyCommandRuntime(options: {
  config: () => HierarchyDict;
  model: () => string;
  record: () => HierarchyDict | null;
  loading: Readonly<Ref<boolean>>;
  refresh: RecordActionInvocation['refreshScene'];
}) {
  const surface = inject(hierarchyCommandSurface, null);
  let mounted = true;
  onBeforeUnmount(() => { mounted = false; });

  const commands = computed(() => readHierarchyCommands(options.config().commands));
  const commandBusy = computed(() => Boolean(surface?.busy.value) || options.loading.value);
  const commandFeedback = computed(() => surface?.feedback.value || '');
  const commandActions = computed(() => {
    const actions = surface?.actions.value || [];
    const model = options.model();
    return new Map(commands.value.map(command => [command, resolveHierarchyCommandAction(command, actions, model)]));
  });
  const actionFor = (command: HierarchyCommand) => commandActions.value.get(command);
  const commandDisabledReason = (command: HierarchyCommand) =>
    hierarchyCommandDisabledReason(command, actionFor(command), options.record());

  async function runCommand(command: HierarchyCommand) {
    const action = actionFor(command);
    if (!surface || !action || commandBusy.value || commandDisabledReason(command)) return;
    const config = options.config();
    const recordId = Number(options.record()?.id);
    const isCurrent = () => mounted && options.config() === config;
    await surface.run(action, {
      recordId,
      isCurrent,
      canDispatch: () => isCurrent() && Number(options.record()?.id) === recordId
        && !options.loading.value && actionFor(command) === action && !commandDisabledReason(command),
      refreshScene: options.refresh,
    });
  }

  return { commands, commandBusy, commandFeedback, commandDisabledReason, runCommand };
}
