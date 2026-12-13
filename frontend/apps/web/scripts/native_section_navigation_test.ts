import assert from 'node:assert/strict';
import type { CanonicalFormNode } from '../src/app/presentation/canonicalFormRenderModel';
import {
  activeSectionKeyAtAnchor,
  authoritativeNativeBusinessSections,
  declaredSectionNavigationEntries,
  declaredSectionNavigationIdentity,
  governedFormStructureSectionNavigationItems,
  nextBusinessActionLabel,
  nativeSectionNavigationRole,
  relationshipCollectionNavigationItems,
  sectionFollowMayMoveTrack,
  sectionRevealTargetsContain,
  sectionScrollDelta,
  shouldPreserveAuthoritativeBusinessSections,
  workspaceSectionNavigationItems,
  contractSurfaceNavigationItems,
} from '../src/pages/contractForm/nativeSectionNavigation';
import * as nativeSectionNavigationModule from '../src/pages/contractForm/nativeSectionNavigation';
import { resolveTemplateSectionPresentation } from '../src/components/template/sectionPresentation.mapper';

assert.equal(
  resolveTemplateSectionPresentation({ title: '', kind: 'group' }).title,
  '',
  'a section without a contract title must not receive a synthetic information-group label',
);

assert.equal(sectionRevealTargetsContain('["field:line_ids:relation-collection"]', 'field:line_ids:relation-collection'), true);
assert.equal(sectionRevealTargetsContain('["field:line_ids:relation-collection-extra"]', 'field:line_ids:relation-collection'), false);
assert.equal(sectionRevealTargetsContain('not-json', 'field:line_ids:relation-collection'), false);
import {
  collectNativeBusinessSections,
  governedFormStructureSectionIdentity,
  nativeBusinessSectionIdentity,
} from '../src/pages/contractForm/nativeBusinessSection';

assert.deepEqual(nativeBusinessSectionIdentity({
  type: 'group', string: '基本信息', attributes: { 'data-sc-anchor': 'project-basic' },
}), { anchor: 'project-basic', label: '基本信息' });
assert.equal(nativeBusinessSectionIdentity({
  type: 'group', string: '普通布局组', attributes: {},
}), null, 'a title without explicit section identity remains hidden layout metadata');
assert.equal(nativeBusinessSectionIdentity({
  type: 'group', string: '隐藏章节', visible: false, attributes: { 'data-sc-anchor': 'hidden' },
}), null, 'hidden sections remain hidden even when explicitly anchored');
assert.equal(nativeBusinessSectionIdentity({
  type: 'page', string: '业务页签', attributes: { 'data-sc-anchor': 'tab' },
}), null, 'tabs retain their own navigation and do not become group headings');

const governedProjection = node({
  nodeId: 'payment.contract-basis',
  title: '结算与合同依据',
  semanticSlot: 'configured_form',
  semanticGroup: 'configured_group_2',
  nativePresentation: {
    sourceAuthority: {
      kind: 'unified_page_contract_v2',
      runtime_carrier: 'form_structure_contract',
      no_business_fact_authority: true,
    },
  },
});
assert.deepEqual(governedFormStructureSectionIdentity(governedProjection), {
  anchor: 'form-structure:payment.contract-basis',
  label: '结算与合同依据',
});
assert.deepEqual(governedFormStructureSectionNavigationItems([governedProjection]).map((item) => ({
  key: item.key, label: item.label, selector: item.selector,
})), [{
  key: 'form-structure:payment.contract-basis',
  label: '结算与合同依据',
  selector: '[data-form-section-target="form-structure:payment.contract-basis"]',
}]);
assert.equal(governedFormStructureSectionIdentity(node({
  nodeId: 'plain.layout', title: '普通布局组', nativePresentation: {},
})), null, 'an ordinary titled group must not become a governed business section');
assert.equal(governedFormStructureSectionIdentity(node({
  nodeId: 'projected.contract-basis', title: '合同依据', nativePresentation: {},
  fields: [],
  children: [node({
    nodeId: 'projected.contract-basis.contract', kind: 'field', title: '', nativePresentation: {},
    fields: [field({ semanticSlot: 'handling', semanticGroup: 'contract-basis' })], children: [],
  })],
})), null, 'descendant field placement must not promote an internal layout group into a business section');
assert.equal(governedFormStructureSectionIdentity(node({
  nodeId: 'mixed.layout', title: '普通混合布局', nativePresentation: {}, fields: [],
  children: [
    node({ nodeId: 'mixed.a', kind: 'field', title: '', fields: [field({ semanticSlot: 'a', semanticGroup: 'a' })], children: [] }),
    node({ nodeId: 'mixed.b', kind: 'field', title: '', fields: [field({ semanticSlot: 'b', semanticGroup: 'b' })], children: [] }),
  ],
})), null, 'mixed semantic placements must not promote a layout container by title alone');

