import { defineRouter } from '#q-app/wrappers'
import { createRouter, createMemoryHistory, createWebHistory, createWebHashHistory } from 'vue-router'
import routes from './routes'
import { hasRole, isAuthenticated } from 'src/services/session'

/*
 * If not building with SSR mode, you can
 * directly export the Router instantiation;
 *
 * The function below can be async too; either use
 * async/await or return a Promise which resolves
 * with the Router instance.
 */

export default defineRouter(function (/* { store, ssrContext } */) {
  const createHistory = process.env.SERVER
    ? createMemoryHistory
    : (process.env.VUE_ROUTER_MODE === 'history' ? createWebHistory : createWebHashHistory)

  const Router = createRouter({
    scrollBehavior: () => ({ left: 0, top: 0 }),
    routes,

    // Leave this as is and make changes in quasar.conf.js instead!
    // quasar.conf.js -> build -> vueRouterMode
    // quasar.conf.js -> build -> publicPath
    history: createHistory(process.env.VUE_ROUTER_BASE)
  })

  // Las pantallas de /dashboard exigen una sesión iniciada; /login no tiene sentido con una.
  Router.beforeEach((to) => {
    if (to.path.startsWith('/dashboard') && !isAuthenticated()) return '/login'
    if (to.path === '/dashboard/usuarios' && !hasRole('admin')) return '/dashboard'
    if (to.path === '/login' && isAuthenticated()) return '/dashboard'
    return true
  })

  return Router
})
