<template>
  <view class="page">
    <view class="header">
      <view>
        <view class="kicker">我的工作</view>
        <view class="title">{{ userName || login || '已登录用户' }}</view>
        <view class="subtitle">{{ companyName || dbName || '智能工程项目管理系统' }}</view>
      </view>
      <button class="logout" :disabled="loggingOut" @click="logout">{{ loggingOut ? '退出中' : '退出' }}</button>
    </view>

    <view v-if="!loggingOut" class="status">
      <view class="status__item">
        <text class="status__label">服务地址</text>
        <text class="status__value">{{ baseUrl || '-' }}</text>
      </view>
      <view class="status__item">
        <text class="status__label">数据库</text>
        <text class="status__value">{{ dbName || '-' }}</text>
      </view>
      <view class="status__item">
        <text class="status__label">登录账号</text>
        <text class="status__value">{{ login || '-' }}</text>
      </view>
    </view>

    <view v-if="!loggingOut" class="section">
      <view class="section__title">可用入口</view>
      <button
        v-for="app in apps"
        :key="app.id"
        class="app-tab"
        :class="{ 'app-tab--active': app.id === activeAppId }"
        @click="selectApp(app.id)"
      >
        {{ app.label }}
      </button>
      <button
        v-for="entry in navEntries"
        :key="entry.key"
        class="entry"
        @click="openNavEntry(entry)"
      >
        {{ entry.label }}
      </button>
      <view v-if="navigationLoading && !navEntries.length" class="empty" role="status">正在加载入口…</view>
      <view v-else-if="navigationFailure" class="empty" role="alert">
        <text>{{ navigationFailure.message }}</text>
        <button v-if="navigationFailure.expired" class="entry" @click="recoverWorkspaceSession">重新登录</button>
        <button v-else-if="navigationFailure.retry" class="entry" @click="retryWorkspaceNavigation">重试</button>
      </view>
      <view v-else-if="!navEntries.length" class="empty">当前契约未返回移动端可用入口</view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onHide, onShow, onUnload } from '@dcloudio/uni-app';
import { ref } from 'vue';
import { MOBILE_CLIENT_TYPE, readMobileIntentSession, rememberMobileSessionTimeZone, sameMobileIntentSession, type MobileIntentSession } from '../../runtime/intentSession';
import {
  isMobileIntentSessionFailure, mobileIntentTransportFailure, normalizeMobileIntentError, readMobileIntentResponse, shouldRetryMobileIntentError,
} from '../contract/intentFailure';

const baseUrl = ref('');
const dbName = ref('');
const login = ref('');
const userName = ref('');
const companyName = ref('');
const apps = ref<AppEntry[]>([]);
const activeAppId = ref('');
const navEntries = ref<NavEntry[]>([]);
const navigationLoading = ref(false);
const navigationFailure = ref<{ message: string; expired: boolean; retry?: (session: MobileIntentSession) => void } | null>(null);
const loggingOut = ref(false);
let pageActive = false;
let navigationGeneration = 0;
let workspaceSession: MobileIntentSession | null = null;

interface AppEntry {
  id: string;
  key: string;
  label: string;
}

interface NavEntry {
  key: string;
  label: string;
  appId: string;
  featureKey: string;
  sceneKey: string;
}

interface ShellContract {
  apps: AppEntry[];
  activeAppId: string;
  navigation: Record<string, unknown>;
  defaultEntry: NavEntry | null;
}

function readStorage(key: string): string {
  try {
    return String(uni.getStorageSync(key) || '').trim();
  } catch {
    return '';
  }
}

