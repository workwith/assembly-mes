<script setup lang="ts">
import { ArrowDown, Box, Expand, Fold, Iphone, Search } from '@element-plus/icons-vue'
import { api, errorMessage } from '@mes/api-client'
import { ElEmpty, ElMessage, type ElInput } from 'element-plus'
import { QrcodeCanvas } from 'qrcode.vue'
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { useAuth } from './auth'
import Personnel from './Personnel.vue'
import AuditPanel from './AuditPanel.vue'
import BomPanel from './BomPanel.vue'
import { navigation } from './navigation'
import IssueSchedule from './IssueSchedule.vue'
import Workbench from './Workbench.vue'
const InventoryPanel = defineAsyncComponent(() => import('../../../packages/inventory/InventoryPanel.vue'))
const WarehouseArrivals = defineAsyncComponent(() => import('./WarehouseArrivals.vue'))

const RoutingPanel = defineAsyncComponent({
  loader: () => import('./RoutingPanel.vue'),
})
const ProductionPanel = defineAsyncComponent(() => import('./ProductionPanel.vue'))
const PickingPanel = defineAsyncComponent(() => import('./PickingPanel.vue'))
const WarehouseStock = defineAsyncComponent(() => import('./WarehouseStock.vue'))
const auth = useAuth()
const ready = ref(false)
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const changing = ref(false)
const newPassword = ref('')
const pageSearch = ref('')
const searchOpen = ref(false)

const mobileQrOpen = ref(false)
const mobileUrl = computed(() => {
  const url = new URL('/mobile/', window.location.origin)
  const loopback = /^(?:localhost\.?|127\..+|\[::1\])$/
  if (loopback.test(url.hostname)) {
    const lanHost = import.meta.env.VITE_MES_LAN_BIND
    if (!lanHost || ['0.0.0.0', '::', '[::]'].includes(lanHost)) return ''
    url.hostname = lanHost.includes(':') && !lanHost.startsWith('[') ? `[${lanHost}]` : lanHost
    if (loopback.test(url.hostname)) return ''
  }
  return url.href
})
const searchInput = ref<InstanceType<typeof ElInput>>()
const hash = ref('')
const allowed = computed(() => navigation(auth.profile?.permissions ?? []))
const currentPage = computed(() => allowed.value.find(link => link.id === hash.value) ?? allowed.value[0])
const groups = computed(() => [...new Set(allowed.value.map(link => link.group))].map(label => {
  const pages = allowed.value.filter(link => link.group === label)
  return { label, pages, icon: pages[0].icon }
}))
const collapsed = ref(false)
const expanded = ref<string[]>([])
const menuKey = computed(() => 'mes.navigation.' + auth.profile?.id)
function saveMenu() {
  try {
    localStorage.setItem(menuKey.value, JSON.stringify({ collapsed: collapsed.value, expanded: expanded.value }))
  } catch { /* 浏览器禁用存储时保留本次会话状态 */ }
}
function toggleGroup(label: string) {
  expanded.value = !collapsed.value && expanded.value.includes(label)
    ? expanded.value.filter(item => item !== label)
    : [...new Set([...expanded.value, label])]
  collapsed.value = false
  saveMenu()
}
watch(menuKey, () => {
  collapsed.value = false
  expanded.value = []
  if (!auth.profile) return
  try {
    const saved = JSON.parse(localStorage.getItem(menuKey.value) ?? '{}')
    collapsed.value = saved?.collapsed === true
    if (Array.isArray(saved?.expanded)) expanded.value = saved.expanded
  } catch { /* 损坏的本地偏好不影响登录 */ }
})
watch([menuKey, hash], () => {
  const label = currentPage.value?.group
  if (label && !expanded.value.includes(label)) expanded.value.push(label)
})
const matches = computed(() => allowed.value.filter(link =>
  link.label.toLowerCase().includes(pageSearch.value.trim().toLowerCase()),
))
const canManage = computed(() =>
  auth.profile?.permissions.some(p => p === 'personnel.manage' || p === 'warehouse.manage'),
)

function syncHash() {
  hash.value = window.location.hash.slice(2)
}

function navigate(page: string) {
  searchOpen.value = false
  const link = allowed.value.find(item => item.id === page)
  if (!link) return
  if (link.group && !expanded.value.includes(link.group)) expanded.value.push(link.group)
  saveMenu()
  if (currentPage.value.id === page) return
  window.location.hash = `/${page}`
  syncHash()
  window.scrollTo(0, 0)
}

