<template>
  <nav
    ref="navRef"
    class="form-section-navigation"
    aria-label="表单章节"
    :aria-describedby="hintId"
    data-form-section-navigation
    data-semantic-component="FormSectionNavigation"
    :data-overflow-before="hasMoreBefore || undefined"
    :data-overflow-after="hasMoreAfter || undefined"
  >
    <span :id="hintId" class="sc-visually-hidden">章节入口可横向滚动，也可使用前后浏览按钮；当前章节会保持选中状态。</span>
    <ScButton
      v-if="trackOverflows"
      class="form-section-navigation__scroll-control"
      type="button"
      variant="ghost"
      size="small"
      appearance="section-tab"
      aria-label="向前浏览表单章节"
      :aria-disabled="!hasMoreBefore"
      @click="scrollTrack(-1)"
    ><ScIcon name="arrow-left" :size="16" /></ScButton>
    <div
      ref="trackRef"
      class="form-section-navigation__track"
      @scroll.passive="onTrackScroll"
      @pointerdown.passive="onTrackPointerDown"
      @wheel.passive="onTrackWheel"
    >
      <ScButton
        v-for="item in items"
        :key="item.key"
        type="button"
        variant="ghost"
        size="small"
        appearance="section-tab"
        :aria-current="activeKey === item.key ? 'location' : undefined"
        :data-section-link="item.key"
        :data-section-target="item.selector"
        :data-section-role="item.role || undefined"
        :data-section-content-kind="item.contentKind || undefined"
        :data-section-source-type="item.sourceType || undefined"
        :data-section-source-identity="item.sourceIdentity || undefined"
        @click="activate(item)"
      >{{ item.label }}</ScButton>
    </div>
    <ScButton
      v-if="trackOverflows"
      class="form-section-navigation__scroll-control"
      type="button"
      variant="ghost"
      size="small"
      appearance="section-tab"
      aria-label="向后浏览表单章节"
      :aria-disabled="!hasMoreAfter"
      @click="scrollTrack(1)"
    ><ScIcon name="arrow-right" :size="16" /></ScButton>
  </nav>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import ScButton from '../../components/design-system/ScButton.vue';
import ScIcon from '../../components/design-system/ScIcon.vue';
import {
  activeSectionKeyAtAnchor,
  sectionFollowMayMoveTrack,
  sectionRevealTargetsContain,
  sectionScrollDelta,
} from './nativeSectionNavigation';

type SectionNavigationItem = {
  key: string;
  label: string;
  selector: string;
  role?: string;
  contentKind?: string;
  sourceType?: string;
  sourceIdentity?: string;
};

const props = defineProps<{ items: SectionNavigationItem[]; rootSelector: string }>();
const navRef = ref<HTMLElement | null>(null);
const trackRef = ref<HTMLElement | null>(null);
const activeKey = ref('');
const trackOverflows = ref(false);
const hasMoreBefore = ref(false);
const hasMoreAfter = ref(false);
const hintId = `form-section-navigation-${useId()}`;
let scrollOwner: HTMLElement | Window | null = null;
let resizeObserver: ResizeObserver | null = null;
let activeFrame = 0;
let bindingPending = false;
let overflowPending = false;
let activationReleaseTimer = 0;
let activatedKey = '';
let activationGeneration = 0;
// A horizontal track position is owned by the reader once they move it: the
// automatic follow that runs on every body scroll may highlight another entry
// but must not slide the track, because an entry that moves between the moment
// it is read and the moment it is pressed is not a pressable entry any more.
let trackGestureStartLeft: number | null = null;
let horizontalWheelUntil = 0;
let userTrackPositionHeld = false;
// A press is a promise about one entry: the entry that was pressed must still be
// the entry that is released.  The automatic follow exists to keep the highlight
// readable, so it is suspended for the whole press; otherwise a section change
// caused by the body scroll slides the pressed entry out from under the finger
// and the press is delivered to a neighbour or dropped on the track.
let pressInFlight = false;
const TRACK_HORIZONTAL_WHEEL_GRACE_MS = 250;

function rootElement() {
  return navRef.value?.closest<HTMLElement>(props.rootSelector) || null;
}

function targetFor(item: SectionNavigationItem, root = rootElement()) {
  const matches = [...(root?.querySelectorAll<HTMLElement>(item.selector) || [])];
  return matches.find((candidate) => !matches.some((other) => other !== candidate && candidate.contains(other))) || matches[0] || null;
}

function visibleTarget(item: SectionNavigationItem, root = rootElement()) {
  const target = targetFor(item, root);
  return target && target.getClientRects().length ? target : null;
}

function updateOverflow() {
  const track = trackRef.value;
  if (!track) return;
  const { scrollWidth, clientWidth, scrollLeft } = track;
  trackOverflows.value = scrollWidth > clientWidth + 2;
  hasMoreBefore.value = scrollLeft > 2;
  hasMoreAfter.value = scrollLeft + clientWidth < scrollWidth - 2;
}

