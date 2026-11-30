<template>
  <section
    class="calendar-page"
    data-calendar-surface="native"
    :data-state="loading ? 'loading' : !model.ok ? 'error' : model.events.length ? 'ready' : 'empty'"
  >
    <slot name="toolbar" />
    <header class="calendar-page__header">
      <div>
        <p class="calendar-page__eyebrow">{{ labels.eyebrow }}</p>
        <h2>{{ monthLabel }}</h2>
      </div>
      <div class="calendar-page__controls">
        <ScButton type="button" variant="ghost" size="small" @click="moveMonth(-1)">{{ labels.previous }}</ScButton>
        <ScButton type="button" variant="secondary" size="small" @click="showCurrentMonth">{{ labels.today }}</ScButton>
        <ScButton type="button" variant="ghost" size="small" @click="moveMonth(1)">{{ labels.next }}</ScButton>
      </div>
    </header>
    <ScLoading v-if="loading" :label="labels.loading" />
    <ScErrorState
      v-else-if="!model.ok"
      :title="labels.unavailable"
      :description="model.reasonCode"
    />
    <template v-else>
      <div class="calendar-page__weekdays">
        <span v-for="weekday in weekdays" :key="weekday">{{ weekday }}</span>
      </div>
      <div class="calendar-page__grid">
        <article
          v-for="cell in monthCells"
          :key="cell.key"
          class="calendar-page__day"
          :class="{ 'is-outside': !cell.inMonth, 'is-today': cell.isToday }"
          :data-calendar-date="cell.key"
        >
          <header>{{ cell.day }}</header>
          <ScButton
            v-for="event in cell.events"
            :key="event.key"
            type="button"
            variant="ghost"
            appearance="calendar-event"
            :data-color-index="colorIndex(event.colorValue)"
            :title="event.title"
            @click="$emit('open-record', event.record)"
          >
            <span class="calendar-event-time">{{ eventTime(event) }}</span>
            <strong>{{ event.title }}</strong>
          </ScButton>
        </article>
      </div>
      <p v-if="model.invalidDateCount" class="calendar-page__notice">
        {{ labels.invalidDates }} {{ model.invalidDateCount }}
      </p>
      <ScEmptyState
        v-if="!model.events.length"
        :title="labels.emptyTitle"
        :description="labels.emptyHint"
      />
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { CalendarSurfaceEvent, CalendarSurfaceModel } from '../app/contracts/actionViewCalendarContract';
import ScButton from '../components/design-system/ScButton.vue';
import ScEmptyState from '../components/design-system/ScEmptyState.vue';
import ScErrorState from '../components/design-system/ScErrorState.vue';
import ScLoading from '../components/design-system/ScLoading.vue';

type Dict = Record<string, unknown>;
type CalendarLabels = {
  eyebrow: string;
  previous: string;
  today: string;
  next: string;
  loading: string;
  unavailable: string;
  emptyTitle: string;
  emptyHint: string;
  invalidDates: string;
};

const props = defineProps<{ title: string; loading: boolean; model: CalendarSurfaceModel; labels: CalendarLabels }>();
defineEmits<{ 'open-record': [record: Dict] }>();

const visibleMonth = ref(startMonth(props.model.events[0]?.start, new Date()));
watch(() => props.model.events, (events) => {
  if (!events.length) return;
  const current = visibleMonth.value;
  if (!events.some((event) => event.start.getFullYear() === current.getFullYear()
    && event.start.getMonth() === current.getMonth())) {
    visibleMonth.value = startMonth(events[0]?.start, current);
  }
}, { immediate: true });

const weekdays = ['一', '二', '三', '四', '五', '六', '日'];
const monthLabel = computed(() => `${visibleMonth.value.getFullYear()} 年 ${visibleMonth.value.getMonth() + 1} 月`);
const monthCells = computed(() => {
  const year = visibleMonth.value.getFullYear();
  const month = visibleMonth.value.getMonth();
  const first = new Date(year, month, 1);
  const mondayOffset = (first.getDay() + 6) % 7;
  const start = new Date(year, month, 1 - mondayOffset);
  const eventsByDay = new Map<string, CalendarSurfaceEvent[]>();
  props.model.events.forEach((event) => {
    const cursor = new Date(event.start.getFullYear(), event.start.getMonth(), event.start.getDate());
    const end = new Date(event.end.getFullYear(), event.end.getMonth(), event.end.getDate());
    while (cursor.getTime() <= end.getTime()) {
      const key = dateKey(cursor);
      eventsByDay.set(key, [...(eventsByDay.get(key) || []), event]);
      cursor.setDate(cursor.getDate() + 1);
    }
  });
  const today = dateKey(new Date());
  return Array.from({ length: 42 }, (_unused, index) => {
    const date = new Date(start.getFullYear(), start.getMonth(), start.getDate() + index);
    const key = dateKey(date);
    return {
      key,
      day: date.getDate(),
      inMonth: date.getMonth() === month,
      isToday: key === today,
      events: eventsByDay.get(key) || [],
    };
  });
});

function startMonth(value: Date | undefined, fallback: Date): Date {
  const date = value || fallback;
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

function dateKey(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function moveMonth(offset: number): void {
  visibleMonth.value = new Date(
    visibleMonth.value.getFullYear(),
    visibleMonth.value.getMonth() + offset,
    1,
  );
}

function showCurrentMonth(): void {
  visibleMonth.value = startMonth(undefined, new Date());
}

function eventTime(event: CalendarSurfaceEvent): string {
  const hasTime = event.start.getHours() || event.start.getMinutes();
  if (!hasTime) return '';
  return `${String(event.start.getHours()).padStart(2, '0')}:${String(event.start.getMinutes()).padStart(2, '0')}`;
}

function colorIndex(value: string): number {
  let hash = 0;
  for (const char of value || '0') hash = (hash * 31 + char.charCodeAt(0)) % 8;
  return hash;
}
</script>

<style scoped>
.calendar-page {
  display: grid;
  gap: 16px;
}
.calendar-page__header { display: flex; align-items: end; justify-content: space-between; gap: 16px; }
.calendar-page__eyebrow { margin: 0 0 4px; color: var(--sc-text-link); font-size: 12px; font-weight: 700; letter-spacing: .1em; }
.calendar-page__controls { display: flex; gap: 6px; }
.calendar-page__weekdays, .calendar-page__grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); }
.calendar-page__weekdays span { padding: 8px; color: var(--sc-app-text-secondary); font-size: 12px; text-align: center; }
.calendar-page__grid { overflow: hidden; border: 1px solid var(--sc-app-border); border-radius: 14px; background: var(--sc-app-panel); }
.calendar-page__day { min-height: 138px; padding: 8px; border-right: 1px solid var(--sc-app-border); border-bottom: 1px solid var(--sc-app-border); }
.calendar-page__day:nth-child(7n) { border-right: 0; }
.calendar-page__day.is-outside { background: var(--sc-app-muted-bg); color: var(--sc-app-text-secondary); }
.calendar-page__day.is-today > header { display: inline-grid; width: 26px; height: 26px; place-items: center; border-radius: 50%; background: var(--sc-brand-primary); color: var(--sc-semantic-text-on-interactive); }
.calendar-page__notice { margin: 0; color: var(--sc-app-text-secondary); font-size: 12px; }
@media (max-width: 760px) {
  .calendar-page__header { align-items: start; flex-direction: column; }
  .calendar-page__grid { min-width: 760px; }
  .calendar-page { overflow-x: auto; }
}
</style>