const hiddenAncestorSections = collectNativeBusinessSections([node({
  nodeId: 'hidden.parent', kind: 'container', visible: false, children: [node({
    nodeId: 'hidden.child.anchor', title: '隐藏父级中的章节',
    attributes: { 'data-sc-anchor': 'hidden-child' },
  })],
})], { childrenOf: (item) => item.children, isVisible: (item) => item.visible });
assert.deepEqual(hiddenAncestorSections, [], 'a visible-looking anchor below a hidden ancestor cannot activate section mode');

const notebookOnlySections = collectNativeBusinessSections([node({
  nodeId: 'tabs.only', kind: 'notebook', children: [node({
    nodeId: 'tab.page', kind: 'page', children: [node({
      nodeId: 'tab.group.anchor', title: '页签内分区',
      attributes: { 'data-sc-anchor': 'tab-group' },
    })],
  })],
})], { childrenOf: (item) => item.children, isVisible: (item) => item.visible });
assert.deepEqual(notebookOnlySections, [], 'anchors owned by notebook content cannot activate page-level section mode');

assert.equal(nativeSectionNavigationRole({}), 'primary');
assert.equal(nativeSectionNavigationRole({
  attributes: { 'data-sc-navigation-role': 'subordinate' },
}), 'subordinate', 'released native views may explicitly keep an auxiliary section out of primary navigation');
assert.equal(nativeSectionNavigationRole({ zone: 'detail_zone' }), 'primary',
  'the contract owns the zone: a detail zone is primary navigation');
assert.equal(nativeSectionNavigationRole({ zone: 'collaboration_zone' }), 'subordinate',
  'a declared collaboration zone is subordinate navigation');
assert.equal(nativeSectionNavigationRole({ zone: 'attachment_zone' }), 'subordinate',
  'a declared attachment zone is subordinate navigation');
assert.equal(nativeSectionNavigationRole({ zone: 'detail_zone', attributes: { 'data-sc-navigation-role': 'subordinate' } }), 'subordinate',
  'an explicit released marker stays authoritative over the declared zone');
assert.equal(nativeSectionNavigationRole({
  sourceAuthority: {
    projection_only: true,
    no_business_fact_authority: true,
  },
} as never), 'primary',
  'an authority facet is not a zone: the renderer must never re-derive a zone from it');
assert.deepEqual(
  declaredSectionNavigationEntries([
    { title: '合同明细', sourceIdentity: 'lines.income' },
    { title: '合同明细', sourceIdentity: 'lines.expense' },
  ]).map(({ identity, title }) => ({ identity, title })),
  [
    { identity: 'section-source:lines.income', title: '合同明细' },
    { identity: 'section-source:lines.expense', title: '合同明细' },
  ],
  'same-labeled sections with different declared identities must remain independently visible',
);
assert.deepEqual(
  declaredSectionNavigationEntries([
    { title: '合同明细', sourceIdentity: 'lines.income' },
    { title: '合同明细', sourceIdentity: 'lines.income' },
  ]).map((item) => item.identity),
  ['section-source:lines.income'],
  'only repeated projections of the same declared identity may collapse',
);
assert.deepEqual(
  declaredSectionNavigationEntries([
    { title: '未解析章节' },
    { title: '未解析章节' },
  ]).map(({ identity, title }) => ({ identity, title })),
  [
    { identity: 'occurrence:0', title: '未解析章节' },
    { identity: 'occurrence:1', title: '未解析章节' },
  ],
  'unresolved identities remain visible as distinct DOM occurrences',
);
assert.equal(
  declaredSectionNavigationIdentity({ title: '辅助章节', sourceIdentity: 'aux', navigationRole: 'subordinate' }, 0),
  'section-source:aux',
  'identity resolution does not reinterpret declared navigation role',
);
assert.deepEqual(
  declaredSectionNavigationEntries([
    { title: '辅助章节', sourceIdentity: 'aux', navigationRole: 'subordinate' },
  ]),
  [],
  'declared subordinate sections do not enter primary navigation',
);
assert.equal(nextBusinessActionLabel({ label: '生成付款登记', enabled: true }, []), '生成付款登记');
assert.equal(nextBusinessActionLabel({ label: '不可办理', enabled: false }, [{ label: '补充资料', enabled: true }]), '补充资料');
assert.equal(nextBusinessActionLabel(null, [{ label: '不可办理', enabled: false }]), '');

function field(overrides: Record<string, unknown>) {
  return {
    widgetId: 'field.default', fieldCode: 'field_default', widgetType: '', label: '普通字段',
    visible: true, fieldType: 'char', semanticRole: '', componentKey: '', componentConfig: {}, fieldDescriptor: {},
    componentResolution: { componentKey: '', renderer: '', contractVersion: '' },
    ...overrides,
  } as unknown as CanonicalFormNode['fields'][number];
}

