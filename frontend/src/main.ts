import { createApp } from 'vue'
import { createRouter, createWebHashHistory } from 'vue-router'
import App from './App.vue'
import './style.css'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', redirect: '/upload' },
    { path: '/upload', component: () => import('./views/Upload.vue') },
    { path: '/preview', component: () => import('./views/Preview.vue') },
  ],
})

const app = createApp(App)
app.use(router)
app.mount('#app')
