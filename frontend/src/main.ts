import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import './style.css'

// "npm run build:demo": the page works without a server, see src/demo.
if (import.meta.env.MODE === 'demo') (await import('./demo')).install()

createApp(App).use(router).mount('#app')
