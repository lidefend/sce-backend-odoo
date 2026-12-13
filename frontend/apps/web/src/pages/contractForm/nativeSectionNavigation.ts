import type {
  CanonicalFormNode,
  CanonicalFormPresentationMode,
  CanonicalFormSemanticRole,
} from '../../app/presentation/canonicalFormRenderModel';
import { fieldIsBusinessRelationCollection } from '../../app/presentation/canonicalFormFloorplan';
import type { ContractV2FormStructureSurface } from '../../app/contracts/v2/types';
import { canonicalNodeHasContent } from './canonicalFormRenderer';
import {
  collectNativeBusinessSections,
  governedFormStructureSectionIdentity,
  nativeBusinessSectionIdentity,
} from './nativeBusinessSection';

export type NativeSectionNavigationRole = 'primary' | 'subordinate';

export type WorkspaceSectionNavigationItem = {
  key: string;
  label: string;
  selector: string;
  role: CanonicalFormSemanticRole;
  contentKind: 'semantic-section' | 'relation-collection' | 'collaboration-panel' | 'audit-timeline';
  sourceType: 'node' | 'field' | 'surface';
  sourceIdentity: string;
};

export type VisibleSectionPosition = {
  key: string;
  top: number;
};

export type ActivatedSectionFallback = {
  preferredKey: string;
  visibleBottom: number;
};

export function activeSectionKeyAtAnchor(
  positions: VisibleSectionPosition[],
  anchor: number,
  activatedFallback?: ActivatedSectionFallback,
): string {
  if (!positions.length) return '';
  const anchoredKey = positions.reduce(
    (current, position) => (position.top <= anchor ? position.key : current),
    positions[0].key,
  );
  const preferred = activatedFallback
    ? positions.find((position) => position.key === activatedFallback.preferredKey)
    : undefined;
  if (
    preferred
    && preferred.top > anchor
    && preferred.top < activatedFallback!.visibleBottom
  ) return preferred.key;
  return anchoredKey;
}

export function sectionScrollDelta(
  targetTop: number,
  anchor: number,
  tolerance = 1,
): number {
  const delta = targetTop - anchor;
  return Math.abs(delta) <= tolerance ? 0 : delta;
}

export function sectionRevealTargetsContain(value: unknown, targetKey: string): boolean {
  if (typeof value !== 'string' || !targetKey) return false;
  try {
    const parsed = JSON.parse(value);
    return Array.isArray(parsed) && parsed.some((candidate) => candidate === targetKey);
  } catch {
    return false;
  }
}

export type SectionTrackOwnership = {
  pressInFlight: boolean;
  userTrackPositionHeld: boolean;
};

// The automatic follow keeps the highlight readable while the body scrolls, and
// it is allowed to slide the track for that reason.  It must not move the track
// while the reader owns the position: either they positioned it themselves, or a
// press is still in flight.  An entry that slides between the moment it is
// pressed and the moment it is released is not the entry that was pressed, so a
// press in flight suspends the follow until the press completes.
export function sectionFollowMayMoveTrack(ownership: SectionTrackOwnership): boolean {
  return !ownership.pressInFlight && !ownership.userTrackPositionHeld;
}

type NativeSectionAuthorityNode = {
  attributes?: Record<string, unknown>;
  zone?: unknown;
};

// A section's zone is contract output: the backend declares ``zone`` on every
// layout container and resolves nesting before delivery.  A released native
// view may still carry an explicit ``data-sc-navigation-role`` marker, which is
// a declared attribute, not an inference.  Nothing here may re-derive a zone
// from an authority facet or from a container kind.
export function nativeSectionNavigationRole(node: NativeSectionAuthorityNode): NativeSectionNavigationRole {
  const explicitRole = String(
    node?.attributes?.['data-sc-navigation-role']
    || node?.attributes?.sectionNavigationRole
    || '',
  ).trim().toLowerCase();
  if (explicitRole === 'subordinate') return 'subordinate';
  if (explicitRole === 'primary') return 'primary';
  const zone = String(node?.zone ?? '').trim().toLowerCase();
  if (zone === 'collaboration_zone' || zone === 'attachment_zone') return 'subordinate';
  return 'primary';
}

