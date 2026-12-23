export type NativeBusinessSectionNode = {
  kind?: unknown;
  type?: unknown;
  containerType?: unknown;
  title?: unknown;
  string?: unknown;
  label?: unknown;
  visible?: unknown;
  attributes?: Readonly<Record<string, unknown>>;
};

export type NativeBusinessSectionIdentity = {
  anchor: string;
  label: string;
};

export type NativeBusinessSectionMatch<T extends NativeBusinessSectionNode> = {
  node: T;
  identity: NativeBusinessSectionIdentity;
};

export type NativeSectionHeadingNode = NativeBusinessSectionNode & {
  semanticTitle?: unknown;
};

export type GovernedFormStructureSectionNode = NativeBusinessSectionNode & {
  nodeId?: unknown;
  semanticSlot?: unknown;
  semanticGroup?: unknown;
  nativePresentation?: Readonly<Record<string, unknown>>;
  fields?: ReadonlyArray<Record<string, unknown>>;
  children?: ReadonlyArray<GovernedFormStructureSectionNode>;
};

function text(value: unknown): string {
  return String(value ?? '').trim();
}

function nodeKind(node: NativeBusinessSectionNode): string {
  return text(node.kind || node.type || node.containerType).toLowerCase();
}

function readableTitle(value: unknown): string {
  const title = text(value);
  if (!title) return '';
  if (['group', 'page', 'notebook', 'sheet', 'container', 'header', 'footer'].includes(title.toLowerCase())) return '';
  if (/^[a-z][a-z0-9_:. -]*$/i.test(title) && /[_:.]/.test(title)) return '';
  return title;
}

/**
 * Explicit native-view opt-in for a visible business section.
 *
 * A plain XML `string` remains layout metadata and is not enough to create a
 * heading or navigation entry. This preserves the existing hidden-group
 * policy while allowing a released view to identify a real business section
 * through its stable `data-sc-anchor`.
 */
export function nativeBusinessSectionIdentity(
  node: NativeBusinessSectionNode | null | undefined,
): NativeBusinessSectionIdentity | null {
  if (!node || node.visible === false || nodeKind(node) !== 'group') return null;
  const anchor = text(node.attributes?.['data-sc-anchor']);
  const label = readableTitle(node.title || node.string || node.label);
  return anchor && label ? { anchor, label } : null;
}

/**
 * Resolve the visible heading of a form-body section.
 *
 * Authority order (contract-first):
 *  1. an explicit released native opt-in (`data-sc-anchor` + readable title),
 *  2. the contract-authored section title: the released native view
 *     `string`/`label`, or the governed form-structure `semanticTitle` written
 *     by the backend semantic standardizer.
 *
 * The renderer has no authority to invent a heading. It used to translate the
 * semantic *role* into a hard-coded Chinese business label, which collapsed
 * every distinct contract section onto the same placeholder heading
 * ("基本资料") and hid the missing contract title instead of surfacing it.
 * A section without a contract-authored title therefore renders no heading;
 * "missing" must stay distinguishable from "declared".
 */
export function resolveNativeSectionHeading(
  node: NativeSectionHeadingNode | null | undefined,
  options: { fieldConfigEditable?: boolean } = {},
): string {
  if (options.fieldConfigEditable) return '';
  // Only a group container owns a business section heading; other containers
  // (sheet/div/notebook/...) render through their own presentation rules.
  if (nodeKind(node) !== 'group') return '';
  const identity = nativeBusinessSectionIdentity(node);
  if (identity) return identity.label;
  const authored = readableTitle(node?.title || node?.string || node?.label);
  if (authored) return authored;
  return text(node?.semanticTitle);
}

/**
 * A group rebuilt from the governed form-structure contract carries an
 * explicit business title even though it is not an anchored native XML
 * section.  This identity lets the task floorplan consume that existing
 * authority without promoting ordinary layout groups into navigation.
 */
export function governedFormStructureSectionIdentity(
  node: GovernedFormStructureSectionNode | null | undefined,
): NativeBusinessSectionIdentity | null {
  if (!node || node.visible === false || nodeKind(node) !== 'group') return null;
  const presentation = node.nativePresentation || {};
  const authority = (
    presentation.sourceAuthority && typeof presentation.sourceAuthority === 'object'
      ? presentation.sourceAuthority
      : {}
  ) as Record<string, unknown>;
  const carrier = text(authority.runtime_carrier || authority.runtimeCarrier).toLowerCase();
  const governed = authority.no_business_fact_authority === true
    || authority.noBusinessFactAuthority === true;
  const label = readableTitle(node.title || node.string || node.label);
  const nodeId = text(node.nodeId);
  const declaredPlacement = Boolean(text(node.semanticSlot) && text(node.semanticGroup));
  return governed && carrier.endsWith('form_structure_contract') && declaredPlacement && label && nodeId
    ? { anchor: `form-structure:${nodeId}`, label }
    : null;
}

/**
 * Collect business sections from the non-notebook, visible form body.
 *
 * Hidden ancestors terminate traversal and notebook descendants stay owned by
 * tab navigation. Both the renderer mode switch and section navigation consume
 * this function so an out-of-scope anchor cannot activate only one of them.
 */
export function collectNativeBusinessSections<T extends NativeBusinessSectionNode>(
  nodes: readonly T[],
  options: {
    childrenOf: (node: T) => readonly T[];
    isVisible?: (node: T) => boolean;
  },
): NativeBusinessSectionMatch<T>[] {
  const matches: NativeBusinessSectionMatch<T>[] = [];
  const isVisible = options.isVisible || ((node: T) => node.visible !== false);

  function visit(node: T, insideNotebook = false) {
    if (!isVisible(node)) return;
    const kind = nodeKind(node);
    const identity = insideNotebook ? null : nativeBusinessSectionIdentity(node);
    if (identity) matches.push({ node, identity });
    options.childrenOf(node).forEach((child) => visit(child, insideNotebook || kind === 'notebook'));
  }

  nodes.forEach((node) => visit(node));
  return matches;
}

export function nativeActionEntryHelp(node: NativeBusinessSectionNode): string {
  const isActionEntry = /(?:^|\s)sc-action-entry(?:\s|$)/.test(text(node.attributes?.class));
  return isActionEntry ? text(node.attributes?.help) : '';
}

export function nativeActionEntrySectionTitle(
  title: string,
  pageHeading: string | undefined,
  entries: readonly NativeBusinessSectionNode[],
  collapsible: boolean,
): string {
  return !collapsible && title === pageHeading && entries.length > 0 && entries.every(nativeActionEntryHelp)
    ? ''
    : title;
}

export function nativeActionEntryHeading<T extends NativeBusinessSectionNode & {
  children: readonly T[];
  fields?: readonly unknown[];
}>(nodes: readonly T[]): string {
  const hasFields = (node: T): boolean => node.visible !== false
    && (nodeKind(node) === 'field' || Boolean(node.fields?.length) || node.children.some(hasFields));
  if (nodes.some(hasFields)) return '';
  const sections = collectNativeBusinessSections(nodes, { childrenOf: node => node.children });
  const actionSections = sections.filter(({ node }) => node.children.length > 0
    && node.children.every(child => nodeKind(child) === 'button' && nativeActionEntryHelp(child)));
  return actionSections.length === 1 ? actionSections[0].identity.label : '';
}
