<script setup>
/**
 * Chat de soporte entre cada empresa y CercoApp (el superadministrador).
 *
 * - `modo="empresa"`: la conversación de la empresa de quien entra con CercoApp. No elige empresa:
 *   el servidor la saca de la sesión.
 * - `modo="plataforma"`: la bandeja del superadministrador. A la izquierda, una conversación por
 *   empresa (con los no leídos); a la derecha, la elegida. También puede empezar una conversación
 *   con cualquier empresa, aunque no le haya escrito.
 *
 * Mientras la pantalla está abierta y a la vista se pregunta cada pocos segundos si hay mensajes
 * nuevos; con la pestaña oculta, el sondeo espera.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

import { api } from '@/api/endpoints'
import { fechaCorta, horaCorta } from '@/utils/formato'
import { conAzar, esperarVisible } from '@/utils/sondeo'

const props = defineProps({
  modo: { type: String, default: 'empresa' },
  activa: { type: Boolean, default: true },
})
const emit = defineEmits(['leido'])

const esPlataforma = computed(() => props.modo === 'plataforma')
const LARGO = 4000

const mensajes = ref([])
const conversaciones = ref([])
const empresas = ref([])
const elegida = ref(null)
const texto = ref('')
const cargando = ref(false)
const enviando = ref(false)
const error = ref('')
const filtro = ref('')
const lista = ref(null)
const entrada = ref(null)

const empresaElegida = computed(() => {
  if (!elegida.value) return null
  return (
    conversaciones.value.find((fila) => fila.negocio_id === elegida.value) ||
    (() => {
      const empresa = empresas.value.find((fila) => fila.negocio_id === elegida.value)
      return empresa ? { negocio_id: empresa.negocio_id, empresa: empresa.nombre, ruc: empresa.ruc, telefono: empresa.telefono } : null
    })()
  )
})

const telefonoElegida = computed(
  () => empresas.value.find((fila) => fila.negocio_id === elegida.value)?.telefono || '',
)

/** Conversaciones existentes y, debajo, las empresas que aún no han escrito (para empezar una). */
const filasBandeja = computed(() => {
  const consulta = filtro.value.trim().toLowerCase()
  const coincide = (nombre, ruc) =>
    !consulta || String(nombre || '').toLowerCase().includes(consulta) || String(ruc || '').includes(consulta)
  const conMensajes = conversaciones.value.filter((fila) => coincide(fila.empresa, fila.ruc))
  const ya = new Set(conversaciones.value.map((fila) => fila.negocio_id))
  const sinMensajes = consulta
    ? empresas.value
        .filter((fila) => !ya.has(fila.negocio_id) && coincide(fila.nombre, fila.ruc))
        .map((fila) => ({ negocio_id: fila.negocio_id, empresa: fila.nombre, ruc: fila.ruc, nueva: true }))
    : []
  return [...conMensajes, ...sinMensajes]
})

const totalSinLeer = computed(() => conversaciones.value.reduce((suma, fila) => suma + (fila.sin_leer || 0), 0))

/** Agrupa por día para poner un separador «12 nov.» entre fechas. */
const porDia = computed(() => {
  const grupos = []
  for (const mensaje of mensajes.value) {
    const dia = fechaCorta(mensaje.creado_en)
    const ultimo = grupos[grupos.length - 1]
    if (ultimo && ultimo.dia === dia) ultimo.mensajes.push(mensaje)
    else grupos.push({ dia, mensajes: [mensaje] })
  }
  return grupos
})

function esMio(mensaje) {
  return esPlataforma.value ? mensaje.de_plataforma : !mensaje.de_plataforma
}

function autorDe(mensaje) {
  if (mensaje.de_plataforma) return esPlataforma.value ? 'Tú (CercoApp)' : 'CercoApp'
  return esPlataforma.value ? mensaje.autor || 'La empresa' : mensaje.autor || 'Tu equipo'
}

