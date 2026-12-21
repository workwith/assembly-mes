<script setup lang="ts">
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import { api, errorMessage } from '@mes/api-client'
import type { Role, Team, User, UserSettings } from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'

const users = ref<User[]>([])
const roles = ref<Role[]>([])
const teams = ref<Team[]>([])
const busy = ref(false)
const error = ref('')
const status = ref('')
const more = ref(false)
const mode = ref<'create' | 'edit' | 'reset' | 'team' | null>(null)
const selected = ref<User | null>(null)
const username = ref('')
const password = ref('')
const teamName = ref('')
const form = ref<UserSettings>({ display_name: '', team_id: null, active: true, roles: ['assembler'] })

const search = ref('')
const teamFilter = ref('')
const activityFilter = ref('')
const loaded = ref(false)
const filtered = computed(() => {
  const value = search.value.trim().toLowerCase()
  return users.value.filter(user =>
    [user.username, user.display_name].some(text => text.toLowerCase().includes(value))
    && (!teamFilter.value || String(user.team_id ?? 'none') === teamFilter.value)
    && (!activityFilter.value || user.active === (activityFilter.value === 'active')),
  )
})
const formTitle = computed(() => mode.value
  ? { create: '新增人员', edit: '编辑人员', reset: '重置密码', team: '新建班组' }[mode.value]
  : '')
const employeeDrawer = computed({
  get: () => mode.value === 'create' || mode.value === 'edit',
  set: (visible: boolean) => { if (!visible) open(null) },
})
const accountDialog = computed({
  get: () => mode.value === 'reset' || mode.value === 'team',
  set: (visible: boolean) => { if (!visible) open(null) },
})


async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  status.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function loadUsers(after = 0) {
  const page = await api.users(after)
  users.value = after ? [...users.value, ...page] : page
  more.value = page.length === 50
  loaded.value = true
}

function reload() {
  return run(async () => {
    const [roleList, teamList] = await Promise.all([api.roles(), api.teams(), loadUsers()])
    roles.value = roleList
    teams.value = teamList
  })
}

onMounted(reload)

function open(next: typeof mode.value, user?: User) {
  mode.value = next
  selected.value = user ?? null
  username.value = user?.username ?? ''
  password.value = ''
  teamName.value = ''
  status.value = ''
  error.value = ''
  form.value = {
    display_name: user?.display_name ?? '',
    team_id: user?.team_id ?? null,
    active: user?.active ?? true,
    roles: user ? [...user.roles] as UserSettings['roles'] : ['assembler'],
  }
}

function save() {
  return run(async () => {
    switch (mode.value) {
      case 'create':
        await api.createUser({ ...form.value, username: username.value, password: password.value })
        break
      case 'edit':
        if (selected.value) await api.updateUser(selected.value.id, form.value)
        break
      case 'reset':
        if (selected.value) await api.resetPassword(selected.value.id, password.value)
        break
      case 'team':
        await api.createTeam(teamName.value)
        break
      default:
        return
    }
    mode.value = null
    password.value = ''
    status.value = '已保存'
    await Promise.all([loadUsers(), api.teams().then(result => { teams.value = result })])
  })
}
</script>