function openSearch() {
  pageSearch.value = ''
  searchOpen.value = true
}

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
    password.value = ''
    newPassword.value = ''
  }
}

onMounted(async () => {
  syncHash()
  window.addEventListener('hashchange', syncHash)
  await run(auth.refresh)
  ready.value = true
})
onUnmounted(() => window.removeEventListener('hashchange', syncHash))

function closePassword() {
  changing.value = false
  password.value = newPassword.value = error.value = ''
}

function changePassword() {
  return run(async () => {
    await api.changePassword(password.value, newPassword.value)
    closePassword()
    ElMessage.success('密码已修改')
  })
}
</script>

<template>
  <div v-if="ready && !canManage" class="entry">
    <aside class="entry-aside">
      <div class="brand"><span class="brand-mark"><el-icon><Box /></el-icon></span>装配 MES</div>
      <div class="entry-context"><span>工业装配管理</span><strong>非标设备制造<br>与装配管理</strong><p>管理产品结构、版本和生产班组。</p></div>
      <div class="entry-drawing" aria-hidden="true"><i></i><i></i><i></i></div>
    </aside>
    <main class="entry-main">
      <div class="brand entry-mobile-brand"><span class="brand-mark"><el-icon><Box /></el-icon></span>装配 MES</div>
      <section class="login-card">
        <h1>{{ auth.profile ? '管理后台' : '管理后台登录' }}</h1>
        <p v-if="!auth.profile">使用管理员或库房账号进入工作台。</p>
        <form v-if="!auth.profile" @submit.prevent="run(() => auth.login(username, password))">
          <label>用户名
            <el-input v-model="username" autocomplete="username" required placeholder="输入用户名" />
          </label>
          <label>密码
            <el-input v-model="password" type="password" autocomplete="current-password" required placeholder="输入密码" show-password />
          </label>
          <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" role="alert" />
          <el-button type="primary" native-type="submit" :loading="busy" class="wide">登录</el-button>
        </form>
        <template v-else>
          <p>当前账号没有管理后台权限。</p>
          <a href="/mobile/">前往移动工作台</a>
        </template>
        <div v-if="auth.profile" class="login-footer">
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <el-button link :disabled="busy" @click="run(auth.logout)">退出登录</el-button>
        </div>
      </section>
    </main>
  </div>
  <div v-else-if="ready && auth.profile" class="workspace" :class="{ collapsed }">
    <aside class="sidebar">
      <div class="rail-head">
        <button class="brand brand-home" aria-label="连钻 ERP + MES 首页" @click="navigate(allowed[0].id)">
          <span class="brand-mark"><el-icon><Box /></el-icon></span>
          <span>连钻<small>ERP + MES</small></span>
        </button>
        <button class="rail-toggle" :aria-label="collapsed ? '展开菜单' : '收起菜单'" :aria-expanded="!collapsed"
          @click="collapsed = !collapsed; saveMenu()"><el-icon><Expand v-if="collapsed" /><Fold v-else /></el-icon></button>
      </div>
      <nav aria-label="后台功能">
        <template v-for="group in groups" :key="group.label">
          <button v-if="!group.label" aria-label="工作台" title="工作台" :aria-current="currentPage.id === 'workbench' ? 'page' : undefined" @click="navigate('workbench')">
            <el-icon><component :is="group.icon" /></el-icon><span v-if="!collapsed">工作台</span>
          </button>
          <div v-else class="sidebar-group">
            <button :title="group.label" :aria-label="group.label" :class="{ active: currentPage.group === group.label }"
              :aria-expanded="!collapsed && expanded.includes(group.label)" @click="toggleGroup(group.label)">
              <el-icon><component :is="group.icon" /></el-icon>
              <template v-if="!collapsed">{{ group.label }}<el-icon class="sidebar-group-arrow" :class="{ expanded: expanded.includes(group.label) }"><ArrowDown /></el-icon></template>
            </button>
            <div v-show="!collapsed && expanded.includes(group.label)" class="sidebar-subnav">
              <button v-for="link in group.pages" :key="link.id" :aria-label="link.label"
                :aria-current="currentPage.id === link.id ? 'page' : undefined" @click="navigate(link.id)">
                {{ link.label }}<small v-if="link.planned">规划中</small>
              </button>
            </div>
          </div>
        </template>
      </nav>
      <button class="mobile-link" aria-label="移动工作台" title="移动工作台" aria-haspopup="dialog" @click="mobileQrOpen = true">
        <el-icon><Iphone /></el-icon><span v-if="!collapsed">移动工作台</span>
      </button>
    </aside>
    <div class="workspace-body">
      <header class="topbar">
        <nav class="breadcrumb" aria-label="面包屑">
          <button @click="navigate(allowed[0].id)">管理后台</button><span aria-hidden="true">/</span>
          <template v-if="currentPage.group"><span>{{ currentPage.group }}</span><span aria-hidden="true">/</span></template>
          <span aria-current="page">{{ currentPage.label }}</span>
        </nav>
        <div class="topbar-actions">
          <el-button :icon="Search" class="page-search-button" @click="openSearch">查找页面</el-button>
          <div class="account"><span class="avatar small" aria-hidden="true">{{ auth.profile.display_name.slice(0, 1) }}</span><span>{{ auth.profile.display_name }}</span></div>
          <el-button link :disabled="busy" @click="error = ''; changing = true">修改密码</el-button>
          <el-button link :disabled="busy" @click="run(auth.logout)">退出登录</el-button>
        </div>
      </header>
      <el-dialog v-model="changing" title="修改密码" class="compact-dialog" destroy-on-close
        :show-close="!busy" :close-on-click-modal="false" :close-on-press-escape="!busy" @close="closePassword">
        <form @submit.prevent="changePassword">
          <label>当前密码<el-input v-model="password" type="password" autocomplete="current-password" required show-password /></label>
          <label>新密码<el-input v-model="newPassword" type="password" autocomplete="new-password" required show-password /></label>
          <el-alert v-if="error" :title="error" type="error" :closable="false" role="alert" />
          <el-button type="primary" native-type="submit" :loading="busy">保存新密码</el-button>
        </form>
      </el-dialog>
      <main class="workspace-content">
        <el-alert v-if="error && !changing" :title="error" type="error" show-icon :closable="false" role="alert" />
        <Workbench v-if="currentPage.id === 'workbench'"
          :can-bom="auth.profile.permissions.includes('bom.manage')" :can-produce="auth.profile.permissions.includes('production.manage')" @navigate="navigate" />
        <Personnel v-else-if="currentPage.id === 'personnel'" />
        <BomPanel v-else-if="currentPage.id === 'bom'" />
        <RoutingPanel v-else-if="currentPage.id === 'routing'" />
        <IssueSchedule v-else-if="currentPage.id === 'issues'" />
        <ProductionPanel v-else-if="['production', 'devices', 'trace'].includes(currentPage.id)" :key="currentPage.id" :mode="currentPage.id" />
        <InventoryPanel v-else-if="currentPage.id === 'locations' || currentPage.id === 'materials' || currentPage.id === 'in' || currentPage.id === 'out' || currentPage.id === 'history'"
          :key="currentPage.id" :mode="currentPage.id" />
        <PickingPanel v-else-if="currentPage.id === 'picking'" />
        <WarehouseStock v-else-if="currentPage.id === 'inventory'" />
        <WarehouseArrivals v-else-if="currentPage.id === 'receiving'" />
        <AuditPanel v-else-if="currentPage.id === 'audit'" />
        <section v-else-if="currentPage.planned" class="panel planned-page">
          <h1>{{ currentPage.label }}</h1>
          <el-empty description="该功能正在建设中" />
        </section>
      </main>
    </div>
    <el-dialog v-model="searchOpen" title="查找页面" class="compact-dialog" @opened="searchInput?.focus()">
      <el-input ref="searchInput" v-model="pageSearch" :prefix-icon="Search" aria-label="页面名称" placeholder="输入页面名称" clearable
        @keydown.enter.prevent="matches[0] && navigate(matches[0].id)" />
      <div class="page-results">
        <button v-for="link in matches" :key="link.id" @click="navigate(link.id)">
          <el-icon><component :is="link.icon" /></el-icon>{{ link.label }}<small v-if="link.planned">规划中</small>
        </button>
        <p v-if="!matches.length" role="status">没有匹配的页面。</p>
      </div>
    </el-dialog>
    <el-dialog v-model="mobileQrOpen" title="移动工作台" class="mobile-qr-dialog">
      <QrcodeCanvas v-if="mobileUrl" class="mobile-access-qr" :value="mobileUrl" :size="224" :margin="4"
        role="img" aria-label="移动工作台访问二维码" />
      <p v-else>请用手机可访问的局域网地址打开管理后台，再生成二维码。</p>
    </el-dialog>
  </div>
  <div v-else class="app-loading" role="status"><el-skeleton :rows="3" animated /><span class="sr-only">正在检查登录状态</span></div>
</template>