function asDict(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asText(value: unknown, fallback = ''): string {
  const text = String(value || '').trim();
  return text || fallback;
}

function requestIntent(session: MobileIntentSession, payload: Record<string, unknown>): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    uni.request({
      url: session.endpoint,
      method: 'POST',
      data: payload,
      timeout: 15000,
      header: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${session.token}`,
        'X-SC-Client-Type': MOBILE_CLIENT_TYPE,
      },
      success: (response) => {
        try {
          resolve(readMobileIntentResponse(Number(response.statusCode || 0), response.data, response.header));
        } catch (error) {
          reject(error);
        }
      },
      fail: () => reject(mobileIntentTransportFailure()),
    });
  });
}

function collectNavEntries(data: Record<string, unknown>, fallbackAppId: string): NavEntry[] {
  const entries: NavEntry[] = [];
  function walk(rows: unknown[]) {
    rows.forEach((item) => {
      const row = asDict(item);
      const meta = asDict(row.meta);
      const open = asDict(meta.open);
      const appId = asText(meta.app, fallbackAppId);
      const featureKey = asText(meta.feature);
      const sceneKey = asText(open.scene_key || meta.scene_key || row.scene_key);
      const children = asList(row.children);
      if ((sceneKey || featureKey) && children.length === 0) {
        entries.push({
          key: asText(row.key, sceneKey || featureKey),
          label: asText(row.label || row.title, sceneKey || featureKey),
          appId,
          featureKey,
          sceneKey,
        });
      }
      walk(children);
    });
  }
  walk(asList(data.sections));
  return entries;
}

function collectApps(data: Record<string, unknown>): AppEntry[] {
  return asList(data.apps)
    .map((item) => {
      const row = asDict(item);
      const meta = asDict(row.meta);
      const id = asText(row.id || meta.app_id || row.app_id || row.key).replace(/^app:/, '');
      return {
        id,
        key: asText(row.key, id),
        label: asText(row.label || row.title, id || '应用'),
      };
    })
    .filter((item) => item.id);
}

function collectShell(data: Record<string, unknown>): ShellContract {
  const defaultEntryRaw = asDict(data.defaultEntry);
  const defaultEntry = asText(defaultEntryRaw.key)
    ? {
        key: asText(defaultEntryRaw.key),
        label: asText(defaultEntryRaw.label, asText(defaultEntryRaw.key)),
        appId: asText(defaultEntryRaw.appId),
        featureKey: asText(defaultEntryRaw.featureKey),
        sceneKey: asText(defaultEntryRaw.sceneKey),
      }
    : null;
  return {
    apps: collectApps(data),
    activeAppId: asText(data.activeAppId),
    navigation: asDict(data.navigation),
    defaultEntry,
  };
}

function ownsNavigation(generation: number, session: MobileIntentSession): boolean {
  return pageActive && generation === navigationGeneration
    && sameMobileIntentSession(session, readMobileIntentSession(readStorage));
}

function beginNavigation(): number {
  navigationFailure.value = null;
  navigationLoading.value = true;
  return ++navigationGeneration;
}

function finishNavigation(generation: number, session: MobileIntentSession) {
  if (!pageActive || generation !== navigationGeneration) return;
  if (ownsNavigation(generation, session)) navigationLoading.value = false;
  else loadSession();
}

function showNavigationFailure(error: unknown, retry: (session: MobileIntentSession) => void) {
  const expired = isMobileIntentSessionFailure(error);
  if (expired) {
    apps.value = [];
    navEntries.value = [];
  }
  navigationFailure.value = {
    message: normalizeMobileIntentError(error, '入口读取失败'),
    expired,
    ...(shouldRetryMobileIntentError(error) ? { retry } : {}),
  };
}

function currentWorkspaceSession(): MobileIntentSession | null {
  if (!pageActive) return null;
  if (sameMobileIntentSession(workspaceSession, readMobileIntentSession(readStorage))) return workspaceSession;
  loadSession();
  return null;
}

function retryWorkspaceNavigation() {
  const session = currentWorkspaceSession();
  if (session) navigationFailure.value?.retry?.(session);
}

async function loadAppsAndNav(session: MobileIntentSession) {
  const generation = beginNavigation();
  try {
    const response = await requestIntent(session, {
      intent: 'terminal.shell.v2',
      params: {
        client_type: MOBILE_CLIENT_TYPE,
        delivery_profile: 'mobile_compact',
        max_items: 8,
        max_depth: 2,
      },
    });
    if (!ownsNavigation(generation, session)) return;
    const shell = collectShell(asDict(response.data));
    apps.value = shell.apps;
    activeAppId.value = shell.activeAppId || shell.apps[0]?.id || 'workspace';
    const entries = collectNavEntries(shell.navigation, activeAppId.value);
    navEntries.value = entries.length ? entries : (shell.defaultEntry ? [shell.defaultEntry] : []);
  } catch (error) {
    if (ownsNavigation(generation, session)) showNavigationFailure(error, nextSession => { void loadAppsAndNav(nextSession); });
  } finally {
    finishNavigation(generation, session);
  }
}

async function loadMobileNav(session: MobileIntentSession, appId: string) {
  const generation = beginNavigation();
  try {
    const response = await requestIntent(session, {
      intent: 'app.nav',
      params: {
        app: appId,
        client_type: MOBILE_CLIENT_TYPE,
        delivery_profile: 'mobile_compact',
        max_items: 8,
        max_depth: 2,
      },
    });
    if (ownsNavigation(generation, session)) navEntries.value = collectNavEntries(asDict(response.data), appId);
  } catch (error) {
    if (ownsNavigation(generation, session)) showNavigationFailure(error, nextSession => { void loadMobileNav(nextSession, appId); });
  } finally {
    finishNavigation(generation, session);
  }
}

function selectApp(appId: string) {
  const session = currentWorkspaceSession();
  if (!session || !appId || appId === activeAppId.value) return;
  activeAppId.value = appId;
  navEntries.value = [];
  void loadMobileNav(session, appId);
}

function loadSession() {
  const session = readMobileIntentSession(readStorage);
  ++navigationGeneration;
  navigationLoading.value = false;
  navigationFailure.value = null;
  workspaceSession = session;
  apps.value = [];
  activeAppId.value = '';
  navEntries.value = [];
  baseUrl.value = session?.baseUrl || '';
  dbName.value = session?.dbName || '';
  login.value = session ? readStorage('sc_mobile_login') : '';
  userName.value = session ? readStorage('sc_mobile_user_name') : '';
  companyName.value = session ? readStorage('sc_mobile_company_name') : '';
  if (!session) {
    uni.reLaunch({ url: '/pages/login/index' });
    return;
  }
  void loadAppsAndNav(session);
}

async function openNavEntry(entry: NavEntry) {
  const session = currentWorkspaceSession();
  if (!session || !navEntries.value.includes(entry)) return;
  const appId = entry.appId || activeAppId.value;
  const generation = beginNavigation();
  try {
    const response = await requestIntent(session, {
      intent: 'app.open',
      params: {
        app: appId,
        ...(entry.featureKey ? { feature: entry.featureKey } : entry.sceneKey ? { scene_key: entry.sceneKey } : {}),
        client_type: MOBILE_CLIENT_TYPE,
        delivery_profile: 'mobile_compact',
      },
    });
    if (!ownsNavigation(generation, session)) return;
    const data = asDict(response.data);
    const subject = asText(data.subject);
    const menuId = asText(data.menu_id || (subject === 'menu' ? data.id : ''));
    const actionId = asText(data.action_id || (subject === 'action' ? data.id : ''));
    const sceneKey = asText(data.scene_key);
    if (!sceneKey && !actionId && !menuId) {
      uni.showToast({ title: '入口未发布可打开的页面目标', icon: 'none' });
      return;
    }
    const query = Object.entries({
      scene_key: sceneKey, action_id: actionId, menu_id: menuId,
      view_type: asText(data.view_type || data.viewType),
    }).filter(([, value]) => value).map(([key, value]) => `${key}=${encodeURIComponent(value)}`);
    uni.navigateTo({ url: `/pages/contract/index?${query.join('&')}` });
  } catch (error) {
    if (ownsNavigation(generation, session)) showNavigationFailure(error, () => { void openNavEntry(entry); });
  } finally {
    finishNavigation(generation, session);
  }
}

function leaveWorkspace() {
  pageActive = false;
  ++navigationGeneration;
  navigationLoading.value = false;
}

function clearWorkspaceSession() {
  leaveWorkspace();
  workspaceSession = null;
  navigationFailure.value = null;
  apps.value = [];
  navEntries.value = [];
  login.value = '';
  userName.value = '';
  companyName.value = '';
  uni.removeStorageSync('sc_mobile_token');
  uni.removeStorageSync('sc_mobile_user_timezone');
  rememberMobileSessionTimeZone(null, '');
  uni.removeStorageSync('sc_mobile_login');
  uni.removeStorageSync('sc_mobile_user_name');
  uni.removeStorageSync('sc_mobile_company_name');
}

function recoverWorkspaceSession() {
  if (!currentWorkspaceSession() || !navigationFailure.value?.expired) return;
  clearWorkspaceSession();
  uni.reLaunch({ url: '/pages/login/index' });
}

async function logout() {
  if (loggingOut.value) return;
  loggingOut.value = true;
  const session = readMobileIntentSession(readStorage);
  clearWorkspaceSession();
  let confirmed = !session;
  if (session) {
    try {
      const response = await requestIntent(session, { intent: 'auth.logout', params: {} });
      confirmed = response.ok === true;
    } catch {
      confirmed = false;
    }
  }
  uni.reLaunch({
    url: '/pages/login/index',
    success: () => {
      if (!confirmed) uni.showToast({ title: '已退出本机，服务端注销未确认', icon: 'none' });
    },
  });
}

onShow(() => {
  if (loggingOut.value) return;
  pageActive = true;
  loadSession();
});
onHide(leaveWorkspace);
onUnload(leaveWorkspace);
</script>

<style scoped>
.page {
  min-height: 100vh;
  box-sizing: border-box;
  padding: 42rpx 30rpx;
  background: var(--sc-mobile-bg);
  color: var(--sc-mobile-text-primary);
}

.header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24rpx;
  margin-bottom: 32rpx;
}

.kicker {
  color: #5d7188;
  font-size: 24rpx;
  font-weight: 600;
}

.title {
  margin-top: 8rpx;
  color: var(--sc-mobile-text-primary);
  font-size: 40rpx;
  font-weight: 700;
  line-height: 1.2;
}

.subtitle {
  margin-top: 10rpx;
  color: var(--sc-mobile-text-secondary);
  font-size: 24rpx;
}

.logout {
  width: 112rpx;
  height: 58rpx;
  margin: 0;
  border-radius: 8rpx;
  background: var(--sc-mobile-panel);
  color: #344154;
  font-size: 24rpx;
  line-height: 58rpx;
}

.status,
.section {
  border: 1rpx solid var(--sc-mobile-border);
  border-radius: 8rpx;
  background: var(--sc-mobile-panel);
}

.status {
  margin-bottom: 24rpx;
}

.status__item {
  display: flex;
  flex-direction: column;
  gap: 8rpx;
  padding: 22rpx 24rpx;
  border-bottom: 1rpx solid #edf1f5;
}

.status__item:last-child {
  border-bottom: 0;
}

.status__label {
  color: #667789;
  font-size: 22rpx;
}

.status__value {
  color: var(--sc-mobile-text-primary);
  font-size: 26rpx;
  line-height: 1.35;
  word-break: break-all;
}

.section {
  padding: 24rpx;
}

.section__title {
  margin-bottom: 18rpx;
  color: #344154;
  font-size: 26rpx;
  font-weight: 700;
}

.app-tab {
  display: inline-block;
  width: auto;
  min-width: 132rpx;
  height: 58rpx;
  margin: 0 14rpx 16rpx 0;
  padding: 0 18rpx;
  border: 1rpx solid #cbd6e2;
  border-radius: 8rpx;
  background: var(--sc-mobile-panel);
  color: #344154;
  font-size: 23rpx;
  line-height: 58rpx;
}

.app-tab--active {
  background: var(--sc-mobile-primary);
  color: var(--sc-mobile-panel);
  border-color: var(--sc-mobile-primary);
}

.entry {
  height: 78rpx;
  margin-top: 14rpx;
  border-radius: 8rpx;
  background: var(--sc-mobile-primary);
  color: var(--sc-mobile-panel);
  font-size: 26rpx;
  line-height: 78rpx;
}

.entry:first-of-type {
  margin-top: 0;
}

.empty {
  color: #667789;
  font-size: 24rpx;
  line-height: 1.5;
}
</style>