function node(overrides: Record<string, unknown>): CanonicalFormNode {
  return {
    nodeId: 'node.default', kind: 'group', title: '', text: '', visible: true, semanticRole: '',
    fields: [field({})], children: [],
    ...overrides,
  } as unknown as CanonicalFormNode;
}

const fieldOnlyRoles = workspaceSectionNavigationItems([node({
  fields: [
    field({ widgetId: 'project', fieldType: 'many2one', semanticRole: 'relation', label: '项目名称' }),
    field({ widgetId: 'creator', semanticRole: 'audit', label: '平台录入人' }),
  ],
})]);
assert.deepEqual(fieldOnlyRoles, [], 'field semantic roles must not create section links');
const configuredSection = node({ nodeId: 'configured', title: 'Configured', attributes: { 'data-sc-anchor': 'configured' },
  fields: [field({ widgetId: 'owned.lines', fieldType: 'one2many', label: 'Owned lines' })] });
const independentLines = node({ nodeId: 'notebook', kind: 'notebook', fields: [], children: [node({
  fields: [field({ widgetId: 'independent.lines', fieldType: 'one2many', label: 'Independent lines' })],
})] });
assert.deepEqual(workspaceSectionNavigationItems([configuredSection, independentLines]).map((item) => item.label),
  ['Configured', 'Independent lines'], 'a configured section must retain unrelated native collection navigation without duplicating owned collections');
assert.deepEqual(workspaceSectionNavigationItems([
  node({
    nodeId: 'primary.section', title: '基本信息',
    attributes: { 'data-sc-anchor': 'basic' },
  }),
  node({
    nodeId: 'auxiliary.section', title: '系统追溯',
    attributes: { 'data-sc-anchor': 'trace', 'data-sc-navigation-role': 'subordinate' },
  }),
]).map((item) => item.label), ['基本信息']);
assert.deepEqual(workspaceSectionNavigationItems([node({
  fields: [field({ widgetId: 'context.only', semanticRole: 'context', label: '普通资料字段' })],
})]), [], 'a uniform field role is still not section identity');

const hiddenSection = workspaceSectionNavigationItems([node({
  nodeId: 'hidden.context', visible: false, semanticRole: 'context',
  title: '隐藏业务章节', attributes: { 'data-sc-anchor': 'hidden-business-section' },
})]);
assert.deepEqual(hiddenSection, [], 'hidden sections must not create links');

const emptyProfileSection = workspaceSectionNavigationItems([node({
  nodeId: 'profile.hidden.content', title: '仅只读可见',
  attributes: { 'data-sc-anchor': 'profile-hidden-content' },
  fields: [field({ widgetId: 'readonly.only', visible: false })],
})]);
assert.deepEqual(
  emptyProfileSection,
  [],
  'a visible container whose profile hides all presentable content must not leave a dead navigation link',
);

const partiallyVisibleProfileSection = workspaceSectionNavigationItems([node({
  nodeId: 'profile.partially.visible', title: '部分资料可见',
  attributes: { 'data-sc-anchor': 'profile-partially-visible' },
  fields: [
    field({ widgetId: 'restricted.fact', visible: false }),
    field({ widgetId: 'available.fact', visible: true }),
  ],
})]);
assert.deepEqual(
  partiallyVisibleProfileSection.map(({ label, sourceIdentity }) => ({ label, sourceIdentity })),
  [{ label: '部分资料可见', sourceIdentity: 'profile.partially.visible' }],
  'a section with at least one presentable field must remain reachable when sibling fields are hidden',
);

const collapsedContentSection = workspaceSectionNavigationItems([node({
  nodeId: 'section.collapsed.with.content', title: '默认折叠资料',
  attributes: {
    'data-sc-anchor': 'collapsed-with-content',
    'data-sc-collapsible': '1',
    'data-sc-collapsed-by-default': '1',
  },
  fields: [field({ widgetId: 'collapsed.available.fact', visible: true })],
})]);
assert.deepEqual(
  collapsedContentSection.map(({ label, sourceIdentity }) => ({ label, sourceIdentity })),
  [{ label: '默认折叠资料', sourceIdentity: 'section.collapsed.with.content' }],
  'default-collapsed presentation must not remove a section that still contains presentable content',
);