export type DeclaredSectionNavigationOccurrence = {
  title?: unknown;
  navigationRole?: unknown;
  sourceIdentity?: unknown;
  formTarget?: unknown;
  contractContainerId?: unknown;
  canonicalNodeId?: unknown;
  hasError?: unknown;
};

export type DeclaredSectionNavigationEntry = {
  identity: string;
  title: string;
  hasError: boolean;
};

function sectionNavigationText(value: unknown): string {
  return String(value ?? '').trim();
}

function sectionNavigationTitle(occurrence: DeclaredSectionNavigationOccurrence): string {
  const title = sectionNavigationText(occurrence.title);
  if (!title || /^默认分组\s+\d+$/.test(title)) return '';
  if (['header', 'footer'].includes(title.toLowerCase())) return '';
  return title;
}

/**
 * A navigation key identifies the declared section occurrence, never its label.
 * Renderer-provided source/target/container identities take precedence; a DOM
 * occurrence without one remains visible under its position identity.
 */
export function declaredSectionNavigationIdentity(
  occurrence: DeclaredSectionNavigationOccurrence,
  occurrenceIndex: number,
): string {
  const sourceIdentity = sectionNavigationText(occurrence.sourceIdentity);
  if (sourceIdentity) return `section-source:${sourceIdentity}`;
  const formTarget = sectionNavigationText(occurrence.formTarget);
  if (formTarget) return `form-target:${formTarget}`;
  const contractContainerId = sectionNavigationText(occurrence.contractContainerId);
  if (contractContainerId) return `contract-container:${contractContainerId}`;
  const canonicalNodeId = sectionNavigationText(occurrence.canonicalNodeId);
  if (canonicalNodeId) return `canonical-node:${canonicalNodeId}`;
  return `occurrence:${occurrenceIndex}`;
}

export function declaredSectionNavigationEntries(
  occurrences: DeclaredSectionNavigationOccurrence[],
): DeclaredSectionNavigationEntry[] {
  const seen = new Set<string>();
  const entries: DeclaredSectionNavigationEntry[] = [];
  occurrences.forEach((occurrence, index) => {
    if (sectionNavigationText(occurrence.navigationRole).toLowerCase() === 'subordinate') return;
    const title = sectionNavigationTitle(occurrence);
    if (!title) return;
    const identity = declaredSectionNavigationIdentity(occurrence, index);
    if (seen.has(identity)) return;
    seen.add(identity);
    entries.push({
      identity,
      title,
      hasError: occurrence.hasError === true,
    });
  });
  return entries;
}

type BusinessActionCandidate = { label?: string; enabled?: boolean };

export function nextBusinessActionLabel(
  primary: BusinessActionCandidate | null | undefined,
  direct: BusinessActionCandidate[],
): string {
  const candidate = primary?.enabled !== false
    ? primary
    : (direct || []).find((action) => action?.enabled !== false);
  return String(candidate?.label || '').trim();
}

/**
 * Contract-first section label.
 *
 * `semanticRole` is contract data, but a localized *business* label is not:
 * the frontend must not translate a role into a business section name. The
 * only accepted source is the contract-authored section title. A role-only
 * section keeps no navigation entry, so the missing contract title stays
 * visible as a gap instead of being silently named by the renderer.
 */
function contractSectionLabel(node: CanonicalFormNode): string {
  const title = String(node.title || '').trim();
  if (!title) return '';
  if (['group', 'page', 'notebook', 'sheet', 'container', 'header', 'footer'].includes(title.toLowerCase())) return '';
  if (/^[a-z][a-z0-9_:. -]*$/i.test(title) && /[_:.]/.test(title)) return '';
  return title;
}

function normalizedKind(node: CanonicalFormNode): string {
  return String(node.kind || '').trim().toLowerCase();
}

function selectorFor(key: string): string {
  return `[data-form-section-target="${key.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"]`;
}

