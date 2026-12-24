import { watchEffect } from 'vue'
import { links } from '../api'
import { locale } from '../i18n'
import { exportCsv, handle } from './backend'
import './demo.css'
import { read, reset } from './store'

const CODE = 'https://github.com/serdev43-ai/invoice-processing'
const PAGES = import.meta.glob<string>('./pages/*.webp', { eager: true, query: '?url', import: 'default' })
const TEXTS = {
  en: {
    about: 'Browser demo: 20 invented documents read in advance by the free mode of the project, not by Claude. Checks, corrections and export work here. Your own files need the full version.',
    reset: 'Start again', code: 'Full version and code',
  },
  uk: {
    about: 'Демо в браузері: 20 вигаданих документів заздалегідь прочитав безкоштовний режим проєкту, а не Claude. Перевірки, виправлення й експорт працюють тут. Для власних файлів потрібна повна версія.',
    reset: 'Почати спочатку', code: 'Повна версія і код',
  },
}

/** Replaces the server: requests to /api are answered by the code of this page. */
export function install() {
  const network = window.fetch.bind(window)
  window.fetch = async (input, init) => {
    if (typeof input !== 'string' || !input.startsWith('/api/')) return network(input, init)
    await new Promise((resolve) => setTimeout(resolve, 120))
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
    const { status, data } = handle(init?.method ?? 'GET', input.slice(4), body)
    return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
  }
  links.page = (id, page) => {
    const name = read().find((item) => item.id === id)?.file_name.replace(/\.\w+$/, '')
    return PAGES[`./pages/${name}-${page}.webp`] ?? ''
  }
  links.csv = (kind) => `data:text/csv;charset=utf-8,${encodeURIComponent(exportCsv(kind))}`

  const bar = document.createElement('aside')
  bar.className = 'demo-bar'
  const about = document.createElement('span')
  const again = document.createElement('button')
  again.onclick = () => {
    reset()
    location.reload()
  }
  const code = document.createElement('a')
  code.href = CODE
  bar.append(about, again, code)
  document.body.prepend(bar)
  watchEffect(() => {
    const text = TEXTS[locale.value]
    about.textContent = text.about
    again.textContent = text.reset
    code.textContent = text.code
  })
}