const authoritativeSections = workspaceSectionNavigationItems([
  node({
    nodeId: 'sheet', kind: 'sheet', children: [
      node({
        nodeId: 'section.basic', title: '基本信息', semanticRole: 'context',
        attributes: { 'data-sc-anchor': 'project-basic' },
      }),
      node({
        nodeId: 'section.layout-only', title: '布局容器', semanticRole: 'context',
      }),
      node({
        nodeId: 'project.tabs', kind: 'notebook', children: [node({
          nodeId: 'tab.wbs', kind: 'page', title: 'WBS结构',
          attributes: { 'data-sc-anchor': 'wbs' },
        })],
      }),
    ],
    fields: [field({
      widgetId: 'labels', fieldType: 'many2many', semanticRole: 'relation', label: '标签',
    })],
  }),
]);
assert.deepEqual(
  authoritativeSections.map(({ label, sourceType, sourceIdentity }) => ({ label, sourceType, sourceIdentity })),
  [{ label: '基本信息', sourceType: 'node', sourceIdentity: 'section.basic' }],
  'explicit visible business sections replace inferred field and nested-tab navigation',
);
assert.equal(
  shouldPreserveAuthoritativeBusinessSections('task', [node({
    nodeId: 'section.task.authoritative', title: '合同范围',
    attributes: { 'data-sc-anchor': 'contract-scope' },
  })]),
  true,
  'task workflow semantics must not discard an explicitly anchored business section body',
);
assert.equal(
  shouldPreserveAuthoritativeBusinessSections('task', [node({
    nodeId: 'partial.sheet', kind: 'sheet', fields: [], children: [
      node({
        nodeId: 'partial.basic', title: '基本资料',
        fields: [field({ widgetId: 'partial.project', fieldCode: 'project_id' })],
      }),
      node({
        nodeId: 'partial.award', title: '中标事实确认',
        attributes: { 'data-sc-anchor': 'award-confirmation' },
        fields: [field({ widgetId: 'partial.award.amount', fieldCode: 'award_amount' })],
      }),
    ],
  })]),
  false,
  'one explicit section must not replace unanchored sibling business content',
);
assert.deepEqual(
  governedFormStructureSectionNavigationItems([node({
    nodeId: 'embedded.award', title: '中标事实确认',
    attributes: { 'data-sc-anchor': 'award-confirmation' },
  })]).map(({ label, sourceIdentity }) => ({ label, sourceIdentity })),
  [{ label: '中标事实确认', sourceIdentity: 'embedded.award' }],
  'an embedded native section keeps one shared body/navigation identity inside the task floorplan',
);
assert.equal(
  shouldPreserveAuthoritativeBusinessSections('task', [node({
    nodeId: 'section.task.layout-only', title: '普通布局容器', attributes: {},
  })]),
  false,
  'an unanchored task layout group must continue through the ordinary floorplan',
);
assert.equal(
  shouldPreserveAuthoritativeBusinessSections('workspace', [node({
    nodeId: 'section.workspace.authoritative', title: '基本资料',
    attributes: { 'data-sc-anchor': 'workspace-basic' },
  })]),
  false,
  'workspace presentation already consumes native section authority directly',
);

const unanchoredTitle = workspaceSectionNavigationItems([node({
  nodeId: 'unanchored.title', title: '不应自动显示', semanticRole: '',
})]);
assert.deepEqual(unanchoredTitle, [], 'an XML title alone must not opt a group into visible navigation');

// A semantic role is contract data, but a localized business label is not. The
// navigation label must be the contract-authored section title; a role-only
// section gets no invented name (it stays visible as a contract gap instead).
const roleOnlySection = workspaceSectionNavigationItems([node({
  nodeId: 'section.context', semanticRole: 'context', fields: [field({})],
})]);
assert.deepEqual(roleOnlySection, [], 'a role alone must not produce an invented navigation label');

const contextSection = workspaceSectionNavigationItems([node({
  nodeId: 'section.context', title: '合同基本信息', semanticRole: 'context', fields: [field({})],
})]);
assert.deepEqual(contextSection.map(({ label, role, sourceType, sourceIdentity }) => ({ label, role, sourceType, sourceIdentity })), [{
  label: '合同基本信息', role: 'context', sourceType: 'node', sourceIdentity: 'section.context',
}], 'the contract-authored section title is the navigation label');

