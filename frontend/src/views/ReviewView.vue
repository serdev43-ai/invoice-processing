<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, ApiError } from '../api'
import PageViewer from '../components/PageViewer.vue'
import { dateTime, normalizeAmount, seconds } from '../format'
import { errorText, t, type Key } from '../i18n'
import { user } from '../session'
import type { Change, Check, DocumentDetails, DocumentList, HeaderField, InvoiceData } from '../types'

const TEXT_FIELDS: HeaderField[] = ['supplier_name', 'supplier_tax_id', 'number', 'issue_date']
const MONEY_FIELDS: HeaderField[] = ['currency', 'subtotal', 'vat_amount', 'total']
const REQUIRED: HeaderField[] = ['supplier_name', 'number', 'issue_date', 'currency', 'total']
const ITEM_NUMBERS = ['quantity', 'unit_price', 'amount'] as const

const props = defineProps<{ id: number }>()
const router = useRouter()

const item = ref<DocumentDetails | null>(null)
const form = ref<InvoiceData | null>(null)
const active = ref<string | null>(null)
const invalid = ref<string[]>([])
const error = ref('')
const busy = ref(false)

const threshold = computed(() => user.value?.review_threshold ?? 0.9)
const editable = computed(() => item.value?.status === 'needs_review' || item.value?.status === 'ready')
const failed = computed(() => item.value?.checks?.filter((check) => !check.ok) ?? [])
const saved = ref('')
const dirty = computed(() => JSON.stringify(cleaned()) !== saved.value)
const missing = computed(() => REQUIRED.some((name) => !form.value?.[name]))
// Warnings describe the saved values. After an edit they are checked again before approval.
const mustConfirm = computed(() => !dirty.value && failed.value.length > 0)

let timer: ReturnType<typeof setTimeout> | undefined

function apply(document: DocumentDetails) {
  item.value = document
  form.value = document.data ? structuredClone(document.data) : null
  saved.value = JSON.stringify(cleaned())
  invalid.value = []
  clearTimeout(timer)
  if (document.status === 'queued') timer = setTimeout(load, 1500)
}

async function load() {
  const { id } = props
  try {
    const document = await api.get<DocumentDetails>(`/documents/${id}`)
    if (id === props.id) apply(document)
  } catch (e) {
    error.value = errorText(e)
  }
}

/** Empty inputs mean "no value", and amounts may be typed with a comma. */
function cleaned(): InvoiceData | null {
  if (!form.value) return null
  const data = form.value
  const text = (value: string | null) => value?.trim() || null
  const amount = (value: string | null) => (value ? normalizeAmount(value) : null)
  return {
    document_type: data.document_type,
    supplier_name: text(data.supplier_name),
    supplier_tax_id: text(data.supplier_tax_id),
    number: text(data.number),
    issue_date: text(data.issue_date),
    currency: text(data.currency)?.toUpperCase() ?? null,
    subtotal: amount(data.subtotal),
    vat_amount: amount(data.vat_amount),
    total: amount(data.total),
    items: data.items.map((row) => ({
      description: row.description.trim(),
      quantity: amount(row.quantity),
      unit_price: amount(row.unit_price),
      amount: amount(row.amount),
    })),
  }
}

async function run(action: () => Promise<DocumentDetails>): Promise<boolean> {
  busy.value = true
  error.value = ''
  try {
    apply(await action())
    return true
  } catch (e) {
    if (e instanceof ApiError && e.message === 'conflict') await load()
    if (e instanceof ApiError) invalid.value = e.fields
    error.value = errorText(e)
    return false
  } finally {
    busy.value = false
  }
}

const send = (action: string, body: object = {}) =>
  api.post<DocumentDetails>(`/documents/${props.id}/${action}`, { version: item.value!.version, ...body })

const save = () =>
  run(() => api.put<DocumentDetails>(`/documents/${props.id}`, { version: item.value!.version, data: cleaned() }))