function holdUserTrackPosition() {
  userTrackPositionHeld = true;
}

function releaseUserTrackPosition() {
  userTrackPositionHeld = false;
  pressInFlight = false;
  trackGestureStartLeft = null;
  horizontalWheelUntil = 0;
}

function onTrackPointerDown() {
  const track = trackRef.value;
  if (!track || !trackOverflows.value) return;
  pressInFlight = true;
  trackGestureStartLeft = Math.round(track.scrollLeft);
}

function onTrackPointerUp() {
  pressInFlight = false;
  trackGestureStartLeft = null;
}

function onTrackWheel(event: WheelEvent) {
  if (Math.abs(event.deltaX) <= Math.abs(event.deltaY)) return;
  horizontalWheelUntil = performance.now() + TRACK_HORIZONTAL_WHEEL_GRACE_MS;
}

function onTrackScroll() {
  const track = trackRef.value;
  if (!track) return;
  const left = Math.round(track.scrollLeft);
  const dragMovedTrack = trackGestureStartLeft !== null && left !== trackGestureStartLeft;
  const wheelMovedTrack = horizontalWheelUntil > 0 && performance.now() < horizontalWheelUntil;
  if (dragMovedTrack || wheelMovedTrack) holdUserTrackPosition();
  updateOverflow();
}

function scrollTrack(direction: -1 | 1) {
  const track = trackRef.value;
  if (!track) return;
  if (direction === -1 && !hasMoreBefore.value) return;
  if (direction === 1 && !hasMoreAfter.value) return;
  const distance = Math.max(160, Math.round(track.clientWidth * 0.6));
  holdUserTrackPosition();
  track.scrollBy({ left: direction * distance, behavior: 'auto' });
  updateOverflow();
}

function centerActiveLink() {
  const track = trackRef.value;
  if (!track) return;
  const active = [...track.querySelectorAll<HTMLElement>('[data-section-link]')]
    .find((item) => item.dataset.sectionLink === activeKey.value);
  if (!active) return;
  const left = Math.max(0, active.offsetLeft - (track.clientWidth - active.offsetWidth) / 2);
  track.scrollTo({ left, behavior: 'auto' });
  updateOverflow();
}

function sectionAnchor() {
  const navBottom = navRef.value?.getBoundingClientRect().bottom || 0;
  const headerBottom = document.querySelector<HTMLElement>('.template-page-header')?.getBoundingClientRect().bottom || 0;
  const ownerTop = scrollOwner instanceof HTMLElement ? scrollOwner.getBoundingClientRect().top : 0;
  return Math.max(navBottom, headerBottom, ownerTop) + 12;
}

function applyActiveSection(preferredKey = '', initializing = false) {
  const root = rootElement();
  const visible = props.items.map((item) => ({ item, target: visibleTarget(item, root) })).filter((entry) => entry.target);
  if (initializing) activeKey.value = visible[0]?.item.key || '';
  if (!visible.length) return;
  const anchor = sectionAnchor();
  const nextActiveKey = activeSectionKeyAtAnchor(
    visible.map((entry) => ({ key: entry.item.key, top: entry.target?.getBoundingClientRect().top || 0 })),
    anchor,
    preferredKey ? {
      preferredKey,
      visibleBottom: scrollOwner instanceof HTMLElement ? scrollOwner.getBoundingClientRect().bottom : window.innerHeight,
    } : undefined,
  );
  if (activeKey.value !== nextActiveKey) {
    activeKey.value = nextActiveKey;
    if (sectionFollowMayMoveTrack({ pressInFlight, userTrackPositionHeld })) centerActiveLink();
  }
}

function updateActiveSection() {
  activeFrame = 0;
  const initializing = bindingPending;
  if (initializing) {
    bindingPending = false;
    const owner = resolveScrollOwner();
    if (owner !== scrollOwner) {
      scrollOwner?.removeEventListener('scroll', queueActiveSection);
      scrollOwner = owner;
      scrollOwner.addEventListener('scroll', queueActiveSection, { passive: true });
    }
  }
  if (overflowPending) {
    overflowPending = false;
    updateOverflow();
  }
  if (initializing || !activatedKey) applyActiveSection('', initializing);
}

function queueActiveSection() {
  if (activatedKey && !bindingPending && !overflowPending) return;
  if (activeFrame) return;
  activeFrame = window.requestAnimationFrame(updateActiveSection);
}

function resolveScrollOwner(): HTMLElement | Window {
  let candidate = navRef.value?.parentElement || null;
  while (candidate) {
    const overflowY = window.getComputedStyle(candidate).overflowY;
    if (/(auto|scroll|overlay)/.test(overflowY) && candidate.scrollHeight > candidate.clientHeight + 1) {
      return candidate;
    }
    candidate = candidate.parentElement;
  }
  return window;
}

function nextPaint() {
  return new Promise<void>((resolve) => {
    window.requestAnimationFrame(() => window.requestAnimationFrame(() => resolve()));
  });
}

