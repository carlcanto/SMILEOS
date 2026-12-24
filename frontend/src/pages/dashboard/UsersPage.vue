<script setup>
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { api, session } from 'src/services/session'

const $q = useQuasar()
const users = ref([])
const loading = ref(false)
const saving = ref(false)
const showCreateDialog = ref(false)
const showEditDialog = ref(false)
const showPassword = ref(false)
const editingUser = ref(null)
const search = ref('')
const statusFilter = ref('all')
const form = ref(emptyForm())
const editForm = ref(emptyEditForm())

const cargoOptions = [
  { label: 'Administrativo', value: 'recepcion' },
  { label: 'Médico', value: 'odontologo' },
  { label: 'Soporte', value: 'soporte' },
]
const statusOptions = [
  { label: 'Todos los estados', value: 'all' },
  { label: 'Activos', value: 'active' },
  { label: 'Inactivos', value: 'inactive' },
]
const genderOptions = [
  { label: 'Masculino', value: 'masculino' },
  { label: 'Femenino', value: 'femenino' },
]
const columns = [
  { name: 'name', label: 'Usuario', field: 'full_name', align: 'left', sortable: true },
  { name: 'email', label: 'Correo', field: 'email', align: 'left' },
  { name: 'cargo', label: 'Cargo', field: 'cargo', align: 'left' },
  { name: 'created_at', label: 'Registro', field: 'created_at', align: 'left', sortable: true },
  { name: 'status', label: 'Estado', field: 'is_active', align: 'center' },
  { name: 'actions', label: 'Acciones', field: 'actions', align: 'right' },
]

function emptyForm() {
  return { firstName: '', lastName: '', email: '', password: '', confirmPassword: '', role: '', gender: '' }
}

function emptyEditForm() {
  return { firstName: '', lastName: '', gender: '' }
}

function cargoFor(user) {
  if (user.roles?.includes('admin')) return 'Administrador'
  if (user.roles?.includes('odontologo')) {
    if (user.gender === 'femenino') return 'Médico · Dra.'
    if (user.gender === 'masculino') return 'Médico · Dr.'
    return 'Médico · falta género'
  }
  if (user.roles?.includes('soporte')) return 'Soporte'
  if (user.roles?.includes('recepcion')) return 'Administrativo'
  return 'Sin cargo'
}

const filteredUsers = computed(() => {
  const query = search.value.trim().toLocaleLowerCase('es')
  return users.value
    .filter((user) => statusFilter.value === 'all'
      || (statusFilter.value === 'active' ? user.is_active : !user.is_active))
    .filter((user) => !query
      || `${user.full_name} ${user.email} ${cargoFor(user)}`.toLocaleLowerCase('es').includes(query))
    .map((user) => ({ ...user, cargo: cargoFor(user) }))
})

const activeCount = computed(() => users.value.filter((user) => user.is_active).length)
const dentistCount = computed(() => users.value.filter((user) => user.is_active
  && user.roles?.includes('odontologo') && user.gender).length)

function notifyError(error, fallback) {
  const message = error?.code === 'email_already_exists'
    ? 'Ya existe una cuenta con ese correo.'
    : error?.code === 'weak_password'
      ? error.message
      : error?.message || fallback
  $q.notify({ type: 'negative', message, position: 'top' })
}

async function loadUsers() {
  loading.value = true
  try {
    const pageSize = 100
    let page = 1
    let total = 0
    const allUsers = []
    do {
      const response = await api(`/v1/users?page=${page}&per_page=${pageSize}`)
      allUsers.push(...(response.items || []))
      total = response.total || 0
      page += 1
    } while (allUsers.length < total)
    users.value = allUsers
  } catch (error) {
    notifyError(error, 'No se pudo cargar el equipo de SmileOS.')
  } finally {
    loading.value = false
  }
}

function openCreateDialog() {
  form.value = emptyForm()
  showPassword.value = false
  showCreateDialog.value = true
}

function closeCreateDialog() {
  showCreateDialog.value = false
  showPassword.value = false
  form.value = emptyForm()
}

