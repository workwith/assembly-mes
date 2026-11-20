import { ApiError, api } from '@mes/api-client'
import type { Profile } from '@mes/shared-types'
import { defineStore } from 'pinia'
import { shallowRef } from 'vue'

export const useAuth = defineStore('auth', () => {
  const profile = shallowRef<Profile | null>(null)

  async function refresh() {
    try {
      profile.value = await api.me()
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) throw error
      profile.value = null
    }
  }

  async function login(username: string, password: string) {
    profile.value = await api.login(username, password)
  }

  async function logout() {
    await api.logout()
    profile.value = null
  }

  return { profile, refresh, login, logout }
})
