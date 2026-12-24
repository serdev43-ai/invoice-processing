<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, links } from '../api'
import { dateTime, day, money } from '../format'
import { errorText, t, type Key } from '../i18n'
import { user } from '../session'
import type { DocumentList, Status } from '../types'

const STATUSES: Status[] = ['needs_review', 'ready', 'approved', 'rejected', 'queued']

const route = useRoute()
const router = useRouter()
const list = ref<DocumentList | null>(null)
const samples = ref<string[]>([])
const sample = ref('')
const messages = ref<string[]>([])
const error = ref('')
const busy = ref(false)
const dragging = ref(0)
const search = ref(String(route.query.q ?? ''))

const status = computed(() => (route.query.status ? (String(route.query.status) as Status) : null))
const page = computed(() => Math.max(1, Number(route.query.page) || 1))
const total = computed(() => {
  if (!list.value) return 0
  const { counts } = list.value
  return status.value ? counts[status.value] : Object.values(counts).reduce((sum, count) => sum + count, 0)
})
const pages = computed(() => Math.max(1, Math.ceil(total.value / (list.value?.page_size ?? 1))))

let timer: ReturnType<typeof setTimeout> | undefined
let lastRequest = 0

async function load() {
  clearTimeout(timer)
  const current = ++lastRequest
  const query = new URLSearchParams({ page: String(page.value), q: search.value })
  if (status.value) query.set('status', status.value)
  try {
    const answer = await api.get<DocumentList>(`/documents?${query}`)
    if (current !== lastRequest) return
    list.value = answer
    error.value = ''
  } catch (e) {
    if (current !== lastRequest) return
    error.value = errorText(e)
  }
  // Documents also arrive by email, so the list refreshes even when nothing is being processed.
  timer = setTimeout(load, list.value?.counts.queued ? 1500 : 10000)
}

function show(changes: Record<string, string | undefined>) {
  const query = { status: status.value ?? undefined, q: search.value || undefined, page: undefined, ...changes }
  void router.replace({ query })
}

async function upload(files: FileList | null | undefined) {
  if (!files?.length) return
  busy.value = true
  messages.value = []
  for (const file of files) {
    const form = new FormData()
    form.append('file', file)
    try {
      const { created } = await api.post<{ created: boolean }>('/documents', form)
      if (!created) messages.value.push(t('exists', { n: file.name }))
    } catch (e) {
      messages.value.push(`${file.name}: ${errorText(e)}`)
    }
  }
  busy.value = false
  await load()
}

async function sendSample() {
  if (!sample.value) return
  messages.value = []
  try {
    const { id, created } = await api.post<{ id: number; created: boolean }>('/samples', { name: sample.value })
    if (created) await load()
    else await router.push(`/documents/${id}`)
  } catch (e) {
    messages.value = [errorText(e)]
  }
}

function drop(event: DragEvent) {
  dragging.value = 0
  void upload(event.dataTransfer?.files)
}

function choose(event: Event) {
  const input = event.target as HTMLInputElement
  void upload(input.files).then(() => (input.value = ''))
}

watch(() => route.query, load)
let typing: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(typing)
  typing = setTimeout(() => show({}), 300)
})

onMounted(async () => {
  void load()
  if (user.value?.demo_mode) samples.value = await api.get<string[]>('/samples').catch(() => [])
})
onUnmounted(() => {
  clearTimeout(timer)
  clearTimeout(typing)
  lastRequest++
})
</script>

<template>
  <main
    class="documents"
    @dragenter.prevent="dragging++"
    @dragleave="dragging--"
    @dragover.prevent
    @drop.prevent="drop"
  >
    <div v-if="dragging > 0" class="drop-target">{{ t('dropNow') }}</div>

    <section class="intake">
      <div class="upload">
        <label class="button primary" :class="{ busy }">
          {{ busy ? t('uploading') : t('upload') }}
          <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png" :disabled="busy" @change="choose" />
        </label>
        <span class="muted">{{ t('drop') }}</span>
      </div>
      <form v-if="samples.length" class="demo" @submit.prevent="sendSample">
        <select v-model="sample" :aria-label="t('tryDemo')">
          <option value="">{{ t('choose') }}</option>
          <option v-for="name in samples" :key="name">{{ name }}</option>
        </select>
        <button :disabled="!sample">{{ t('tryDemo') }}</button>
      </form>
    </section>
    <ul v-if="messages.length" class="note plain" role="status">
      <li v-for="message in messages" :key="message">{{ message }}</li>
    </ul>

    <div class="tools">
      <nav class="tabs">
        <button :aria-pressed="!status" @click="show({ status: undefined })">{{ t('all') }}</button>
        <button v-for="name in STATUSES" :key="name" :aria-pressed="status === name" @click="show({ status: name })">
          {{ t(`status.${name}` as Key) }} <span class="muted">{{ list?.counts[name] ?? '' }}</span>
        </button>
      </nav>
      <input v-model="search" type="search" :placeholder="t('search')" :aria-label="t('search')" />
    </div>

    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="!list" class="muted">{{ t('loading') }}</p>
    <p v-else-if="!list.documents.length" class="empty">{{ t('empty') }}</p>
    <table v-else class="rows">
      <thead>
        <tr>
          <th>{{ t('field.supplier_name') }}</th>
          <th>{{ t('field.number') }}</th>
          <th>{{ t('field.issue_date') }}</th>
          <th class="number">{{ t('field.total') }}</th>
          <th>{{ t('status') }}</th>
          <th>{{ t('received') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in list.documents" :key="row.id">
          <td>
            <RouterLink :to="`/documents/${row.id}`">{{ row.data?.supplier_name ?? row.file_name }}</RouterLink>
            <span class="muted file">{{ row.file_name }}</span>
          </td>
          <td>{{ row.data?.number }}</td>
          <td class="nowrap">{{ row.data?.issue_date ? day(row.data.issue_date) : '' }}</td>
          <td class="number">{{ money(row.data?.total ?? null, row.data?.currency ?? null) }}</td>
          <td><span class="tag" :class="`s-${row.status}`">{{ t(`status.${row.status}` as Key) }}</span></td>
          <td class="muted">
            {{ t(`source.${row.source}` as Key) }}, {{ dateTime(row.received_at) }}
            <span v-if="row.source === 'email'" class="file">{{ row.sender }}</span>
          </td>
        </tr>
      </tbody>
    </table>

    <footer class="bottom">
      <div v-if="pages > 1" class="pager">
        <button :disabled="page <= 1" @click="show({ page: String(page - 1) })">{{ t('prev') }}</button>
        <span>{{ t('page', { n: page, m: pages }) }}</span>
        <button :disabled="page >= pages" @click="show({ page: String(page + 1) })">{{ t('next') }}</button>
      </div>
      <template v-if="list?.counts.approved">
        <a :href="links.csv('invoices')" download="invoices.csv">{{ t('exportInvoices') }}</a>
        <a :href="links.csv('items')" download="items.csv">{{ t('exportItems') }}</a>
      </template>
    </footer>
  </main>
</template>