async function createUser() {
  const fullName = `${form.value.firstName.trim()} ${form.value.lastName.trim()}`.trim()
  if (!form.value.firstName.trim() || !form.value.lastName.trim() || !form.value.email.trim() || !fullName || !form.value.role) {
    $q.notify({ type: 'warning', message: 'Completa el nombre, apellido y cargo.' })
    return
  }
  if (!form.value.gender) {
    $q.notify({ type: 'warning', message: 'Selecciona si el usuario es masculino o femenino.' })
    return
  }
  if (form.value.password.length < 10 || form.value.password.length > 128) {
    $q.notify({ type: 'warning', message: 'La contraseña debe tener entre 10 y 128 caracteres.' })
    return
  }
  if (form.value.password !== form.value.confirmPassword) {
    $q.notify({ type: 'warning', message: 'Las contraseñas no coinciden.' })
    return
  }

  saving.value = true
  try {
    await api('/v1/users', {
      method: 'POST',
      body: {
        full_name: fullName,
        email: form.value.email.trim(),
        password: form.value.password,
        roles: [form.value.role],
        gender: form.value.gender,
      },
    })
    showCreateDialog.value = false
    form.value = emptyForm()
    $q.notify({ type: 'positive', message: 'Usuario creado correctamente.', position: 'top' })
    await loadUsers()
  } catch (error) {
    notifyError(error, 'No se pudo crear el usuario.')
  } finally {
    saving.value = false
  }
}

function openEditUser(user) {
  const nameParts = String(user.full_name || '').trim().split(/\s+/)
  editingUser.value = user
  editForm.value = {
    firstName: nameParts.length > 1 ? nameParts.slice(0, -1).join(' ') : nameParts[0] || '',
    lastName: nameParts.length > 1 ? nameParts.at(-1) : '',
    gender: user.gender || '',
  }
  showEditDialog.value = true
}

function closeEditDialog() {
  showEditDialog.value = false
  editingUser.value = null
  editForm.value = emptyEditForm()
}

async function saveUserDetails() {
  const fullName = `${editForm.value.firstName.trim()} ${editForm.value.lastName.trim()}`.trim()
  if (!editForm.value.firstName.trim() || !editForm.value.lastName.trim()) {
    $q.notify({ type: 'warning', message: 'Completa los nombres y apellidos.' })
    return
  }
  if (!editForm.value.gender) {
    $q.notify({ type: 'warning', message: 'Selecciona si el usuario es masculino o femenino.' })
    return
  }
  saving.value = true
  try {
    await api(`/v1/users/${editingUser.value.id}`, {
      method: 'PATCH',
      body: {
        full_name: fullName,
        gender: editForm.value.gender,
      },
    })
    closeEditDialog()
    $q.notify({ type: 'positive', message: 'Datos del usuario actualizados.' })
    await loadUsers()
  } catch (error) {
    notifyError(error, 'No se pudieron actualizar los datos del usuario.')
  } finally {
    saving.value = false
  }
}

function changeUserStatus(user) {
  const activate = !user.is_active
  $q.dialog({
    title: activate ? 'Reactivar acceso' : 'Desactivar acceso',
    message: `${activate ? '¿Reactivar' : '¿Desactivar'} la cuenta de ${user.full_name} (${user.email})?`,
    cancel: { label: 'Volver', flat: true },
    ok: { label: activate ? 'Reactivar' : 'Desactivar', color: activate ? 'positive' : 'negative' },
    persistent: true,
  }).onOk(async () => {
    try {
      await api(`/v1/users/${user.id}/${activate ? 'activate' : 'deactivate'}`, { method: 'POST' })
      $q.notify({ type: 'positive', message: activate ? 'Cuenta reactivada.' : 'Cuenta desactivada.' })
      await loadUsers()
    } catch (error) {
      notifyError(error, 'No se pudo actualizar el acceso del usuario.')
    }
  })
}

function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat('es-PA', { dateStyle: 'medium' }).format(date)
}

onMounted(loadUsers)
</script>

