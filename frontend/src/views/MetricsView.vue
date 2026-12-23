<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { seconds } from '../format'
import { errorText, t, type Key } from '../i18n'
import type { Metrics } from '../types'

const metrics = ref<Metrics | null>(null)
const error = ref('')

const straight = computed(() => {
  const { processed, without_review } = metrics.value!
  return processed ? `${Math.round((100 * without_review) / processed)}%` : t('noData')
})
const time = (ms: number | null) => (ms === null ? t('noData') : t('time', { n: seconds(ms) }))

onMounted(async () => {
  try {
    metrics.value = await api.get<Metrics>('/metrics')
  } catch (e) {
    error.value = errorText(e)
  }
})
</script>

<template>
  <main class="stats">
    <h1>{{ t('metricsTitle') }}</h1>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-else-if="!metrics" class="muted">{{ t('loading') }}</p>
    <template v-else>
      <dl class="figures">
        <div>
          <dt>{{ t('straight') }}</dt>
          <dd>{{ straight }}</dd>
          <dd class="muted">{{ t('straightOf', { n: metrics.without_review, m: metrics.processed }) }}</dd>
        </div>
        <div>
          <dt>{{ t('waiting') }}</dt>
          <dd>{{ metrics.by_status.needs_review + metrics.by_status.ready }}</dd>
        </div>
        <div>
          <dt>{{ t('speedPdf') }}</dt>
          <dd>{{ time(metrics.median_ms.pdf) }}</dd>
        </div>
        <div>
          <dt>{{ t('speedPhoto') }}</dt>
          <dd>{{ time(metrics.median_ms.photo) }}</dd>
        </div>
      </dl>

      <h2>{{ t('accuracyTitle') }}</h2>
      <p v-if="!metrics.approved" class="muted">{{ t('noApproved') }}</p>
      <template v-else>
        <p class="muted">{{ t('accuracyText', { n: metrics.approved }) }}</p>
        <div v-for="(count, name) in metrics.unchanged" :key="name" class="bar">
          <span>{{ t(`field.${name}` as Key) }}</span>
          <span class="track">
            <i :style="{ width: `${(85 * count) / metrics.approved}%` }" />
            <b>{{ Math.round((100 * count) / metrics.approved) }}%</b>
          </span>
        </div>
      </template>
    </template>
  </main>
</template>