const relationSections = workspaceSectionNavigationItems([node({
  nodeId: 'section.relations',
  fields: [
    field({ widgetId: 'lines.income', fieldCode: 'income_line_ids', fieldType: 'one2many', semanticRole: 'relation', label: '合同明细' }),
    field({ widgetId: 'lines.settlement', fieldCode: 'settlement_line_ids', fieldType: 'many2many', semanticRole: 'relation', label: '结算明细' }),
    field({ widgetId: 'transport.attachment_like', fieldCode: 'transport_attachment_ids', fieldType: 'many2many', semanticRole: 'relation', label: '传输形似附件', componentConfig: { widget: 'many2many_binary' } }),
    field({ widgetId: 'resolved.attachment_like', fieldCode: 'resolved_attachment_ids', fieldType: 'many2many', semanticRole: 'relation', label: '实现形似附件', componentResolution: { componentKey: 'ProfessionalAttachmentCollection', renderer: '', contractVersion: '' } }),
    field({ widgetId: 'descriptor.attachments', fieldCode: 'native_attachment_ids', fieldType: 'many2many', semanticRole: 'relation', label: '原生附件', fieldDescriptor: { relation: 'ir.attachment' } }),
  ],
})]);
assert.deepEqual(relationSections.map(({ label, contentKind, sourceIdentity }) => ({ label, contentKind, sourceIdentity })), [
  { label: '合同明细', contentKind: 'relation-collection', sourceIdentity: 'lines.income' },
  { label: '结算明细', contentKind: 'relation-collection', sourceIdentity: 'lines.settlement' },
  { label: '传输形似附件', contentKind: 'relation-collection', sourceIdentity: 'transport.attachment_like' },
  { label: '实现形似附件', contentKind: 'relation-collection', sourceIdentity: 'resolved.attachment_like' },
]);
assert.equal(new Set(relationSections.map((item) => item.selector)).size, 4, 'relation targets must remain distinct');
assert.equal(
  relationSections.some((item) => item.sourceIdentity === 'descriptor.attachments'),
  false,
  'only descriptor-declared attachment semantics remove a relation from business navigation',
);
assert.deepEqual(
  relationshipCollectionNavigationItems([node({
    nodeId: 'section.untitled.relation',
    fields: [field({
      widgetId: 'lines.untitled', fieldCode: 'untitled_line_ids', fieldType: 'one2many',
      semanticRole: 'relation', label: '',
    })],
  })]),
  [],
  'a visible relation without a contract-declared label must not receive a synthetic navigation title',
);

const repeatedRelationOccurrences = workspaceSectionNavigationItems([node({
  nodeId: 'section.repeated.relation',
  fields: [
    field({
      widgetId: 'purchase.tags', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
      semanticRole: 'relation', label: '采购订单', componentConfig: { nativeWidget: 'many2many_tags' },
    }),
    field({
      widgetId: 'purchase.table', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
      semanticRole: 'relation', label: '采购订单', fieldDescriptor: { subview: { tree: { columns: ['name'] } } },
    }),
  ],
})]);
assert.deepEqual(
  repeatedRelationOccurrences.map(({ label, sourceIdentity }) => ({ label, sourceIdentity })),
  [{ label: '采购订单', sourceIdentity: 'purchase.table' }],
  'tag and table occurrences of one field must yield one navigation target owned by the richer visible occurrence',
);
const componentSubviewOccurrence = relationshipCollectionNavigationItems([node({
  fields: [
    field({
      widgetId: 'transport.subview', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
      semanticRole: 'relation', label: '传输子视图', componentConfig: { subview: { tree: { columns: ['name'] } } },
    }),
    field({
      widgetId: 'descriptor.subview', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
      semanticRole: 'relation', label: '描述符子视图',
      fieldDescriptor: { subview: { tree: { columns: ['display_name'] } } },
    }),
  ],
})]);
assert.deepEqual(
  componentSubviewOccurrence.map(({ label, sourceIdentity }) => ({ label, sourceIdentity })),
  [{ label: '描述符子视图', sourceIdentity: 'descriptor.subview' }],
  'a componentConfig subview cannot win relation-occurrence ownership from fieldDescriptor',
);
const transportWidgetOccurrence = relationshipCollectionNavigationItems([node({
  fields: [
    field({
      widgetId: 'table.identity', fieldCode: 'purchase_order_ids', fieldType: 'many2many', widgetType: 'table',
      semanticRole: 'relation', label: '表格身份', componentConfig: { nativeWidget: 'many2many_tags' },
    }),
    field({
      widgetId: 'plain.table', fieldCode: 'purchase_order_ids', fieldType: 'many2many', widgetType: 'table',
      semanticRole: 'relation', label: '普通表格',
    }),
  ],
})]);
assert.deepEqual(
  transportWidgetOccurrence.map(({ sourceIdentity }) => sourceIdentity),
  ['table.identity'],
  'duplicate relation ownership uses the canonical field widget identity, not a componentConfig widget',
);
const repeatedFieldAcrossBusinessSections = relationshipCollectionNavigationItems([
  node({
    nodeId: 'section.procurement.source', title: '采购来源',
    attributes: { 'data-sc-anchor': 'procurement-source' },
    fields: [field({
      widgetId: 'purchase.source.table', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
      semanticRole: 'relation', semanticSlot: 'source_trace', semanticGroup: 'purchase_orders',
      label: '来源采购订单',
    })],
  }),
  node({
    nodeId: 'section.procurement.audit', title: '采购追溯',
    attributes: { 'data-sc-anchor': 'procurement-audit' },
    fields: [field({
      widgetId: 'purchase.audit.table', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
      semanticRole: 'relation', semanticSlot: 'source_trace', semanticGroup: 'purchase_orders',
      label: '追溯采购订单',
    })],
  }),
]);
assert.deepEqual(
  repeatedFieldAcrossBusinessSections.map(({ label, sourceIdentity }) => ({ label, sourceIdentity })),
  [
    { label: '来源采购订单', sourceIdentity: 'purchase.source.table' },
    { label: '追溯采购订单', sourceIdentity: 'purchase.audit.table' },
  ],
  'explicit business anchors must keep the same canonical field in two regions distinct even when both occurrences carry the same semantic slot/group',
);
const repeatedFieldAcrossUnanchoredSemanticRegions = relationshipCollectionNavigationItems([
  node({ nodeId: 'unrelated.leading.root', fields: [] }),
  node({
    nodeId: 'unanchored.semantic.wrapper', fields: [], children: [
      node({
        nodeId: 'semantic.procurement.source', semanticSlot: 'source_trace', semanticGroup: 'purchase_source',
        fields: [field({
          widgetId: 'semantic.purchase.source.table', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
          semanticRole: 'relation', label: '语义来源采购订单',
        })],
      }),
      node({
        nodeId: 'semantic.procurement.audit', semanticSlot: 'source_trace', semanticGroup: 'purchase_audit',
        fields: [field({
          widgetId: 'semantic.purchase.audit.table', fieldCode: 'purchase_order_ids', fieldType: 'many2many',
          semanticRole: 'relation', label: '语义追溯采购订单',
        })],
      }),
    ],
  }),
]);
assert.deepEqual(
  repeatedFieldAcrossUnanchoredSemanticRegions.map(({ label, sourceIdentity }) => ({ label, sourceIdentity })),
  [
    { label: '语义来源采购订单', sourceIdentity: 'semantic.purchase.source.table' },
    { label: '语义追溯采购订单', sourceIdentity: 'semantic.purchase.audit.table' },
  ],
  'root-array iteration metadata must not leak into region inheritance or merge distinct unanchored semantic regions',
);
assert.deepEqual(
  workspaceSectionNavigationItems([node({
    nodeId: 'section.hidden.relation.occurrences',
    fields: [
      field({ widgetId: 'purchase.tags.hidden', fieldCode: 'purchase_order_ids', fieldType: 'many2many', visible: false }),
      field({ widgetId: 'purchase.table.hidden', fieldCode: 'purchase_order_ids', fieldType: 'many2many', visible: false }),
    ],
  })]),
  [],
  'a relation whose occurrences are all hidden must not produce a dead navigation target',
);