<template>
  <q-page class="users-page q-pa-md q-pa-lg-xl">
    <div class="users-shell">
      <header class="users-hero">
        <div>
          <div class="eyebrow"><q-icon name="admin_panel_settings" /> Administración de acceso</div>
          <h1>Gestión de usuarios</h1>
          <p>Administra las cuentas del equipo y asigna el cargo que define su acceso al sistema.</p>
        </div>
        <q-btn unelevated no-caps icon="person_add" label="Crear usuario" class="create-user-button"
          @click="openCreateDialog" />
      </header>

      <section class="user-stats">
        <article><span class="stat-icon"><q-icon name="groups" /></span><div><small>Usuarios registrados</small><strong>{{ users.length }}</strong></div></article>
        <article><span class="stat-icon active"><q-icon name="verified_user" /></span><div><small>Cuentas activas</small><strong>{{ activeCount }}</strong></div></article>
        <article><span class="stat-icon medical"><q-icon name="medical_services" /></span><div><small>Médicos disponibles</small><strong>{{ dentistCount }}</strong></div></article>
      </section>

      <section class="users-panel">
        <header class="panel-heading">
          <div><div class="eyebrow">Equipo de la clínica</div><h2>Cuentas y permisos</h2>
            <p>Las cuentas médicas activas aparecen en el selector de odontólogo al agendar citas.</p></div>
          <q-badge class="user-count">{{ filteredUsers.length }} usuarios</q-badge>
        </header>

        <div class="user-filters">
          <q-input v-model="search" outlined dense dark clearable label="Buscar por nombre, correo o cargo" class="user-search">
            <template #prepend><q-icon name="search" /></template>
          </q-input>
          <q-select v-model="statusFilter" outlined dense dark emit-value map-options :options="statusOptions"
            label="Estado" class="status-filter" />
        </div>

        <q-table :rows="filteredUsers" :columns="columns" row-key="id" :loading="loading" dark flat
          class="users-table" :rows-per-page-options="[10, 20, 50]" no-data-label="No hay usuarios que mostrar">
          <template #body-cell-name="props">
            <q-td :props="props"><div class="user-name-cell"><span class="user-avatar"><q-icon name="person" /></span>
              <div><strong>{{ props.row.full_name }}</strong><small>Miembro de SmileOS</small></div></div></q-td>
          </template>
          <template #body-cell-email="props"><q-td :props="props" class="email-cell">{{ props.row.email }}</q-td></template>
          <template #body-cell-cargo="props"><q-td :props="props"><q-badge class="cargo-badge" :class="`cargo-${props.row.roles?.[0]}`">{{ props.row.cargo }}</q-badge></q-td></template>
          <template #body-cell-created_at="props"><q-td :props="props" class="date-cell">{{ formatDate(props.row.created_at) }}</q-td></template>
          <template #body-cell-status="props"><q-td :props="props"><span class="user-status" :class="props.row.is_active ? 'is-active' : 'is-inactive'"><i />{{ props.row.is_active ? 'Activo' : 'Inactivo' }}</span></q-td></template>
          <template #body-cell-actions="props">
            <q-td :props="props"><q-btn flat round dense icon="edit" color="cyan-4"
                aria-label="Editar datos del usuario" @click="openEditUser(props.row)">
                <q-tooltip>Editar datos y tratamiento profesional</q-tooltip>
              </q-btn><q-btn v-if="props.row.id !== session.user?.id" flat round dense
                :icon="props.row.is_active ? 'block' : 'check_circle'" :color="props.row.is_active ? 'negative' : 'positive'"
                :aria-label="props.row.is_active ? 'Desactivar usuario' : 'Reactivar usuario'" @click="changeUserStatus(props.row)">
                <q-tooltip>{{ props.row.is_active ? 'Desactivar acceso' : 'Reactivar acceso' }}</q-tooltip>
              </q-btn><span v-else class="self-label">Tu cuenta</span></q-td>
          </template>
        </q-table>
      </section>
    </div>

    <q-dialog v-model="showCreateDialog" persistent>
      <q-card class="create-user-dialog">
        <form @submit.prevent="createUser">
          <header class="dialog-header"><span class="dialog-icon"><q-icon name="person_add" /></span>
            <div><div class="eyebrow">Nuevo acceso</div><h2>Crear usuario</h2><p>La contraseña inicial se entrega al usuario por un canal seguro.</p></div>
            <q-btn flat round dense icon="close" class="dialog-close" aria-label="Cerrar" @click="closeCreateDialog" />
          </header>
          <div class="dialog-fields">
            <q-input v-model="form.firstName" outlined dark required label="Nombres *" autocomplete="given-name" maxlength="60" />
            <q-input v-model="form.lastName" outlined dark required label="Apellidos *" autocomplete="family-name" maxlength="60" />
            <q-input v-model="form.email" outlined dark required type="email" label="Correo electrónico *" autocomplete="email" class="field-full" />
            <q-select v-model="form.role" outlined dark emit-value map-options :options="cargoOptions" label="Cargo *" class="field-full" />
            <q-select v-model="form.gender" outlined dark required emit-value map-options :options="genderOptions"
              label="Género *" class="field-full" />
            <q-input v-model="form.password" outlined dark required :type="showPassword ? 'text' : 'password'" label="Contraseña inicial *" autocomplete="new-password" minlength="10" maxlength="128" />
            <q-input v-model="form.confirmPassword" outlined dark required :type="showPassword ? 'text' : 'password'" label="Confirmar contraseña *" autocomplete="new-password" />
            <q-checkbox v-model="showPassword" label="Mostrar contraseña" color="teal-4" class="field-full password-toggle" />
            <p class="password-note field-full"><q-icon name="info" /> Debe tener entre 10 y 128 caracteres. No se muestra en el listado de usuarios.</p>
          </div>
          <footer class="dialog-footer"><q-btn flat no-caps label="Cancelar" class="secondary-action" @click="closeCreateDialog" />
            <q-btn unelevated no-caps type="submit" icon="person_add" label="Crear usuario" class="create-user-button" :loading="saving" /></footer>
        </form>
      </q-card>
    </q-dialog>

    <q-dialog v-model="showEditDialog" persistent>
      <q-card class="create-user-dialog">
        <form @submit.prevent="saveUserDetails">
          <header class="dialog-header"><span class="dialog-icon"><q-icon name="manage_accounts" /></span>
            <div><div class="eyebrow">Perfil de usuario</div><h2>Editar datos</h2>
              <p>{{ editingUser?.email }}</p></div>
            <q-btn flat round dense icon="close" class="dialog-close" aria-label="Cerrar" @click="closeEditDialog" />
          </header>
          <div class="dialog-fields">
            <q-input v-model="editForm.firstName" outlined dark required label="Nombres *" autocomplete="given-name" />
            <q-input v-model="editForm.lastName" outlined dark required label="Apellidos *" autocomplete="family-name" />
            <q-select v-model="editForm.gender" outlined dark required emit-value map-options :options="genderOptions"
              label="Género *" class="field-full" />
            <p v-if="editingUser?.roles?.includes('odontologo')" class="password-note field-full">
              <q-icon name="info" /> Se mostrará como Dr. o Dra. en las citas según esta selección.
            </p>
          </div>
          <footer class="dialog-footer"><q-btn flat no-caps label="Cancelar" class="secondary-action" @click="closeEditDialog" />
            <q-btn unelevated no-caps type="submit" icon="save" label="Guardar cambios" class="create-user-button" :loading="saving" /></footer>
        </form>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<style scoped>