function revealControl(item: SectionNavigationItem) {
  const controls = [...(rootElement()?.querySelectorAll<HTMLElement>('[data-section-reveal-targets]') || [])];
  return controls.find((control) => (
    control.getClientRects().length > 0
    && !control.classList.contains('native-tab--active')
    && sectionRevealTargetsContain(control.dataset.sectionRevealTargets, item.key)
  )) || null;
}

async function revealTarget(item: SectionNavigationItem, generation: number) {
  const visited = new Set<HTMLElement>();
  while (generation === activationGeneration) {
    const target = visibleTarget(item);
    if (target && target.dataset.collapsed !== 'true') return target;
    const control = revealControl(item);
    if (!control || visited.has(control)) return target;
    visited.add(control);
    control.click();
    await nextTick();
    await nextPaint();
  }
  return null;
}

async function activate(item: SectionNavigationItem) {
  releaseUserTrackPosition();
  const generation = ++activationGeneration;
  const target = await revealTarget(item, generation);
  if (!target || generation !== activationGeneration) return;
  activatedKey = item.key;
  navRef.value?.setAttribute('data-section-activation-pending', item.key);
  if (activationReleaseTimer) window.clearTimeout(activationReleaseTimer);
  activeKey.value = item.key;
  target.setAttribute('tabindex', '-1');
  target.focus({ preventScroll: true });
  target.scrollIntoView({ behavior: 'auto', block: 'start' });
  const correction = sectionScrollDelta(target.getBoundingClientRect().top, sectionAnchor());
  if (correction !== 0) {
    if (scrollOwner instanceof HTMLElement) scrollOwner.scrollBy({ top: correction, behavior: 'auto' });
    else window.scrollBy({ top: correction, behavior: 'auto' });
  }
  centerActiveLink();
  activationReleaseTimer = window.setTimeout(() => {
    const releasedKey = activatedKey;
    activatedKey = '';
    activationReleaseTimer = 0;
    applyActiveSection(releasedKey);
    navRef.value?.removeAttribute('data-section-activation-pending');
  }, 350);
}

function bindNavigation() {
  activationGeneration += 1;
  releaseUserTrackPosition();
  bindingPending = true;
  overflowPending = true;
  queueActiveSection();
}

onMounted(() => {
  window.addEventListener('pointerup', onTrackPointerUp, true);
  window.addEventListener('pointercancel', onTrackPointerUp, true);
  resizeObserver = new ResizeObserver(() => {
    overflowPending = true;
    queueActiveSection();
  });
  if (trackRef.value) resizeObserver.observe(trackRef.value);
  bindNavigation();
});
watch(() => props.items.map((item) => `${item.key}:${item.selector}`).join('|'), bindNavigation);
onBeforeUnmount(() => {
  activationGeneration += 1;
  window.removeEventListener('pointerup', onTrackPointerUp, true);
  window.removeEventListener('pointercancel', onTrackPointerUp, true);
  if (scrollOwner) scrollOwner.removeEventListener('scroll', queueActiveSection);
  if (activeFrame) window.cancelAnimationFrame(activeFrame);
  if (activationReleaseTimer) window.clearTimeout(activationReleaseTimer);
  resizeObserver?.disconnect();
});
</script>

<style scoped>
.form-section-navigation {
  position: sticky;
  z-index: var(--sc-component-sticky-header-z-index);
  top: var(--sc-form-command-bar-height, 72px);
  width: 100%;
  max-width: 100%;
  min-width: 0;
  display: flex;
  align-items: stretch;
  box-sizing: border-box;
  border-bottom: 1px solid var(--sc-app-border);
  background: var(--sc-app-panel);
  isolation: isolate;
}
.form-section-navigation__track {
  display: flex;
  flex: 1 1 auto;
  gap: var(--sc-space-2xs);
  width: auto;
  max-width: 100%;
  min-width: 0;
  box-sizing: border-box;
  padding: var(--sc-space-2xs) 0;
  overflow-x: auto;
  scrollbar-width: thin;
}
.form-section-navigation__track :deep(.sc-btn) { flex: 0 0 auto; }
.form-section-navigation :deep(.form-section-navigation__scroll-control) {
  align-self: center;
  flex: 0 0 calc(var(--sc-component-button-section-tab-height) * 1px);
  width: calc(var(--sc-component-button-section-tab-height) * 1px);
  min-width: calc(var(--sc-component-button-section-tab-height) * 1px);
  margin: var(--sc-space-2xs) 0;
  padding-inline: var(--sc-space-2xs);
}
.form-section-navigation :deep(.form-section-navigation__scroll-control[aria-disabled='true']) {
  cursor: default;
  opacity: 0.45;
}
@media (max-width: 560px) {
  .form-section-navigation :deep(.form-section-navigation__scroll-control) {
    flex-basis: var(--sc-touch-target-min);
    width: var(--sc-touch-target-min);
    min-width: var(--sc-touch-target-min);
    min-height: var(--sc-touch-target-min);
  }
}
</style>
