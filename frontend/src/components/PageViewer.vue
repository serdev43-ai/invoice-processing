<script setup lang="ts">
import { nextTick, useTemplateRef, watch } from 'vue'
import { links } from '../api'
import { t } from '../i18n'
import type { Rating } from '../types'

const props = defineProps<{ id: number; pages: number; ratings: Record<string, Rating>; active: string | null; threshold: number }>()
const emit = defineEmits<{ select: [field: string] }>()
const viewer = useTemplateRef<HTMLElement>('viewer')

function boxesOn(page: number) {
  return Object.entries(props.ratings).filter(([, rating]) => rating.box && rating.page === page)
}

function place([left, top, right, bottom]: [number, number, number, number]) {
  // A little air around the words.
  const x = 0.006
  const y = 0.003
  return {
    left: `${(left - x) * 100}%`,
    top: `${(top - y) * 100}%`,
    width: `${(right - left + 2 * x) * 100}%`,
    height: `${(bottom - top + 2 * y) * 100}%`,
  }
}

watch(
  () => props.active,
  async () => {
    await nextTick()
    viewer.value?.querySelector('.mark.active')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  },
)
</script>

<template>
  <div ref="viewer" class="viewer">
    <p v-if="!pages" class="muted pad">{{ t('noPages') }}</p>
    <div v-for="page in pages" :key="page" class="sheet">
      <img :src="links.page(id, page)" :alt="t('pageAlt', { n: page })" />
      <span
        v-for="[field, rating] in boxesOn(page)"
        :key="field"
        class="mark"
        :class="{ active: field === active, low: rating.confidence < threshold }"
        :style="place(rating.box!)"
        aria-hidden="true"
        @click="emit('select', field)"
      />
    </div>
  </div>
</template>