async function bajarAlFinal() {
  await nextTick()
  if (lista.value) lista.value.scrollTop = lista.value.scrollHeight
}

async function cargarMensajes({ silencioso = false } = {}) {
  if (esPlataforma.value && !elegida.value) return
  if (!silencioso) cargando.value = true
  try {
    const cerca = lista.value
      ? lista.value.scrollHeight - lista.value.scrollTop - lista.value.clientHeight < 80
      : true
    const antes = mensajes.value.length
    const datos = esPlataforma.value
      ? await api.soporteConversacion(elegida.value)
      : await api.soporteMisMensajes()
    mensajes.value = datos.mensajes || []
    error.value = ''
    emit('leido')
    if (!silencioso || (cerca && mensajes.value.length !== antes)) bajarAlFinal()
  } catch (fallo) {
    if (!silencioso) error.value = fallo.message
  } finally {
    cargando.value = false
  }
}

async function cargarBandeja() {
  try {
    const datos = await api.soporteBandeja()
    conversaciones.value = datos.conversaciones || []
  } catch (fallo) {
    error.value = fallo.message
  }
}

async function cargarEmpresas() {
  try {
    const datos = await api.listarEmpresas()
    empresas.value = datos.empresas || []
  } catch {
    /* la bandeja funciona igual sin la lista completa */
  }
}

function abrir(negocioId) {
  elegida.value = negocioId
  mensajes.value = []
  filtro.value = ''
  cargarMensajes().then(() => {
    cargarBandeja()
    entrada.value?.focus()
  })
}

async function enviar() {
  const limpio = texto.value.trim()
  if (!limpio || enviando.value) return
  enviando.value = true
  error.value = ''
  try {
    const nuevo = esPlataforma.value
      ? await api.soporteResponder(elegida.value, limpio)
      : await api.soporteEscribir(limpio)
    mensajes.value = [...mensajes.value, nuevo]
    texto.value = ''
    bajarAlFinal()
    if (esPlataforma.value) cargarBandeja()
  } catch (fallo) {
    error.value = fallo.message
  } finally {
    enviando.value = false
  }
}

function alTeclear(evento) {
  // Enter envía; Shift+Enter hace un salto de línea.
  if (evento.key === 'Enter' && !evento.shiftKey && !evento.isComposing) {
    evento.preventDefault()
    enviar()
  }
}

// --- Sondeo mientras la pantalla está abierta -----------------------------------------------------
let vivo = false
async function sondear() {
  if (vivo) return
  vivo = true
  while (vivo && props.activa) {
    await esperarVisible(conAzar(esPlataforma.value ? 8000 : 10000))
    if (!vivo || !props.activa) break
    if (esPlataforma.value) await cargarBandeja()
    await cargarMensajes({ silencioso: true })
  }
  vivo = false
}

watch(
  () => props.activa,
  (activa) => {
    if (!activa) {
      vivo = false
      return
    }
    if (esPlataforma.value) {
      cargarBandeja()
      if (!empresas.value.length) cargarEmpresas()
    }
    cargarMensajes()
    sondear()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  vivo = false
})
</script>

