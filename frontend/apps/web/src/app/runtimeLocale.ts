import { computed, inject, provide, type ComputedRef } from 'vue';
import { runtimeIntlLocale } from '../utils/localizedDisplay';

const RUNTIME_LOCALE = Symbol('runtime-locale');

export function provideRuntimeLocale(source: () => unknown): void {
  provide(RUNTIME_LOCALE, computed(() => runtimeIntlLocale(source())));
}

export function useRuntimeLocale(): ComputedRef<string> {
  return inject(RUNTIME_LOCALE, computed(() => runtimeIntlLocale()));
}