.users-page { min-height: 100vh; color: #e2e8f0; background: radial-gradient(ellipse at 12% 0, rgba(13, 148, 136, .1), transparent 38%), #080d18; }
.users-shell { max-width: 1440px; margin: 0 auto; }
.users-hero { display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; margin: 12px 0 24px; }
.eyebrow { display: flex; align-items: center; gap: 7px; color: #67e8f9; font-size: 10px; font-weight: 800; letter-spacing: .16em; text-transform: uppercase; }
.users-hero h1 { margin: 8px 0 5px; color: #f8fafc; font-size: clamp(25px, 3vw, 36px); font-weight: 800; letter-spacing: -.04em; }
.users-hero p, .panel-heading p { margin: 0; color: #94a3b8; font-size: 13px; }
.create-user-button { min-height: 42px; padding: 0 17px; border: 1px solid rgba(45, 212, 191, .32); border-radius: 11px; background: linear-gradient(110deg, #0e7490, #0f766e); color: white; font-weight: 700; box-shadow: 0 8px 24px rgba(8, 145, 178, .13); }
.user-stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-bottom: 17px; }
.user-stats article { display: flex; align-items: center; gap: 13px; min-height: 84px; padding: 15px; border: 1px solid rgba(148, 163, 184, .13); border-radius: 14px; background: linear-gradient(145deg, rgba(15, 23, 42, .88), rgba(9, 15, 27, .9)); }
.stat-icon, .user-avatar { display: grid; flex: 0 0 auto; place-items: center; width: 39px; height: 39px; border: 1px solid rgba(34, 211, 238, .2); border-radius: 11px; background: rgba(8, 145, 178, .12); color: #67e8f9; font-size: 19px; }
.stat-icon.active { border-color: rgba(52, 211, 153, .2); background: rgba(16, 185, 129, .1); color: #6ee7b7; }
.stat-icon.medical { border-color: rgba(167, 139, 250, .22); background: rgba(124, 58, 237, .12); color: #c4b5fd; }
.user-stats small { display: block; color: #94a3b8; font-size: 11px; }
.user-stats strong { display: block; margin-top: 3px; color: #f8fafc; font-size: 21px; }
.users-panel { overflow: hidden; border: 1px solid rgba(148, 163, 184, .14); border-radius: 17px; background: rgba(12, 19, 33, .87); box-shadow: 0 20px 55px rgba(0, 0, 0, .15); }
.panel-heading { display: flex; align-items: center; justify-content: space-between; gap: 15px; padding: 20px 21px 17px; border-bottom: 1px solid rgba(148, 163, 184, .1); }
.panel-heading h2 { margin: 5px 0 4px; color: #f1f5f9; font-size: 18px; font-weight: 750; }
.panel-heading p { font-size: 11px; }
.user-count { padding: 6px 9px; border: 1px solid rgba(34, 211, 238, .17); border-radius: 8px; background: rgba(8, 145, 178, .1); color: #a5f3fc; font-size: 10px; }
.user-filters { display: flex; gap: 10px; padding: 15px 20px 5px; }
.user-search { flex: 1; }
.status-filter { width: 190px; }
.users-table { background: transparent; }
.users-table :deep(thead tr th) { color: #94a3b8; font-size: 10px; font-weight: 800; letter-spacing: .09em; text-transform: uppercase; }
.users-table :deep(tbody td) { height: 61px; border-color: rgba(148, 163, 184, .08); color: #cbd5e1; font-size: 12px; }
.user-name-cell { display: flex; align-items: center; gap: 10px; }
.user-avatar { width: 33px; height: 33px; border-radius: 10px; font-size: 16px; }
.user-name-cell strong, .user-name-cell small { display: block; }
.user-name-cell strong { color: #f1f5f9; font-size: 12px; }
.user-name-cell small { margin-top: 3px; color: #64748b; font-size: 9px; }
.email-cell, .date-cell { color: #94a3b8 !important; }
.cargo-badge { padding: 5px 8px; border: 1px solid rgba(34, 211, 238, .2); border-radius: 7px; background: rgba(8, 145, 178, .1); color: #a5f3fc; font-size: 10px; }
.cargo-badge.cargo-odontologo { border-color: rgba(167, 139, 250, .22); background: rgba(124, 58, 237, .1); color: #c4b5fd; }
.cargo-badge.cargo-soporte { border-color: rgba(251, 191, 36, .22); background: rgba(217, 119, 6, .1); color: #fcd34d; }
.cargo-badge.cargo-admin { border-color: rgba(52, 211, 153, .2); background: rgba(16, 185, 129, .09); color: #6ee7b7; }
.user-status { display: inline-flex; align-items: center; gap: 6px; font-size: 10px; }
.user-status i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; box-shadow: 0 0 8px currentColor; }
.is-active { color: #6ee7b7; }
.is-inactive { color: #fca5a5; }
.self-label { color: #64748b; font-size: 9px; }
.create-user-dialog { width: min(620px, 96vw); max-width: 620px; overflow: hidden; border: 1px solid rgba(45, 212, 191, .2); border-radius: 19px; background: #0c1422; color: #e2e8f0; box-shadow: 0 25px 80px rgba(0, 0, 0, .5); }
.dialog-header { display: flex; align-items: center; gap: 13px; padding: 21px 22px 17px; border-bottom: 1px solid rgba(148, 163, 184, .1); }
.dialog-icon { display: grid; flex: 0 0 auto; place-items: center; width: 43px; height: 43px; border: 1px solid rgba(45, 212, 191, .24); border-radius: 13px; background: rgba(13, 148, 136, .12); color: #5eead4; font-size: 21px; }
.dialog-header h2 { margin: 4px 0; color: white; font-size: 19px; font-weight: 800; }
.dialog-header p { margin: 0; color: #94a3b8; font-size: 10px; }
.dialog-close { margin-left: auto; color: #94a3b8; }
.dialog-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; padding: 20px 22px; }
.field-full { grid-column: 1 / -1; }
.password-toggle { margin-top: -6px; color: #94a3b8; }
.password-note { display: flex; align-items: center; gap: 7px; margin: -7px 0 0; color: #94a3b8; font-size: 10px; }
.password-note .q-icon { color: #67e8f9; }
.dialog-footer { display: flex; justify-content: flex-end; gap: 9px; padding: 14px 22px 19px; border-top: 1px solid rgba(148, 163, 184, .1); }
.secondary-action { color: #cbd5e1; }
@media (max-width: 700px) {
  .users-hero { align-items: flex-start; flex-direction: column; }
  .user-stats { grid-template-columns: 1fr; }
  .user-filters { flex-direction: column; padding-inline: 12px; }
  .status-filter { width: 100%; }
  .panel-heading { align-items: flex-start; padding-inline: 14px; }
  .dialog-fields { grid-template-columns: 1fr; padding-inline: 16px; }
  .field-full { grid-column: auto; }
  .dialog-header, .dialog-footer { padding-inline: 16px; }
}
</style>