<template>
  <div :class="['soporte', { 'soporte--plataforma': esPlataforma, 'soporte--con-elegida': elegida }]">
    <!-- Bandeja del superadministrador -->
    <aside v-if="esPlataforma" class="soporte__bandeja" aria-label="Conversaciones con empresas">
      <header class="soporte__bandeja-cabecera">
        <div>
          <h2 class="soporte__titulo">Mensajes de empresas</h2>
          <p class="soporte__sub">
            {{ totalSinLeer ? `${totalSinLeer} sin leer` : 'Todo leído' }} · {{ conversaciones.length }}
            {{ conversaciones.length === 1 ? 'conversación' : 'conversaciones' }}
          </p>
        </div>
      </header>
      <input
        v-model="filtro"
        class="soporte__buscar"
        type="search"
        placeholder="Buscar empresa o RUC para escribirle…"
        aria-label="Buscar empresa"
      />
      <ul class="soporte__conversaciones">
        <li v-for="fila in filasBandeja" :key="fila.negocio_id">
          <button
            type="button"
            :class="['soporte__conversacion', { 'soporte__conversacion--activa': elegida === fila.negocio_id, 'soporte__conversacion--nueva': fila.sin_leer }]"
            @click="abrir(fila.negocio_id)"
          >
            <span class="soporte__avatar" aria-hidden="true">{{ (fila.empresa || '?').trim().charAt(0).toUpperCase() }}</span>
            <span class="soporte__conversacion-cuerpo">
              <span class="soporte__conversacion-fila">
                <strong>{{ fila.empresa }}</strong>
                <small v-if="fila.ultimo_en">{{ fechaCorta(fila.ultimo_en) === fechaCorta(new Date()) ? horaCorta(fila.ultimo_en) : fechaCorta(fila.ultimo_en) }}</small>
              </span>
              <span class="soporte__conversacion-fila">
                <span class="soporte__vista-previa">
                  <template v-if="fila.nueva">Empezar conversación</template>
                  <template v-else>{{ fila.ultimo_de_plataforma ? 'Tú: ' : '' }}{{ fila.ultimo_texto }}</template>
                </span>
                <span v-if="fila.sin_leer" class="soporte__insignia">{{ fila.sin_leer }}</span>
              </span>
            </span>
          </button>
        </li>
        <li v-if="!filasBandeja.length" class="soporte__vacio-lista">
          {{ filtro ? 'Ninguna empresa coincide.' : 'Aún ninguna empresa te ha escrito. Busca una arriba para escribirle tú.' }}
        </li>
      </ul>
    </aside>

    <!-- Conversación -->
    <section class="soporte__chat" aria-label="Conversación">
      <header class="soporte__chat-cabecera">
        <button
          v-if="esPlataforma && elegida"
          type="button"
          class="soporte__volver"
          aria-label="Volver a la lista"
          @click="elegida = null"
        >
          ←
        </button>
        <template v-if="esPlataforma">
          <div v-if="empresaElegida" class="soporte__quien">
            <span class="soporte__avatar" aria-hidden="true">{{ (empresaElegida.empresa || '?').trim().charAt(0).toUpperCase() }}</span>
            <div>
              <strong>{{ empresaElegida.empresa }}</strong>
              <small>
                <template v-if="empresaElegida.ruc">RUC {{ empresaElegida.ruc }}</template>
                <template v-if="telefonoElegida"> · <a :href="`tel:${telefonoElegida}`">{{ telefonoElegida }}</a></template>
              </small>
            </div>
          </div>
          <p v-else class="soporte__sub">Elige una conversación de la lista.</p>
        </template>
        <div v-else class="soporte__quien">
          <span class="soporte__avatar soporte__avatar--marca" aria-hidden="true">
            <img src="/logo-cercoapp.png" alt="" width="22" height="22" />
          </span>
          <div>
            <strong>Soporte de CercoApp</strong>
            <small>Escríbenos dudas, problemas o sugerencias. Solo tu empresa y CercoApp ven esta conversación.</small>
          </div>
        </div>
      </header>

      <div v-if="!esPlataforma || elegida" ref="lista" class="soporte__mensajes" aria-live="polite">
        <p v-if="cargando && !mensajes.length" class="soporte__estado">Cargando…</p>
        <div v-else-if="!mensajes.length" class="soporte__bienvenida">
          <p v-if="esPlataforma">Todavía no hay mensajes con esta empresa. Escríbele el primero.</p>
          <template v-else>
            <p><strong>¿En qué te ayudamos?</strong></p>
            <p>Cuéntanos qué pasa y te respondemos por aquí. Si es un error, dinos en qué pantalla estabas.</p>
          </template>
        </div>
        <template v-for="grupo in porDia" :key="grupo.dia">
          <p class="soporte__dia"><span>{{ grupo.dia }}</span></p>
          <div
            v-for="mensaje in grupo.mensajes"
            :key="mensaje.id"
            :class="['soporte__burbuja', esMio(mensaje) ? 'soporte__burbuja--mia' : 'soporte__burbuja--suya']"
          >
            <small v-if="!esMio(mensaje)" class="soporte__autor">{{ autorDe(mensaje) }}</small>
            <p>{{ mensaje.texto }}</p>
            <small class="soporte__hora">
              {{ horaCorta(mensaje.creado_en) }}
              <span v-if="esMio(mensaje)" :title="mensaje.leido_en ? 'Leído' : 'Enviado'">{{ mensaje.leido_en ? '✓✓' : '✓' }}</span>
            </small>
          </div>
        </template>
      </div>

      <p v-if="error" class="soporte__error" role="alert">{{ error }}</p>

      <form v-if="!esPlataforma || elegida" class="soporte__escribir" @submit.prevent="enviar">
        <textarea
          ref="entrada"
          v-model="texto"
          rows="1"
          :maxlength="LARGO"
          :placeholder="esPlataforma ? 'Responde a la empresa…' : 'Escribe tu mensaje…'"
          aria-label="Mensaje"
          @keydown="alTeclear"
        ></textarea>
        <button type="submit" class="boton boton--principal" :disabled="enviando || !texto.trim()">
          {{ enviando ? 'Enviando…' : 'Enviar' }}
        </button>
      </form>
    </section>
  </div>