export function workspaceSectionNavigationItems(nodes: CanonicalFormNode[]): WorkspaceSectionNavigationItem[] {
  const authoritativeItems: WorkspaceSectionNavigationItem[] = [];
  const emittedAnchors = new Set<string>();

  authoritativeNativeBusinessSections(nodes).forEach(({ node, identity }) => {
    if (identity && nativeSectionNavigationRole(node) === 'primary' && !emittedAnchors.has(identity.anchor)) {
      authoritativeItems.push({
        key: `node:${node.nodeId}:business-section`,
        label: identity.label,
        selector: selectorFor(`node:${node.nodeId}:business-section`),
        role: node.semanticRole || 'context',
        contentKind: 'semantic-section',
        sourceType: 'node',
        sourceIdentity: node.nodeId,
      });
      emittedAnchors.add(identity.anchor);
    }
  });
  if (authoritativeItems.length) {
    // A configured section owns its descendants, not unrelated notebooks.
    // Retain collection navigation outside those sections without duplicating
    // collections already reached through an authoritative section anchor.
    const unowned = (rows: CanonicalFormNode[], insideNotebook = false): CanonicalFormNode[] => rows.flatMap((node) => {
      if (nativeBusinessSectionIdentity(node)) return [];
      const inNotebook = insideNotebook || node.kind === 'notebook';
      return [{ ...node, fields: inNotebook ? node.fields : [], children: unowned(node.children, inNotebook) }];
    });
    return [...authoritativeItems, ...relationshipCollectionNavigationItems(unowned(nodes))];
  }

  const items: WorkspaceSectionNavigationItem[] = [];
  const emittedRoles = new Set<CanonicalFormSemanticRole>();

  function visit(node: CanonicalFormNode, inheritedRole: CanonicalFormSemanticRole | '' = '') {
    if (!node.visible) return;
    const role = node.semanticRole;
    const kind = normalizedKind(node);
    const label = contractSectionLabel(node);
    if (kind !== 'field' && role && label && role !== inheritedRole && !emittedRoles.has(role)) {
      const key = `node:${node.nodeId}:${role}`;
      items.push({
        key,
        label,
        selector: selectorFor(key),
        role,
        contentKind: 'semantic-section',
        sourceType: 'node',
        sourceIdentity: node.nodeId,
      });
      emittedRoles.add(role);
    }
    node.children.forEach((child) => visit(child, role || inheritedRole));
  }

  nodes.forEach((node) => visit(node));
  return [...items, ...relationshipCollectionNavigationItems(nodes)];
}

export function authoritativeNativeBusinessSections(nodes: CanonicalFormNode[]) {
  return collectNativeBusinessSections(nodes, {
    childrenOf: (node) => node.children,
    isVisible: canonicalNodeHasContent,
  });
}

export function governedFormStructureSectionNavigationItems(
  nodes: CanonicalFormNode[],
): WorkspaceSectionNavigationItem[] {
  const items: WorkspaceSectionNavigationItem[] = [];
  const emitted = new Set<string>();

  function visit(node: CanonicalFormNode) {
    if (!node.visible) return;
    const identity = governedFormStructureSectionIdentity(node) || nativeBusinessSectionIdentity(node);
    if (identity && !emitted.has(identity.anchor)) {
      items.push({
        key: identity.anchor,
        label: identity.label,
        selector: selectorFor(identity.anchor),
        role: node.semanticRole || 'context',
        contentKind: 'semantic-section',
        sourceType: 'node',
        sourceIdentity: node.nodeId,
      });
      emitted.add(identity.anchor);
      return;
    }
    node.children.forEach(visit);
  }

  nodes.forEach(visit);
  return items;
}

/**
 * A task contract still owns task actions and workflow presentation, but an
 * explicitly anchored native business section remains the structural
 * authority for its body. This is deliberately opt-in: unanchored layout
 * groups continue through the ordinary task floorplan classification.
 */
export function shouldPreserveAuthoritativeBusinessSections(
  presentationMode: CanonicalFormPresentationMode,
  nodes: CanonicalFormNode[],
): boolean {
  if (presentationMode !== 'task') return false;
  const sections = authoritativeNativeBusinessSections(nodes);
  if (!sections.length) return false;

  // A native anchor declares authority for that section, not automatically
  // for every sibling in the form.  Only switch the whole body to the native
  // section renderer when every visible, non-notebook business field is owned
  // by an anchored section.  Otherwise the anchors are embedded into the task
  // floorplan and the remaining native fields keep their existing projection.
  function hasUnownedBusinessField(node: CanonicalFormNode, insideSection = false, insideNotebook = false): boolean {
    if (!node.visible) return false;
    const kind = String(node.kind || '').trim().toLowerCase();
    const functionalContainer = ['header', 'statusbar', 'button_box', 'chatter', 'activity', 'attachment'].includes(kind);
    if (functionalContainer || insideNotebook || kind === 'notebook') return false;
    const ownsSection = insideSection || Boolean(nativeBusinessSectionIdentity(node));
    if (ownsSection) return false;
    if (node.fields.some((field) => field.visible)) return true;
    return node.children.some((child) => hasUnownedBusinessField(child, false, false));
  }

  return !nodes.some((node) => hasUnownedBusinessField(node));
}

