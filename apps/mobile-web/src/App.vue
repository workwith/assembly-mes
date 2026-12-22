<script setup lang="ts">
import { ApiError, api, errorMessage } from '@mes/api-client'
import type { Profile } from '@mes/shared-types'
import { defineAsyncComponent, onMounted, ref } from 'vue'
import { Popup as VanPopup, showSuccessToast } from 'vant'
import AssemblyDiagram from './AssemblyDiagram.vue'
import AssemblyWorkspace from './AssemblyWorkspace.vue'

const WarehouseWorkspace = defineAsyncComponent(() => import('./WarehouseWorkspace.vue'))
const PickingWorkspace = defineAsyncComponent(() => import('./PickingWorkspace.vue'))
const showPicking = ref(false)
const showWarehouse = ref(false)
const profile = ref<Profile | null>(null)
const ready = ref(false)
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const reveal = ref(false)
const changing = ref(false)
const newPassword = ref('')

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
    if (cause instanceof ApiError && cause.status === 401) {
      changing.value = false
      profile.value = null
    }
  } finally {
    busy.value = false
    reveal.value = false
    password.value = ''
    newPassword.value = ''
  }
}

onMounted(async () => {
  await run(async () => {
    try {
      profile.value = await api.me()
    } catch (cause) {
      if (!(cause instanceof ApiError) || cause.status !== 401) throw cause
    }
  })
  ready.value = true
})

function submit() {
  return run(async () => {
    profile.value = await api.login(username.value, password.value)
  })
}

function changePassword() {
  return run(async () => {
    await api.changePassword(password.value, newPassword.value)
    changing.value = false
    showSuccessToast('密码已修改')
  })
}

function logout() {
  return run(async () => {
    await api.logout()
    showPicking.value = false
    showWarehouse.value = false
    profile.value = null
  })
}
</script>

<template>
  <main :class="{ 'login-shell': ready && !profile }">
    <header v-if="profile" class="mobile-topbar"><span class="mark" aria-hidden="true"><van-icon name="apps-o" /></span><span class="mobile-brand">装配 MES</span>
      <button v-if="profile" class="operator" aria-label="修改密码" :disabled="busy" @click="error = ''; changing = true">{{ profile.display_name }} <van-icon name="edit" /></button>
      <van-button v-if="profile" class="mobile-logout" size="small" plain :disabled="busy" @click="logout">退出登录</van-button>
    </header>
    <p v-if="!ready" role="status">正在检查登录状态…</p>
    <template v-else>
      <section v-if="!profile" class="login-screen">
        <div class="login-banner">
          <div class="login-brand"><span class="mark"><van-icon name="apps-o" /></span>装配 MES</div>
          <AssemblyDiagram class="diagram" />
          <div class="login-title">
            <h1 aria-label="移动工作台登录">移动工作台</h1>
            <p>装配作业 · 库房管理</p>
          </div>
        </div>
        <form class="sign-in" @submit.prevent="submit">
          <h2>账号登录</h2>
          <label for="login-user">用户名</label>
          <div class="credential">
            <van-icon name="user-o" aria-hidden="true" />
            <input id="login-user" v-model.trim="username" name="username" autocomplete="username" required
              placeholder="请输入用户名" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="next" />
          </div>
          <label for="login-secret">密码</label>
          <div class="credential">
            <van-icon name="lock" aria-hidden="true" />
            <input id="login-secret" v-model="password" name="password" :type="reveal ? 'text' : 'password'"
              autocomplete="current-password" required placeholder="请输入密码" enterkeyhint="go" />
            <button type="button" :aria-label="reveal ? '隐藏密码' : '显示密码'" :aria-pressed="reveal" @click="reveal = !reveal">
              <van-icon :name="reveal ? 'eye-o' : 'closed-eye'" aria-hidden="true" />
            </button>
          </div>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <van-button block type="primary" native-type="submit" :disabled="busy" :loading="busy" loading-text="正在登录…" aria-label="登录">
            登录 <van-icon name="arrow" aria-hidden="true" />
          </van-button>
        </form>
        <p class="login-help">忘记密码？请联系管理员重置</p>
      </section>
      <template v-else>
        <nav v-if="profile.permissions.includes('warehouse.manage') || profile.roles.includes('assembler')"
          class="workspace-switch" aria-label="选择工作台">
          <van-button v-if="profile.permissions.includes('production.mobile.read')" block size="small"
            :type="showWarehouse || showPicking ? 'default' : 'primary'" @click="showPicking = showWarehouse = false">装配工作台</van-button>
          <van-button v-if="profile.permissions.includes('warehouse.manage')" block size="small"
            :type="!showPicking && (showWarehouse || !profile.permissions.includes('production.mobile.read')) ? 'primary' : 'default'"
            @click="showPicking = false; showWarehouse = true">库房工作台</van-button>
          <van-button block size="small" :type="showPicking ? 'primary' : 'default'" @click="showPicking = true">工单领料</van-button>
        </nav>
        <PickingWorkspace v-if="showPicking" />
        <WarehouseWorkspace v-if="profile.permissions.includes('warehouse.manage')"
          v-show="!showPicking && (showWarehouse || !profile.permissions.includes('production.mobile.read'))" :key="'warehouse-' + profile.id" />
        <div v-if="profile.permissions.includes('production.mobile.read')" v-show="!showWarehouse && !showPicking">
          <AssemblyWorkspace :visible="!showWarehouse && !showPicking" :key="profile.id" :profile="profile" />
        </div>
      </template>
      <van-popup v-if="profile" v-model:show="changing" position="bottom" round safe-area-inset-bottom
        :closeable="!busy" :close-on-click-overlay="!busy" @close="password = newPassword = error = ''">
        <section class="card mobile-login">
          <h2>修改密码</h2>
          <van-form @submit="changePassword">
            <van-field v-model="password" label="当前密码" type="password" autocomplete="current-password" :rules="[{ required: true, message: '请输入当前密码' }]" />
            <van-field v-model="newPassword" label="新密码" type="password" autocomplete="new-password" :rules="[{ required: true, message: '请输入新密码' }]" />
            <p v-if="error" role="alert" class="error">{{ error }}</p>
            <van-button block type="primary" native-type="submit" :loading="busy">保存新密码</van-button>
          </van-form>
        </section>
      </van-popup>
      <p v-if="error && profile && !changing" role="alert" class="error">{{ error }}</p>
    </template>
  </main>
</template>