async function approve() {
  const confirmed = mustConfirm.value
  if (dirty.value && !(await save())) return
  // The corrected values may still be wrong. Show it first, the second click confirms.
  if (failed.value.length && !confirmed) return
  await run(() => send('approve', { data: cleaned(), accept_warnings: confirmed }))
}

async function openNext() {
  for (const status of ['needs_review', 'ready']) {
    const { documents } = await api.get<DocumentList>(`/documents?status=${status}`)
    const next = documents.find((document) => document.id !== props.id)
    if (next) return router.push(`/documents/${next.id}`)
  }
  return router.push('/documents')
}

function hint(name: string): string {
  if (!editable.value) return ''
  if (invalid.value.some((field) => field === name || field.startsWith(`${name}.`))) return t('invalid')
  const rating = item.value?.fields?.[name]
  if (REQUIRED.includes(name as HeaderField) && !form.value?.[name as HeaderField]) return t('required')
  if (!rating || rating.confidence >= threshold.value) return ''
  if (failed.value.some((check) => check.fields.includes(name))) return ''
  return rating.box ? t('lowConfidence', { n: Math.round(rating.confidence * 100) }) : t('notFound')
}

function isWrong(name: string): boolean {
  return editable.value && (hint(name) !== '' || failed.value.some((check) => check.fields.includes(name)))
}

function describe(check: Check): string {
  const field = check.fields[0] ?? ''
  const label = field.startsWith('items') ? t('field.items') : t(`field.${field}` as Key)
  return t(`check.${check.code}` as Key, { ...check.values, field: label })
}

function show(value: string | number | null, field: string): string {
  if (value === null) return t('nothing')
  return field === 'items' ? `${value} ${t('rowsCount')}` : String(value)
}

function changeName({ field, row }: Change): string {
  const name = t(`field.${field}` as Key)
  return row ? t('rowField', { n: row, field: name }) : name
}

async function focusField(field: string) {
  active.value = field
  await nextTick()
  document.querySelector<HTMLInputElement>(`[data-field="${field}"]`)?.focus()
}

watch(
  () => props.id,
  () => {
    item.value = null
    active.value = null
    error.value = ''
    void load()
  },
  { immediate: true },
)
onUnmounted(() => clearTimeout(timer))
</script>

