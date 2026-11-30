<template>
  <q-page class="users-page futuristic-bg q-pa-md q-pa-lg-lg">
    <section class="page-heading">
      <div>
        <h1>Usuarios</h1>
        <p>Administra quién puede ingresar al sistema y con qué rol.</p>
      </div>
      <q-btn unelevated no-caps icon="person_add" label="Nuevo usuario" class="primary-action" @click="openCreate" />
    </section>

    <section class="users-panel">
      <div class="section-heading">
        <div>
          <div class="eyebrow">Acceso</div>
          <h2>Personal registrado</h2>
        </div>
        <q-badge class="user-count">{{ total }} usuarios</q-badge>
      </div>

      <q-table flat dark :rows="users" :columns="columns" row-key="id" :loading="loading" hide-pagination
        :rows-per-page-options="[0]" no-data-label="Sin usuarios" class="users-table">
        <template #body-cell-roles="props">
          <q-td :props="props">
            <q-badge v-for="role in props.row.roles" :key="role" class="role-badge">{{ roleLabel(role) }}</q-badge>
          </q-td>
        </template>
        <template #body-cell-is_active="props">
          <q-td :props="props">
            <q-badge :class="['status-badge', props.row.is_active ? 'is-active' : 'is-inactive']">
              {{ props.row.is_active ? 'Activo' : 'Inactivo' }}
            </q-badge>
          </q-td>
        </template>
        <template #body-cell-actions="props">
          <q-td :props="props" class="text-right">
            <q-btn flat round dense icon="edit" aria-label="Editar usuario" @click="openEdit(props.row)" />
            <q-btn flat round dense :icon="props.row.is_active ? 'person_off' : 'person'"
              :aria-label="props.row.is_active ? 'Desactivar usuario' : 'Activar usuario'"
              @click="toggleActive(props.row)" />
          </q-td>
        </template>
      </q-table>

      <div v-if="total > perPage" class="pager">
        <q-pagination v-model="page" :max="Math.ceil(total / perPage)" direction-links dark color="amber-5"
          @update:model-value="load" />
      </div>
    </section>

    <q-dialog v-model="dialog">
      <q-card class="user-dialog">
        <header class="dialog-header">
          <div>
            <div class="eyebrow">{{ editing ? 'Edición' : 'Nuevo registro' }}</div>
            <h2>{{ editing ? 'Editar usuario' : 'Nuevo usuario' }}</h2>
          </div>
          <q-btn round flat icon="close" aria-label="Cerrar" v-close-popup />
        </header>
        <q-form class="dialog-body" @submit.prevent="save">
          <q-input v-model="form.full_name" outlined dark label="Nombre completo" maxlength="120"
            :rules="[(v) => !!(v && v.trim()) || 'Obligatorio']" />
          <q-input v-model="form.email" outlined dark label="Correo electrónico" type="email" :disable="editing"
            :rules="[(v) => /^[^@\s]+@[^@\s]+$/.test(v || '') || 'Escriba un correo válido']" />
          <q-input v-if="!editing" v-model="form.password" outlined dark label="Contraseña inicial"
            :type="showPassword ? 'text' : 'password'" hint="Entre 10 y 128 caracteres"
            :rules="[(v) => (v || '').length >= 10 || 'Mínimo 10 caracteres']">
            <template #append>
              <q-icon :name="showPassword ? 'visibility' : 'visibility_off'" class="cursor-pointer"
                @click="showPassword = !showPassword" />
            </template>
          </q-input>
          <q-select v-model="form.roles" outlined dark multiple use-chips label="Roles" :options="roleOptions"
            emit-value map-options :rules="[(v) => (v && v.length > 0) || 'Seleccione al menos un rol']" />
          <div class="dialog-actions">
            <q-btn flat no-caps label="Cancelar" v-close-popup />
            <q-btn unelevated no-caps type="submit" :label="editing ? 'Guardar cambios' : 'Crear usuario'"
              class="primary-action" :loading="saving" />
          </div>
        </q-form>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { api, session } from 'src/services/session'

const $q = useQuasar()

const ROLE_LABELS = { admin: 'Administrador', odontologo: 'Odontólogo', recepcion: 'Recepción' }
const roleLabel = (code) => ROLE_LABELS[code] ?? code
const roleOptions = Object.entries(ROLE_LABELS).map(([value, label]) => ({ value, label }))