</template>

<style scoped>
.soporte {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  height: min(720px, calc(100vh - 170px));
  min-height: 460px;
  overflow: hidden;
  border: 1px solid var(--borde);
  border-radius: var(--r-3);
  background: var(--superficie);
}
.soporte--plataforma { grid-template-columns: minmax(260px, 340px) minmax(0, 1fr); }

/* Bandeja */
.soporte__bandeja { display: flex; flex-direction: column; min-height: 0; border-right: 1px solid var(--borde); background: var(--superficie-2); }
.soporte__bandeja-cabecera { padding: var(--e-4) var(--e-4) var(--e-2); }
.soporte__titulo { font-size: var(--t-md); font-weight: 700; }
.soporte__sub { color: var(--texto-tenue); font-size: var(--t-xs); }
.soporte__buscar { margin: 0 var(--e-3) var(--e-2); }
.soporte__conversaciones { flex: 1; overflow-y: auto; margin: 0; padding: 0 var(--e-2) var(--e-2); list-style: none; }
.soporte__conversacion { display: flex; gap: var(--e-3); width: 100%; padding: var(--e-3); border: 0; border-radius: var(--r-2); background: none; color: var(--texto); text-align: left; cursor: pointer; }
.soporte__conversacion:hover { background: var(--superficie-3); }
.soporte__conversacion--activa { background: var(--acento-tenue); box-shadow: inset 3px 0 0 var(--acento); }
.soporte__conversacion--nueva strong { font-weight: 750; }
.soporte__conversacion-cuerpo { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.soporte__conversacion-fila { display: flex; align-items: center; justify-content: space-between; gap: var(--e-2); min-width: 0; }
.soporte__conversacion-fila strong { overflow: hidden; font-size: var(--t-sm); text-overflow: ellipsis; white-space: nowrap; }
.soporte__conversacion-fila small { flex: none; color: var(--texto-tenue); font-size: var(--t-xs); }
.soporte__vista-previa { overflow: hidden; color: var(--texto-suave); font-size: var(--t-xs); text-overflow: ellipsis; white-space: nowrap; }
.soporte__insignia { flex: none; min-width: 20px; padding: 1px 6px; border-radius: var(--r-redondo); background: var(--acento); color: #fff; font-size: 0.7rem; font-weight: 700; text-align: center; }
.soporte__vacio-lista { padding: var(--e-4); color: var(--texto-tenue); font-size: var(--t-sm); line-height: 1.5; }
.soporte__avatar { display: grid; flex: none; place-items: center; width: 38px; height: 38px; border-radius: 50%; background: var(--acento-suave); color: var(--acento-fuerte); font-weight: 700; }
.soporte__avatar--marca { background: var(--superficie-2); }
.soporte__avatar--marca img { border-radius: 50%; }

/* Conversación */
.soporte__chat { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.soporte__chat-cabecera { display: flex; align-items: center; gap: var(--e-3); min-height: 64px; padding: var(--e-3) var(--e-4); border-bottom: 1px solid var(--borde); }
.soporte__quien { display: flex; align-items: center; gap: var(--e-3); min-width: 0; }
.soporte__quien div { display: flex; flex-direction: column; min-width: 0; }
.soporte__quien small { color: var(--texto-tenue); font-size: var(--t-xs); line-height: 1.4; }
.soporte__quien a { color: var(--acento); }
.soporte__volver { display: none; width: 34px; height: 34px; border: 0; border-radius: 50%; background: none; color: var(--texto); font-size: 18px; cursor: pointer; }
.soporte__volver:hover { background: var(--superficie-2); }
.soporte__mensajes { display: flex; flex: 1; flex-direction: column; gap: 6px; overflow-y: auto; padding: var(--e-4); background: var(--superficie-2); }
.soporte__estado { color: var(--texto-tenue); font-size: var(--t-sm); text-align: center; }
.soporte__bienvenida { margin: auto; max-width: 42ch; color: var(--texto-suave); font-size: var(--t-sm); line-height: 1.55; text-align: center; }
.soporte__bienvenida p + p { margin-top: 6px; }
.soporte__dia { display: flex; justify-content: center; margin: var(--e-3) 0 var(--e-1); }
.soporte__dia span { padding: 2px 10px; border-radius: var(--r-redondo); background: var(--superficie-3); color: var(--texto-tenue); font-size: 0.7rem; font-weight: 600; }
.soporte__burbuja { display: flex; flex-direction: column; gap: 2px; max-width: min(78%, 560px); padding: 8px 12px 6px; border-radius: 14px; font-size: var(--t-sm); line-height: 1.5; box-shadow: var(--sombra-1); }
.soporte__burbuja p { white-space: pre-wrap; overflow-wrap: anywhere; }
.soporte__burbuja--mia { align-self: flex-end; border-bottom-right-radius: 4px; background: var(--acento); color: #fff; }
.soporte__burbuja--suya { align-self: flex-start; border: 1px solid var(--borde); border-bottom-left-radius: 4px; background: var(--superficie); color: var(--texto); }
.soporte__autor { color: var(--acento-fuerte); font-size: 0.7rem; font-weight: 650; }
.soporte__hora { align-self: flex-end; font-size: 0.65rem; opacity: 0.75; font-variant-numeric: tabular-nums; }
.soporte__error { padding: var(--e-2) var(--e-4); background: var(--error-suave); color: var(--error); font-size: var(--t-sm); }
.soporte__escribir { display: flex; align-items: flex-end; gap: var(--e-2); padding: var(--e-3); border-top: 1px solid var(--borde); background: var(--superficie); }
.soporte__escribir textarea { flex: 1; min-height: 42px; max-height: 160px; resize: vertical; field-sizing: content; }

/* Móvil y tableta: o la lista o la conversación. */
@media (max-width: 800px) {
  .soporte { height: calc(100vh - 150px); }
  .soporte--plataforma { grid-template-columns: minmax(0, 1fr); }
  .soporte--plataforma .soporte__chat { display: none; }
  .soporte--plataforma.soporte--con-elegida .soporte__bandeja { display: none; }
  .soporte--plataforma.soporte--con-elegida .soporte__chat { display: flex; }
  .soporte__volver { display: grid; place-items: center; }
}
</style>
