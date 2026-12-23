<script setup lang="ts">
import { useRouter } from 'vue-router'
import { api } from './api'
import { locale, t } from './i18n'
import { user } from './session'

const router = useRouter()

async function logout() {
  await api.post('/logout').catch(() => undefined)
  user.value = null
  await router.push('/login')
}
</script>

<template>
  <header class="top">
    <strong class="brand">Invoice Processing</strong>
    <nav v-if="user && !$route.meta.public">
      <RouterLink to="/documents">{{ t('documents') }}</RouterLink>
      <RouterLink to="/metrics">{{ t('metrics') }}</RouterLink>
    </nav>
    <div class="top-end">
      <button class="quiet" :lang="locale === 'en' ? 'uk' : 'en'" @click="locale = locale === 'en' ? 'uk' : 'en'">
        {{ locale === 'en' ? 'Українська' : 'English' }}
      </button>
      <button v-if="user && !$route.meta.public" class="quiet" @click="logout">{{ t('logout') }}</button>
    </div>
  </header>
  <RouterView />
</template>