const columns = [
  { name: 'full_name', label: 'Nombre', field: 'full_name', align: 'left' },
  { name: 'email', label: 'Correo', field: 'email', align: 'left' },
  { name: 'roles', label: 'Roles', field: 'roles', align: 'left' },
  { name: 'is_active', label: 'Estado', field: 'is_active', align: 'left' },
  { name: 'actions', label: '', field: 'id', align: 'right' },
]

const users = ref([])
const total = ref(0)
const page = ref(1)
const perPage = 20
const loading = ref(false)

const dialog = ref(false)
const saving = ref(false)
const showPassword = ref(false)
const editing = ref(null)
const form = ref({ full_name: '', email: '', password: '', roles: [] })

const fail = (error) => $q.notify({ type: 'negative', message: error?.message ?? 'No se pudo completar la operación.' })

async function load() {
  loading.value = true
  try {
    const result = await api(`/v1/users?page=${page.value}&per_page=${perPage}`)
    users.value = result.items
    total.value = result.total
  } catch (error) {
    fail(error)
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editing.value = null
  form.value = { full_name: '', email: '', password: '', roles: [] }
  showPassword.value = false
  dialog.value = true
}

function openEdit(user) {
  editing.value = user
  form.value = { full_name: user.full_name, email: user.email, password: '', roles: [...user.roles] }
  dialog.value = true
}

async function save() {
  saving.value = true
  try {
    if (editing.value) {
      await api(`/v1/users/${editing.value.id}`, {
        method: 'PATCH',
        body: { full_name: form.value.full_name.trim(), roles: form.value.roles },
      })
      $q.notify({ type: 'positive', message: 'Usuario actualizado.' })
    } else {
      await api('/v1/users', {
        method: 'POST',
        body: {
          email: form.value.email.trim(),
          full_name: form.value.full_name.trim(),
          password: form.value.password,
          roles: form.value.roles,
        },
      })
      $q.notify({ type: 'positive', message: 'Usuario creado.' })
    }
    dialog.value = false
    await load()
  } catch (error) {
    fail(error)
  } finally {
    saving.value = false
  }
}

async function toggleActive(user) {
  if (user.id === session.user?.id && user.is_active) {
    $q.notify({ type: 'warning', message: 'No puede desactivar su propia cuenta.' })
    return
  }
  try {
    await api(`/v1/users/${user.id}/${user.is_active ? 'deactivate' : 'activate'}`, { method: 'POST' })
    await load()
  } catch (error) {
    fail(error)
  }
}

onMounted(load)
</script>

<style scoped>
.users-page {
  min-height: 100%;
  color: #e2e8f0;
}

.page-heading,
.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
}

.page-heading {
  max-width: 1120px;
  margin: 4px auto 24px;
}

.page-heading h1 {
  margin: 3px 0 5px;
  color: #f8fafc;
  font-size: clamp(26px, 4vw, 34px);
  font-weight: 700;
}

.page-heading p {
  margin: 0;
  color: #94a3b8;
  font-size: 13px;
}

.eyebrow {
  color: #67e8f9;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: .18em;
  text-transform: uppercase;
}

.section-heading h2,
.dialog-header h2 {
  margin: 2px 0 0;
  color: #f8fafc;
  font-size: 18px;
  font-weight: 700;
}

.users-panel {
  max-width: 1120px;
  margin: 0 auto;
  padding: 22px;
  border: 1px solid rgba(148, 163, 184, .14);
  border-radius: 20px;
  background: rgba(15, 23, 42, .55);
}

.users-table {
  margin-top: 16px;
  background: transparent;
}

.user-count {
  padding: 6px 10px;
  background: rgba(103, 232, 249, .1);
  color: #67e8f9;
}

.role-badge {
  margin-right: 6px;
  padding: 4px 8px;
  background: rgba(227, 188, 80, .12);
  color: #e3bc50;
}

.status-badge {
  padding: 4px 9px;
}

.status-badge.is-active {
  background: rgba(16, 185, 129, .14);
  color: #34d399;
}

.status-badge.is-inactive {
  background: rgba(248, 113, 113, .14);
  color: #f87171;
}

.primary-action {
  background: linear-gradient(135deg, #e3bc50, #d4a93a);
  color: #1c1a18;
  font-weight: 700;
}

.pager {
  display: flex;
  justify-content: center;
  margin-top: 16px;
}

.user-dialog {
  width: min(520px, 94vw);
  border: 1px solid rgba(148, 163, 184, .18);
  border-radius: 20px;
  background: #151413;
  color: #e2e8f0;
}

.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20px 22px 0;
}

.dialog-body {
  display: grid;
  gap: 8px;
  padding: 18px 22px 22px;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 8px;
}
</style>
