import { defineBoot } from '#q-app/wrappers'
import { loadConfig } from 'src/services/session'

// Antes de la primera navegación, carga la configuración de la API.
export default defineBoot(() => loadConfig())