// No fallback: a contract that cannot declare surfaces declares no region, so a
// hardcoded region label cannot survive in the navigator.
const navigationModule = nativeSectionNavigationModule as Record<string, unknown>;
assert.equal(
  navigationModule.legacySurfaceNavigationItems,
  undefined,
  'the navigator must not keep a hardcoded fallback region label',
);

// Contract-declared surfaces are consumed as declared: the label, the region
// identity and the navigation target all come from the declaration, and a
// gated sub-region never becomes a second top-level entry.
assert.deepEqual(
  contractSurfaceNavigationItems([{
    surface: 'activity',
    title: '协作记录',
    role: 'activity',
    contentKind: 'collaboration-panel',
    sourceIdentity: 'collaboration-panel',
    audit: {
      title: '历史审计',
      contentKind: 'audit-timeline',
      sourceIdentity: 'professional-audit-timeline',
      authorization: { capability: 'governance.runtime.audit', state: 'allow' },
    },
  }]),
  [{
    key: 'surface:activity',
    label: '协作记录',
    selector: '[data-form-section-target="surface:activity"]',
    role: 'activity',
    contentKind: 'collaboration-panel',
    sourceType: 'surface',
    sourceIdentity: 'collaboration-panel',
  }],
  'one declared region produces exactly one navigation entry, and the audit sub-region is not a separate entry',
);
assert.deepEqual(
  contractSurfaceNavigationItems([{
    surface: 'activity',
    title: '协作记录',
    role: 'activity',
    contentKind: 'collaboration-panel',
    sourceIdentity: 'collaboration-panel',
    audit: {
      title: '历史审计',
      contentKind: 'audit-timeline',
      sourceIdentity: 'professional-audit-timeline',
      authorization: { capability: 'governance.runtime.audit', state: 'deny' },
    },
  }]).map((item) => item.label),
  ['协作记录'],
  'a declared region with a denied audit authorization still yields exactly one region entry, not an audit entry',
);

