<script setup lang="ts">
import { ApiError, api, errorMessage } from '@mes/api-client'
import type { Profile } from '@mes/shared-types'
import { onMounted, ref } from 'vue'
import AssemblyWorkspace from './AssemblyWorkspace.vue'

const profile = ref<Profile | null>(null)
const ready = ref(false)
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const newPassword = ref('')

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
    if (cause instanceof ApiError && cause.status === 401) profile.value = null
  } finally {
    busy.value = false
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
    if (profile.value?.must_change_password) {
      await api.changePassword(password.value, newPassword.value)
      profile.value = await api.me()
    } else {
      profile.value = await api.login(username.value, password.value)
    }
  })
}

function logout() {
  return run(async () => {
    await api.logout()
    profile.value = null
  })
}
</script>

<template>
  <main>
    <header class="mobile-topbar"><span class="mark" aria-hidden="true"><van-icon name="apps-o" /></span><span class="mobile-brand">装配 MES</span>
      <span v-if="profile && !profile.must_change_password" class="operator">{{ profile.display_name }}</span>
      <van-button v-if="profile" class="mobile-logout" size="small" plain :disabled="busy" @click="logout">退出登录</van-button>
    </header>
    <p v-if="!ready" role="status">正在检查登录状态…</p>
    <template v-else>
      <section v-if="!profile || profile.must_change_password" class="card mobile-login">
        <h1>{{ profile ? '修改初始密码' : '移动工作台登录' }}</h1>
        <van-form @submit="submit">
          <van-field v-if="!profile" v-model="username" label="用户名" autocomplete="username" :rules="[{ required: true, message: '请输入用户名' }]" />
          <van-field v-model="password" :label="profile ? '当前密码' : '密码'" type="password" autocomplete="current-password" :rules="[{ required: true, message: '请输入密码' }]" />
          <van-field v-if="profile" v-model="newPassword" label="新密码" type="password" autocomplete="new-password" :rules="[{ required: true, message: '请输入新密码' }]" />
          <van-button block type="primary" native-type="submit" :loading="busy">{{ profile ? '保存新密码' : '登录' }}</van-button>
        </van-form>
      </section>
      <AssemblyWorkspace v-else :key="profile.id" :profile="profile" />
      <p v-if="error" role="alert" class="error">{{ error }}</p>
    </template>
  </main>
</template>