<template>
  <section>
    <PageHeading title="人员管理" description="管理账号、角色和生产班组。">
      <el-button :icon="Refresh" :loading="busy && !mode" @click="reload">刷新</el-button>
      <el-button :disabled="busy" @click="open('team')">新建班组</el-button>
      <el-button type="primary" :icon="Plus" :disabled="busy" @click="open('create')">新增人员</el-button>
    </PageHeading>
    <el-alert v-if="error && !mode" :title="error" type="error" show-icon :closable="false" role="alert" />
    <el-alert v-if="status" :title="status" type="success" show-icon :closable="false" role="status" />
    <section class="panel personnel-panel" aria-label="人员列表">
      <div class="table-toolbar">
        <el-input v-model="search" class="toolbar-search" :prefix-icon="Search" aria-label="搜索人员"
          placeholder="搜索姓名或用户名" clearable />
        <label class="inline-filter"><span>班组</span>
          <select v-model="teamFilter" aria-label="筛选班组">
            <option value="">全部班组</option><option value="none">未分组</option>
            <option v-for="team in teams" :key="team.id" :value="String(team.id)">{{ team.name }}</option>
          </select>
        </label>
        <label class="inline-filter"><span>状态</span>
          <select v-model="activityFilter" aria-label="筛选状态">
            <option value="">全部状态</option><option value="active">启用</option><option value="inactive">停用</option>
          </select>
        </label>
      </div>
      <PanelState v-if="!loaded || !filtered.length" :loading="busy && !loaded"
        :title="!loaded && error ? '无法读取人员' : users.length ? '没有匹配的人员' : '暂无人员记录'"
        :description="users.length && !filtered.length ? '调整筛选条件，或加载更多人员。' : undefined" />
      <el-table v-else :data="filtered" row-key="id" class="data-table">
        <el-table-column label="人员" min-width="230">
          <template #default="{ row }">
            <div class="person-cell">
              <span class="avatar" aria-hidden="true">{{ row.display_name.slice(0, 1) }}</span>
              <div><strong>{{ row.display_name }}</strong><small>{{ row.username }}</small></div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="班组" min-width="110">
          <template #default="{ row }">{{ teams.find(team => team.id === row.team_id)?.name ?? '未分组' }}</template>
        </el-table-column>
        <el-table-column label="角色" min-width="160">
          <template #default="{ row }">
            <span class="table-tags"><el-tag v-for="code in row.roles" :key="code" effect="plain" type="info">{{ roles.find(role => role.code === code)?.label ?? code }}</el-tag></span>
          </template>
        </el-table-column>
        <el-table-column label="状态" min-width="95">
          <template #default="{ row }"><span class="status-label" :class="{ active: row.active }">{{ row.active ? '启用' : '停用' }}</span></template>
        </el-table-column>
        <el-table-column label="操作" min-width="150">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="busy" @click="open('edit', row)">编辑</el-button>
            <el-button link :disabled="busy" @click="open('reset', row)">重置密码</el-button>
          </template>
        </el-table-column>
      </el-table>
      <footer v-if="loaded" class="table-footer">
        <span>显示 {{ filtered.length }} 人 · 已加载 {{ users.length }} 人</span>
        <el-button v-if="more" size="small" :loading="busy" @click="run(() => loadUsers(users.at(-1)?.id))">加载更多</el-button>
      </footer>
    </section>

    <el-drawer v-model="employeeDrawer" :title="formTitle" size="min(100%, 470px)" :close-on-press-escape="!busy"
      :close-on-click-modal="!busy" :show-close="!busy" destroy-on-close>
      <form class="edit-form" @submit.prevent="save">
        <p v-if="mode === 'edit'" class="drawer-caption">正在编辑 {{ selected?.display_name }}（{{ username }}）</p>
        <label v-if="mode === 'create'">用户名
          <el-input v-model="username" required />
          <small>可使用英文、数字、点、下划线和连字符</small>
        </label>
        <label>姓名<el-input v-model="form.display_name" required maxlength="80" /></label>
        <label v-if="mode === 'create'">初始密码
          <el-input v-model="password" type="password" autocomplete="new-password" required show-password />
          <small>可直接使用该密码登录</small>
        </label>
        <label>班组
          <el-select v-model="form.team_id" placeholder="未分组" clearable :value-on-clear="null" aria-label="班组">
            <el-option v-for="team in teams" :key="team.id" :label="team.name" :value="team.id" />
          </el-select>
        </label>
        <fieldset class="role-field"><legend>角色</legend>
          <el-checkbox-group v-model="form.roles">
            <el-checkbox v-for="role in roles" :key="role.code" :value="role.code">{{ role.label }}</el-checkbox>
          </el-checkbox-group>
          <small v-if="form.roles.includes('warehouse')">仅使用库房工作台时，只勾选库房人员。多选将同时授予其他角色的权限。</small>
        </fieldset>
        <el-checkbox v-model="form.active">启用账号</el-checkbox>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" role="alert" />
        <div class="form-footer">
          <el-button :disabled="busy" @click="open(null)">取消</el-button>
          <el-button native-type="submit" type="primary" :loading="busy" :disabled="!form.roles.length">保存</el-button>
        </div>
      </form>
    </el-drawer>
    <el-dialog v-model="accountDialog" :title="formTitle" class="compact-dialog" :close-on-press-escape="!busy"
      :close-on-click-modal="!busy" :show-close="!busy" destroy-on-close>
      <form class="edit-form" @submit.prevent="save">
        <template v-if="mode === 'reset'">
          <p class="drawer-caption">为 {{ selected?.display_name }} 设置新初始密码。其现有会话会失效。</p>
          <label>初始密码<el-input v-model="password" type="password" autocomplete="new-password" required show-password /></label>
        </template>
        <label v-else>班组名称<el-input v-model="teamName" required maxlength="80" /></label>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" role="alert" />
        <div class="form-footer">
          <el-button :disabled="busy" @click="open(null)">取消</el-button>
          <el-button native-type="submit" type="primary" :loading="busy">保存</el-button>
        </div>
      </form>
    </el-dialog>
  </section>
</template>
