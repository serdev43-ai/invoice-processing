import { ref } from 'vue'
import { api, ApiError } from './api'
import type { User } from './types'

export const user = ref<User | null>(null)

/** Asks the server once: the session cookie is not readable from JavaScript. */
export async function restoreSession(): Promise<void> {
  if (user.value) return
  try {
    user.value = await api.get<User>('/me')
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) throw error
  }
}
