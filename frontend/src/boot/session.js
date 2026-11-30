import { defineBoot } from '#q-app/wrappers'
import { loadConfig, restoreSession } from 'src/services/session'

// Antes de la primera navegación: lee la configuración y recupera la sesión guardada.
export default defineBoot(async () => {
  await loadConfig()
  await restoreSession()
})
