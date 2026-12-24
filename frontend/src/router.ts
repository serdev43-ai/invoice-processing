import { createRouter, createWebHashHistory, createWebHistory } from 'vue-router'
import { restoreSession, user } from './session'
import DocumentsView from './views/DocumentsView.vue'
import LoginView from './views/LoginView.vue'
import MetricsView from './views/MetricsView.vue'
import ReviewView from './views/ReviewView.vue'

export const router = createRouter({
  // GitHub Pages has no server that could answer any address with index.html.
  history: import.meta.env.MODE === 'demo' ? createWebHashHistory() : createWebHistory(),
  routes: [
    { path: '/', redirect: '/documents' },
    { path: '/login', component: LoginView, meta: { public: true } },
    { path: '/documents', component: DocumentsView },
    { path: '/documents/:id(\\d+)', component: ReviewView, props: (route) => ({ id: Number(route.params.id) }) },
    { path: '/metrics', component: MetricsView },
    { path: '/:rest(.*)', redirect: '/documents' },
  ],
})

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  await restoreSession().catch(() => undefined)
  return user.value ? true : { path: '/login', query: { next: to.fullPath } }
})