const lowerPagePositions = [
  { key: 'basic', top: -900 },
  { key: 'related', top: -40 },
  { key: 'collaboration', top: 520 },
  { key: 'audit', top: 760 },
];
assert.equal(activeSectionKeyAtAnchor(lowerPagePositions, 120), 'related', 'being at the document bottom cannot make an unreached audit target active');
assert.equal(
  activeSectionKeyAtAnchor(lowerPagePositions, 120, { preferredKey: 'audit', visibleBottom: 900 }),
  'audit',
  'a just-activated target that is visible but cannot reach the anchor at scroll end must remain current after release',
);
assert.equal(
  activeSectionKeyAtAnchor(lowerPagePositions, 120, { preferredKey: 'audit', visibleBottom: 700 }),
  'related',
  'a just-activated target outside the visible scroll owner must not override anchor tracking',
);
assert.equal(activeSectionKeyAtAnchor(lowerPagePositions, 800), 'audit', 'the audit entry becomes current only after its own target reaches the navigation anchor');
assert.equal(sectionScrollDelta(132, 120), 12, 'a target below the active anchor must be advanced to the same anchor used for selection');
assert.equal(sectionScrollDelta(104, 120), -16, 'a target hidden above the active anchor must be moved below sticky surfaces');
assert.equal(sectionScrollDelta(120.5, 120), 0, 'sub-pixel rendering around the active anchor must not cause scroll churn');

// A press is a promise about one entry.  The automatic follow may slide the
// track while the body scrolls - that is how the current entry stays readable -
// but it must not slide the track while a press is in flight, because the entry
// would leave the finger before the release and the press would be delivered to
// a neighbour or to the track itself.
assert.equal(
  sectionFollowMayMoveTrack({ pressInFlight: true, userTrackPositionHeld: false }),
  false,
  'a press in flight pins the track: the pressed entry must still be under the finger when it is released',
);
assert.equal(
  sectionFollowMayMoveTrack({ pressInFlight: true, userTrackPositionHeld: true }),
  false,
  'a press inside a reader-positioned track stays pinned',
);
assert.equal(
  sectionFollowMayMoveTrack({ pressInFlight: false, userTrackPositionHeld: true }),
  false,
  'a track the reader positioned is not moved by the automatic follow',
);
assert.equal(
  sectionFollowMayMoveTrack({ pressInFlight: false, userTrackPositionHeld: false }),
  true,
  'with no press and no reader position the follow keeps the current entry readable',
);

// --- U-C4 G05: structure-consumption cases --------------------------------
// The retired entry configurations used to project their own section bodies.
// These cases lock the shared mechanism the rebuilt native trees now rely on,
// so a later consumer cannot re-introduce a second structure by accident.

// 1. An empty command container (a header with no rendered child) is not a
//    business section and must not swallow the body that follows it.
const bodyWithEmptyHeader = workspaceSectionNavigationItems([
  node({ nodeId: 'form.header', kind: 'header', title: '', fields: [], children: [] }),
  node({ nodeId: 'body.basic', title: '基本信息', attributes: { 'data-sc-anchor': 'body-basic' } }),
]);
assert.deepEqual(
  bodyWithEmptyHeader.map((item) => [item.label, item.sourceIdentity]),
  [['基本信息', 'body.basic']],
  'an empty header adds no navigation entry and does not replace the business body',
);

// 2. Untitled column wrappers arrange sections; they are never entries and
//    must not swallow the sections they arrange.
const untitledWrapperSections = workspaceSectionNavigationItems([node({
  nodeId: 'sheet.wrapper', title: '', fields: [], children: [
    node({ nodeId: 'wrapper.left', title: '左侧章节', attributes: { 'data-sc-anchor': 'wrapper-left' } }),
    node({ nodeId: 'wrapper.right', title: '右侧章节', attributes: { 'data-sc-anchor': 'wrapper-right' } }),
  ],
})]);
assert.deepEqual(
  untitledWrapperSections.map((item) => [item.label, item.sourceIdentity]),
  [['左侧章节', 'wrapper.left'], ['右侧章节', 'wrapper.right']],
  'an untitled layout wrapper stays out of navigation without hiding the sections it arranges',
);

// 3. A hidden child never becomes an entry, even when it declares an anchor,
//    and it does not remove its visible parent's section.
const hiddenChildSections = workspaceSectionNavigationItems([node({
  nodeId: 'visible.parent', title: '可见章节', attributes: { 'data-sc-anchor': 'visible-parent' },
  children: [
    node({
      nodeId: 'hidden.child', title: '隐藏子章节', visible: false,
      attributes: { 'data-sc-anchor': 'hidden-child' },
    }),
  ],
})]);
assert.deepEqual(
  hiddenChildSections.map((item) => item.sourceIdentity),
  ['visible.parent'],
  'a hidden child keeps its anchor inert without consuming its parent section',
);
assert.deepEqual(
  workspaceSectionNavigationItems([node({
    nodeId: 'empty.parent', title: '空章节', attributes: { 'data-sc-anchor': 'empty-parent' },
    fields: [], children: [
      node({
        nodeId: 'empty.hidden.child', title: '隐藏子章节', visible: false,
        attributes: { 'data-sc-anchor': 'empty-hidden-child' },
      }),
    ],
  })]),
  [],
  'a section whose only remaining content is hidden must not leave a dead navigation target',
);