<template>
  <p v-if="!item" class="pad" :class="error ? 'error' : 'muted'">{{ error || t('loading') }}</p>
  <main v-else class="review">
    <PageViewer
      :id="item.id"
      :pages="item.pages"
     
      :ratings="item.fields ?? {}"
      :active="active"
      :threshold="threshold"
      @select="focusField"
    />

    <section class="panel">
      <RouterLink to="/documents" class="back">← {{ t('back') }}</RouterLink>
      <h1>{{ item.data?.supplier_name ?? item.file_name }}</h1>
      <p class="muted">
        <span class="tag" :class="`s-${item.status}`">{{ t(`status.${item.status}` as Key) }}</span>
        {{ item.file_name }}
        <template v-if="item.processing_ms !== null">
          · {{ item.used_ocr ? t('viaOcr') : t('viaText') }} · {{ t('time', { n: seconds(item.processing_ms) }) }} ·
          {{ t('readBy', { n: item.extractor ?? '' }) }}
        </template>
      </p>

      <p v-if="item.status === 'queued'" class="note" role="status">{{ t('processing') }}</p>
      <p v-if="item.error" class="error">{{ item.error }}</p>

      <form v-if="form && item.status !== 'queued'" @submit.prevent="approve">
        <div v-if="editable && !item.error" class="verdict" :class="item.status === 'ready' ? 'good' : 'attention'">
          <template v-if="failed.length">
            <ul>
              <li v-for="(check, index) in failed" :key="index">
                <RouterLink v-if="check.code === 'duplicate'" :to="`/documents/${check.values.document}`">{{ describe(check) }}</RouterLink>
                <template v-else>{{ describe(check) }}</template>
              </li>
            </ul>
          </template>
          <p v-else>{{ item.status === 'ready' ? t('allGood') : t('lowOnly') }}</p>
        </div>

        <fieldset :disabled="!editable || busy" class="fields">
          <label class="wide">
            {{ t('field.document_type') }}
            <select v-model="form.document_type">
              <option value="invoice">{{ t('type.invoice') }}</option>
              <option value="act">{{ t('type.act') }}</option>
            </select>
          </label>
          <label v-for="name in [...TEXT_FIELDS, ...MONEY_FIELDS]" :key="name" :class="{ wide: name === 'supplier_name' }">
            {{ t(`field.${name}` as Key) }}
            <input
              v-model="form[name]"
              :data-field="name"
              :type="name === 'issue_date' ? 'date' : 'text'"
              :inputmode="MONEY_FIELDS.includes(name) && name !== 'currency' ? 'decimal' : undefined"
              :maxlength="name === 'currency' ? 3 : 300"
              :class="{ wrong: isWrong(name) }"
              :aria-describedby="hint(name) ? `hint-${name}` : undefined"
              @focus="active = name"
            />
            <span v-if="hint(name)" :id="`hint-${name}`" class="hint">{{ hint(name) }}</span>
          </label>
        </fieldset>

        <h2>{{ t('items') }}</h2>
        <fieldset :disabled="!editable || busy" class="items">
          <div class="item head" aria-hidden="true">
            <span>{{ t('field.description') }}</span>
            <span v-for="name in ITEM_NUMBERS" :key="name" class="number">{{ t(`field.${name}` as Key) }}</span>
          </div>
          <div v-for="(row, index) in form.items" :key="index" class="item" :class="{ wrong: isWrong(`items.${index}`) }" @focusin="active = `items.${index}`">
            <input v-model="row.description" :data-field="`items.${index}`" :aria-label="t('field.description')" />
            <input v-for="name in ITEM_NUMBERS" :key="name" v-model="row[name]" class="number" inputmode="decimal" :aria-label="t(`field.${name}` as Key)" />
            <button v-if="editable" type="button" class="quiet" :aria-label="t('removeRow', { n: index + 1 })" @click="form.items.splice(index, 1)">×</button>
            <span v-if="hint(`items.${index}`)" class="hint">{{ hint(`items.${index}`) }}</span>
          </div>
          <button v-if="editable" type="button" class="add" @click="form.items.push({ description: '', quantity: null, unit_price: null, amount: null })">
            {{ t('addRow') }}
          </button>
        </fieldset>

        <div class="actions">
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <template v-if="editable">
            <p v-if="missing" class="muted">{{ t('requiredMissing') }}</p>
            <p v-else-if="mustConfirm" class="muted">{{ t('hasWarnings') }}</p>
            <button class="primary" :disabled="busy || missing">{{ mustConfirm ? t('approveAnyway') : t('approve') }}</button>
            <button type="button" :disabled="busy || !dirty" @click="save">{{ t('save') }}</button>
            <button type="button" :disabled="busy" @click="run(() => send('reject'))">{{ t('reject') }}</button>
          </template>
          <button v-else type="button" class="primary" @click="openNext">{{ t('nextDocument') }}</button>
          <button v-if="item.status === 'rejected' || (editable && item.error)" type="button" :disabled="busy" @click="run(() => send('process'))">
            {{ t('again') }}
          </button>
        </div>
      </form>

      <h2>{{ t('history') }}</h2>
      <ol class="history">
        <li v-for="(event, index) in item.events" :key="index">
          <time class="muted">{{ dateTime(event.created_at) }}</time>
          {{ t(`event.${event.kind}` as Key) }}<template v-if="event.actor">, {{ event.actor }}</template>
          <span v-for="change in event.details?.changes ?? []" :key="`${change.row}${change.field}`" class="change">
            {{ t('changedTo', { n: changeName(change), from: show(change.from, change.field), to: show(change.to, change.field) }) }}
          </span>
        </li>
      </ol>
    </section>
  </main>
</template>