export function relationshipCollectionNavigationItems(
  nodes: CanonicalFormNode[],
  presentable: (field: CanonicalFormNode['fields'][number]) => boolean = () => true,
): WorkspaceSectionNavigationItem[] {
  const items: WorkspaceSectionNavigationItem[] = [];
  const candidates = new Map<string, CanonicalFormNode['fields'][number]>();

  function semanticRegion(slot: unknown, group: unknown): string {
    const normalizedSlot = String(slot || '').trim();
    const normalizedGroup = String(group || '').trim();
    return normalizedSlot && normalizedGroup ? `structure:${normalizedSlot}:${normalizedGroup}` : '';
  }

  function occurrenceScore(field: CanonicalFormNode['fields'][number]) {
    const descriptor = field.fieldDescriptor && typeof field.fieldDescriptor === 'object'
      ? field.fieldDescriptor as Record<string, unknown>
      : {};
    const subview = descriptor.subview;
    const hasStructuredSubview = Boolean(subview && typeof subview === 'object' && !Array.isArray(subview));
    const widget = String(field.widgetType || '').trim().toLowerCase();
    return (hasStructuredSubview ? 20 : 0)
      + (field.fieldType.trim().toLowerCase() === 'one2many' ? 10 : 0)
      + (widget === 'many2many_tags' ? -1 : 0);
  }

  function visit(
    node: CanonicalFormNode,
    inheritedRegion = '',
    inheritedBusinessRegion = '',
  ) {
    if (!node.visible) return;
    const businessSection = nativeBusinessSectionIdentity(node);
    const businessRegion = businessSection
      ? `business:${businessSection.anchor}`
      : inheritedBusinessRegion;
    const nodeRegion = businessRegion
      || semanticRegion(node.semanticSlot, node.semanticGroup)
      || inheritedRegion;
    node.fields.filter((field) => (
      field.visible && fieldIsBusinessRelationCollection(field) && presentable(field)
    )).forEach((field) => {
      const fieldRegion = businessRegion
        || semanticRegion(field.semanticSlot, field.semanticGroup)
        || nodeRegion
        || 'page';
      const fieldIdentity = String(field.fieldCode || field.widgetId).trim() || field.widgetId;
      const identity = `${fieldRegion}\u0000${fieldIdentity}`;
      const current = candidates.get(identity);
      if (!current || occurrenceScore(field) > occurrenceScore(current)) candidates.set(identity, field);
    });
    node.children.forEach((child) => visit(child, nodeRegion, businessRegion));
  }

  nodes.forEach((node) => visit(node));
  candidates.forEach((field) => {
    const label = String(field.label || '').trim();
    if (!label) return;
    const key = `field:${field.widgetId}:relation`;
    items.push({
      key,
      label,
      selector: selectorFor(key),
      role: 'relation',
      contentKind: 'relation-collection',
      sourceType: 'field',
      sourceIdentity: field.widgetId,
    });
  });
  return items;
}

/**
 * Navigation items for the surfaces the contract declares.
 *
 * The declaration is the authority: the label, the region role and the region
 * identity all come from `formStructureContract.surfaces`, so the renderer
 * cannot invent a region or add a second entry for a sub-region.  A gated
 * sub-region (for example the audit timeline) is not a navigation entry of its
 * own; it renders inside its owning surface when its authorization allows it.
 */
export function contractSurfaceNavigationItems(
  surfaces: readonly ContractV2FormStructureSurface[],
): WorkspaceSectionNavigationItem[] {
  return surfaces.map((surface) => ({
    key: `surface:${surface.surface}`,
    label: surface.title,
    selector: `[data-form-section-target="surface:${surface.surface}"]`,
    role: surface.role as CanonicalFormSemanticRole,
    contentKind: surface.contentKind,
    sourceType: 'surface',
    sourceIdentity: surface.sourceIdentity,
  }));
}