// 4. Notebook content owns its own navigation: a section anchor inside a page
//    is not promoted into page-level navigation, while the non-empty detail
//    collection inside that page keeps its own relation entry.
const notebookDetailSections = workspaceSectionNavigationItems([node({
  nodeId: 'sheet.notebook', kind: 'notebook', fields: [], children: [node({
    nodeId: 'notebook.page', kind: 'page', title: '责任余额', fields: [], children: [node({
      nodeId: 'notebook.group', title: '嵌套章节', attributes: { 'data-sc-anchor': 'nested-section' },
      fields: [field({
        widgetId: 'lines.deduction', fieldCode: 'deduction_line_ids',
        fieldType: 'one2many', semanticRole: 'relation', label: '扣款单明细',
      })],
    })],
  })],
})]);
assert.deepEqual(
  notebookDetailSections.map((item) => [item.contentKind, item.sourceIdentity]),
  [['relation-collection', 'lines.deduction']],
  'tab-owned sections stay under tab navigation while the non-empty detail keeps one relation entry',
);

// 5. Nested section separators each keep exactly one identity; an inner
//    separator must not duplicate or replace its outer section.
const nestedSectionItems = workspaceSectionNavigationItems([node({
  nodeId: 'outer.section', title: '外层章节', attributes: { 'data-sc-anchor': 'outer' }, fields: [], children: [
    node({ nodeId: 'inner.section', title: '内层章节', attributes: { 'data-sc-anchor': 'inner' } }),
  ],
})]);
assert.deepEqual(
  nestedSectionItems.map((item) => [item.label, item.sourceIdentity]),
  [['外层章节', 'outer.section'], ['内层章节', 'inner.section']],
  'nested section separators must not collapse into one entry or drop the inner section',
);
assert.equal(
  new Set(nestedSectionItems.map((item) => item.key)).size,
  nestedSectionItems.length,
  'nested section keys must stay distinct so reveal targets cannot collide',
);

// 6. The renderer mode switch and section navigation consume one collection,
//    so an out-of-scope anchor cannot activate only one of them.
const sharedBodyTree = [node({
  nodeId: 'sheet.body', title: '', fields: [], children: [
    node({ nodeId: 'body.a', title: '基本信息', attributes: { 'data-sc-anchor': 'body-a' } }),
    node({ nodeId: 'body.b', title: '办理说明', attributes: { 'data-sc-anchor': 'body-b' } }),
    node({ nodeId: 'body.wrapper', title: '', fields: [], children: [
      node({ nodeId: 'body.c', title: '收付款账户', attributes: { 'data-sc-anchor': 'body-c' } }),
    ] }),
    node({ nodeId: 'body.unnamed', title: '仅标题的布局组', fields: [] }),
  ],
})];
const renderedSectionIdentities = authoritativeNativeBusinessSections(sharedBodyTree)
  .map(({ node: section }) => section.nodeId).sort();
const navigatedSectionIdentities = workspaceSectionNavigationItems(sharedBodyTree)
  .filter((item) => item.contentKind === 'semantic-section')
  .map((item) => item.sourceIdentity).sort();
assert.deepEqual(
  navigatedSectionIdentities,
  renderedSectionIdentities,
  'body and navigation must consume the same section identities',
);
assert.deepEqual(
  renderedSectionIdentities,
  ['body.a', 'body.b', 'body.c'],
  'only anchored sections enter the shared collection, in body order',
);

// 7. Designer preview and business preview differ in anchor namespace, not in
//    business section boundary: a governed projection resolves to the
//    designer identity and never adds a second entry beside its native anchor.
const designerSection = node({
  nodeId: 'designer.section', title: '合同依据',
  attributes: { 'data-sc-anchor': 'config-1a2b3c' },
  nativePresentation: {
    sourceAuthority: {
      runtime_carrier: 'form_structure_contract',
      no_business_fact_authority: true,
    },
  },
  semanticSlot: 'configured_form', semanticGroup: 'configured_group_2',
});
assert.deepEqual(
  governedFormStructureSectionNavigationItems([designerSection]).map((item) => [item.key, item.label]),
  [['form-structure:designer.section', '合同依据']],
  'a designed section yields exactly one governed identity although it also carries a native anchor',
);
assert.equal(
  nativeBusinessSectionIdentity(designerSection)!.anchor,
  'config-1a2b3c',
  'the same node keeps its native anchor available for the released tree',
);
assert.deepEqual(
  governedFormStructureSectionNavigationItems([node({
    nodeId: 'released.section', title: '合同依据', attributes: { 'data-sc-anchor': 'claim_source_trace' },
  })]).map((item) => [item.key, item.label]),
  [['claim_source_trace', '合同依据']],
  'once the entry consumes the native authority the business preview keeps the same boundary under the native anchor',
);

console.log('[native_section_navigation_test] PASS authority=7 next_action=3 content_identity=11 active_tracking=11 structure_consumption=7');
