import type { FieldDescriptor } from '@sc/schema';
import {
  buildFormSectionFieldSchemas,
  resolveTemplateInputValue,
  type FormSectionMapperFieldNode,
} from './formSection.mapper';
import type { FormSectionFieldSchema, TemplateSelectOption } from './formSection.types';

export type CreateFormSectionFieldSchemaBuilderContext = {
  resolveFieldType: (descriptor?: FieldDescriptor) => string;
  resolveRequired: (field: FormSectionMapperFieldNode) => boolean;
  resolveSpan: (field: FormSectionMapperFieldNode) => number | undefined;
  resolveRawValue: (fieldName: string) => unknown;
  resolveMany2oneValue: (fieldName: string) => string;
  normalizeDateInputValue: (value: unknown) => string;
  normalizeDatetimeInputValue: (value: unknown) => string;
  resolveTextInputValue: (fieldName: string) => string;
  resolveInputPlaceholder: (fieldLabel: string) => string;
  resolveHelpText?: (field: FormSectionMapperFieldNode) => string;
  resolveErrorText?: (field: FormSectionMapperFieldNode) => string;
  resolveSelectionOptions: (descriptor?: FieldDescriptor) => TemplateSelectOption[];
  resolveRelationOptions: (fieldName: string, occurrenceKey?: string) => TemplateSelectOption[];
  resolveOne2manyPageSize: (fieldName: string, descriptor?: FieldDescriptor) => unknown;
  resolveRelationCreateMode: (fieldName: string, descriptor?: FieldDescriptor, occurrenceKey?: string) => 'none' | 'quick' | 'page' | 'dialog';
  resolveRelationInlineCreate: (fieldName: string, descriptor?: FieldDescriptor, occurrenceKey?: string) => ReturnType<typeof buildFormSectionFieldSchemas>[number]['relationInlineCreate'];
  resolveRelationTextValue: (fieldName: string) => string;
  resolveRelationQueryKeyword: (fieldName: string, occurrenceKey?: string) => string;
  resolveCanOpenRelationRecord: (fieldName: string, descriptor?: FieldDescriptor) => boolean;
  resolveRelationRecordOpenLabel: (fieldName: string, descriptor?: FieldDescriptor) => string;
  resolveRelationSearchLabel: (fieldName: string, descriptor?: FieldDescriptor) => string;
  resolveRelationCreateLabel: (fieldName: string, descriptor?: FieldDescriptor) => string;
  resolveRelationInlineCreateLabel: (fieldName: string, descriptor?: FieldDescriptor, keyword?: string) => string;
  many2oneCreateToken?: string;
  many2oneSearchToken?: string;
  many2oneOpenToken?: string;
};

export function createFormSectionFieldSchemaBuilder(context: CreateFormSectionFieldSchemaBuilderContext) {
  return (fields: FormSectionMapperFieldNode[]) => buildFormSectionFieldSchemas(fields, {
    resolveFieldType: context.resolveFieldType,
    resolveRequired: context.resolveRequired,
    resolveSpan: context.resolveSpan,
    resolveRawValue: context.resolveRawValue,
    resolveInputValue: (fieldName, type) => resolveTemplateInputValue({
      fieldName,
      fieldType: type,
      rawValue: context.resolveRawValue(fieldName),
      resolveMany2oneValue: context.resolveMany2oneValue,
      normalizeDateInputValue: context.normalizeDateInputValue,
      normalizeDatetimeInputValue: context.normalizeDatetimeInputValue,
      resolveTextInputValue: context.resolveTextInputValue,
    }),
    resolveInputPlaceholder: context.resolveInputPlaceholder,
    resolveHelpText: context.resolveHelpText,
    resolveErrorText: context.resolveErrorText,
    resolveSelectionOptions: context.resolveSelectionOptions,
    resolveRelationOptions: context.resolveRelationOptions,
    resolveOne2manyPageSize: context.resolveOne2manyPageSize,
    resolveRelationCreateMode: context.resolveRelationCreateMode,
    resolveRelationInlineCreate: context.resolveRelationInlineCreate,
    resolveRelationTextValue: context.resolveRelationTextValue,
    resolveRelationQueryKeyword: context.resolveRelationQueryKeyword,
    resolveCanOpenRelationRecord: context.resolveCanOpenRelationRecord,
    resolveRelationRecordOpenLabel: context.resolveRelationRecordOpenLabel,
    resolveRelationSearchLabel: context.resolveRelationSearchLabel,
    resolveRelationCreateLabel: context.resolveRelationCreateLabel,
    resolveRelationInlineCreateLabel: context.resolveRelationInlineCreateLabel,
    many2oneCreateToken: context.many2oneCreateToken,
    many2oneSearchToken: context.many2oneSearchToken,
    many2oneOpenToken: context.many2oneOpenToken,
  });
}

export function decorateFormFavoriteField(schemas: readonly FormSectionFieldSchema[]): FormSectionFieldSchema[] {
  const favorite = schemas.find((field) => field.widget === 'boolean_favorite');
  if (!favorite || schemas.length === 1) return [...schemas];

  const fields = schemas.filter((field) => field !== favorite);
  const target = fields.find((field) => field.name === 'name')
    || fields.find((field) => ['char', 'text'].includes(field.type))
    || fields[0];
  const value = favorite.inputValue ?? favorite.value;
  const normalized = String(value ?? '').trim().toLowerCase();
  return fields.map((field) => field === target ? {
    ...field,
    favoriteToggle: {
      occurrenceKey: favorite.key,
      name: favorite.name,
      label: favorite.label || favorite.name,
      active: normalized === '1' || normalized === 'true',
      readonly: favorite.readonly,
      descriptor: favorite.descriptor,
    },
  } : field);
}
