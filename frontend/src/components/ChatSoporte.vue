<script setup>
/**
 * Chat de soporte entre cada empresa y CercoApp (el superadministrador), en vivo.
 *
 * - `modo="empresa"`: la conversación de la empresa de quien entra con CercoApp. No elige empresa:
 *   el servidor la saca de la sesión.
 * - `modo="plataforma"`: la bandeja del superadministrador. A la izquierda, una conversación por
 *   empresa (con los no leídos); a la derecha, la elegida. También puede escribirle primero a
 *   cualquier empresa.
 *
 * En vivo: con la pantalla abierta queda una petición «esperando» (`/v1/soporte/esperar`) que el
 * servidor contesta en cuanto llega un mensaje, se lee uno o la otra parte escribe. Entonces se
 * releen los mensajes. Con la pestaña oculta la espera se pausa.
 *
 * Lo que se envía aparece al instante con un reloj y pasa a ✓ cuando el servidor lo guarda, y a ✓✓
 * cuando la otra parte lo lee.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

import { api } from '@/api/endpoints'
import { fechaCorta, horaCorta } from '@/utils/formato'
import { hastaQueSeVea } from '@/utils/sondeo'
import { activar as activarNotificaciones, estadoActual as estadoNotificaciones } from '@/utils/notificaciones'
import { sonarMensaje } from '@/utils/sonido'

const props = defineProps({
  modo: { type: String, default: 'empresa' },
  activa: { type: Boolean, default: true },
})
const emit = defineEmits(['leido'])

const esPlataforma = computed(() => props.modo === 'plataforma')
const LARGO = 4000

const mensajes = ref([])
const pendientes = ref([])
const conversaciones = ref([])
const empresas = ref([])
const elegida = ref(null)
const texto = ref('')
const cargando = ref(false)
const error = ref('')
const filtro = ref('')
const escribeElOtro = ref(false)
const lista = ref(null)
// ¿Ofrecer activar las notificaciones? Solo si el navegador las admite, no están activas y la
// persona no las bloqueó (en ese caso, pedirlas no haría nada).
const ofrecerAvisos = ref(false)
const activandoAvisos = ref(false)
estadoNotificaciones()
  .then((estado) => { ofrecerAvisos.value = estado.soporte && !estado.suscrito && estado.permiso !== 'denied' })
  .catch(() => {})
async function activarAvisos() {
  activandoAvisos.value = true
  try {
    await activarNotificaciones()
    ofrecerAvisos.value = false
  } catch (fallo) {
    error.value = fallo.message
  } finally {
    activandoAvisos.value = false
  }
}
const entrada = ref(null)

const empresaElegida = computed(() => {
  if (!elegida.value) return null
  const conversacion = conversaciones.value.find((fila) => fila.negocio_id === elegida.value)
  const empresa = empresas.value.find((fila) => fila.negocio_id === elegida.value)
  return {
    nombre: conversacion?.empresa || empresa?.nombre || 'Empresa',
    ruc: conversacion?.ruc || empresa?.ruc || '',
    telefono: empresa?.telefono || '',
  }
})

/** Conversaciones existentes y, al buscar, las empresas que aún no han escrito (para empezar una). */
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

/** Mensajes guardados + los que se están enviando, agrupados por día. */
const porDia = computed(() => {
  const grupos = []
  for (const mensaje of [...mensajes.value, ...pendientes.value]) {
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
  if (mensaje.de_plataforma) return 'CercoApp'
  return esPlataforma.value ? mensaje.autor || 'La empresa' : mensaje.autor || 'Tu equipo'
}

function horaBandeja(valor) {
  return fechaCorta(valor) === fechaCorta(new Date()) ? horaCorta(valor) : fechaCorta(valor)
}

function inicial(nombre) {
  return (nombre || '?').trim().charAt(0).toUpperCase()
}

function cercaDelFinal() {
  const caja = lista.value
  return !caja || caja.scrollHeight - caja.scrollTop - caja.clientHeight < 120
}

async function bajarAlFinal() {
  await nextTick()
  if (lista.value) lista.value.scrollTop = lista.value.scrollHeight
}

// --- Cargar ---------------------------------------------------------------------------------------

async function cargarMensajes({ silencioso = false } = {}) {
  if (esPlataforma.value && !elegida.value) return
  const destino = elegida.value
  if (!silencioso) cargando.value = true
  try {
    const estabaAbajo = cercaDelFinal()
    const vistos = new Set(mensajes.value.map((mensaje) => mensaje.id))
    const datos = esPlataforma.value ? await api.soporteConversacion(destino) : await api.soporteMisMensajes()
    if (esPlataforma.value && elegida.value !== destino) return
    const nuevos = datos.mensajes || []
    const llegaronDelOtro = silencioso && nuevos.some((mensaje) => !vistos.has(mensaje.id) && !esMio(mensaje))
    mensajes.value = nuevos
    error.value = ''
    emit('leido')
    if (llegaronDelOtro) {
      escribeElOtro.value = false
      sonarMensaje()
    }
    if (!silencioso || estabaAbajo) bajarAlFinal()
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
  if (elegida.value === negocioId) return
  elegida.value = negocioId
  mensajes.value = []
  pendientes.value = []
  escribeElOtro.value = false
  filtro.value = ''
  version = ''
  reiniciarEspera()
  cargarMensajes().then(() => {
    cargarBandeja()
    entrada.value?.focus()
  })
}

// --- Enviar ---------------------------------------------------------------------------------------

let contadorTemporal = 0
async function enviar(reintento = null) {
  const limpio = reintento ? reintento.texto : texto.value.trim()
  if (!limpio) return
  const destino = elegida.value
  const temporal = reintento || {
    id: `temporal-${++contadorTemporal}`,
    texto: limpio,
    de_plataforma: esPlataforma.value,
    creado_en: new Date().toISOString(),
  }
  // Los pendientes se buscan siempre por `id`: Vue guarda en la lista una versión reactiva del
  // objeto, así que compararlo con el original (`!==`) nunca coincide y el temporal se quedaba
  // duplicado junto al mensaje ya guardado.
  const idTemporal = temporal.id
  const actualizar = (cambios) => {
    pendientes.value = pendientes.value.map((mensaje) =>
      mensaje.id === idTemporal ? { ...mensaje, ...cambios } : mensaje,
    )
  }
  if (!reintento) {
    pendientes.value = [...pendientes.value, { ...temporal, estado: 'enviando' }]
    texto.value = ''
    ajustarAltura()
  } else {
    actualizar({ estado: 'enviando', motivo: '' })
  }
  bajarAlFinal()
  try {
    const guardado = esPlataforma.value
      ? await api.soporteResponder(destino, limpio)
      : await api.soporteEscribir(limpio)
    pendientes.value = pendientes.value.filter((mensaje) => mensaje.id !== idTemporal)
    if (!mensajes.value.some((mensaje) => mensaje.id === guardado.id)) {
      mensajes.value = [...mensajes.value, guardado]
    }
    error.value = ''
    if (esPlataforma.value) cargarBandeja()
  } catch (fallo) {
    actualizar({ estado: 'fallo', motivo: fallo.message })
  }
}

function descartar(mensaje) {
  pendientes.value = pendientes.value.filter((pendiente) => pendiente.id !== mensaje.id)
}

// --- «Escribiendo…» -------------------------------------------------------------------------------

let ultimoTecleo = 0
function alEscribir() {
  ajustarAltura()
  const ahora = Date.now()
  if (!texto.value.trim() || ahora - ultimoTecleo < 3000) return
  ultimoTecleo = ahora
  api.soporteEscribiendo(esPlataforma.value ? elegida.value : null).catch(() => {})
}

function alTeclear(evento) {
  // Enter envía; Shift+Enter hace un salto de línea (como en WhatsApp Web).
  if (evento.key === 'Enter' && !evento.shiftKey && !evento.isComposing) {
    evento.preventDefault()
    enviar()
  }
}

function ajustarAltura() {
  nextTick(() => {
    const caja = entrada.value
    if (!caja) return
    caja.style.height = 'auto'
    caja.style.height = `${Math.min(caja.scrollHeight, 160)}px`
  })
}

// --- En vivo --------------------------------------------------------------------------------------

let version = ''
let vivo = false
let generacion = 0

function reiniciarEspera() {
  generacion += 1
  vivo = false
  if (props.activa) escuchar()
}

async function escuchar() {
  if (vivo) return
  vivo = true
  const mia = generacion
  let fallos = 0
  while (vivo && props.activa && mia === generacion) {
    await hastaQueSeVea()
    if (!vivo || mia !== generacion) break
    try {
      const respuesta = await api.soporteEsperar({
        version,
        escribiendo: escribeElOtro.value,
        negocioId: esPlataforma.value ? elegida.value : null,
      })
      if (!vivo || mia !== generacion) break
      fallos = 0
      const primera = version === ''
      version = respuesta.version
      escribeElOtro.value = Boolean(respuesta.escribiendo)
      if (escribeElOtro.value && cercaDelFinal()) bajarAlFinal()
      if (respuesta.cambio && !primera) {
        if (esPlataforma.value) cargarBandeja()
        await cargarMensajes({ silencioso: true })
      }
    } catch {
      // Sin red o servidor reiniciándose: se espera un poco más cada vez y se vuelve a intentar.
      fallos += 1
      await new Promise((resolver) => setTimeout(resolver, Math.min(30000, 2000 * fallos)))
    }
  }
  if (mia === generacion) vivo = false
}

watch(
  () => props.activa,
  (activa) => {
    if (!activa) {
      generacion += 1
      vivo = false
      return
    }
    if (esPlataforma.value) {
      cargarBandeja()
      if (!empresas.value.length) cargarEmpresas()
    }
    cargarMensajes()
    version = ''
    escuchar()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  generacion += 1
  vivo = false
})
</script>

<template>
  <div :class="['soporte', { 'soporte--plataforma': esPlataforma, 'soporte--con-elegida': elegida }]">
    <!-- Bandeja del superadministrador -->
    <aside v-if="esPlataforma" class="soporte__bandeja" aria-label="Conversaciones con empresas">
      <header class="soporte__bandeja-cabecera">
        <h2 class="soporte__titulo">Mensajes de empresas</h2>
        <p class="soporte__sub">
          <span v-if="totalSinLeer" class="soporte__sub-nuevos">{{ totalSinLeer }} sin leer</span>
          <template v-else>Todo leído</template>
          · {{ conversaciones.length }} {{ conversaciones.length === 1 ? 'conversación' : 'conversaciones' }}
        </p>
      </header>
      <div class="soporte__buscar">
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
        <input v-model="filtro" type="search" placeholder="Buscar o empezar un chat (nombre o RUC)" aria-label="Buscar empresa" />
      </div>
      <ul class="soporte__conversaciones">
        <li v-for="fila in filasBandeja" :key="fila.negocio_id">
          <button
            type="button"
            :class="[
              'soporte__conversacion',
              { 'soporte__conversacion--activa': elegida === fila.negocio_id, 'soporte__conversacion--nueva': fila.sin_leer },
            ]"
            @click="abrir(fila.negocio_id)"
          >
            <span class="soporte__avatar" aria-hidden="true">{{ inicial(fila.empresa) }}</span>
            <span class="soporte__conversacion-cuerpo">
              <span class="soporte__conversacion-fila">
                <strong>{{ fila.empresa }}</strong>
                <small v-if="fila.ultimo_en" :class="{ 'soporte__hora-nueva': fila.sin_leer }">{{ horaBandeja(fila.ultimo_en) }}</small>
              </span>
              <span class="soporte__conversacion-fila">
                <span class="soporte__vista-previa">
                  <template v-if="fila.nueva">Escribirle a esta empresa</template>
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
        <button v-if="esPlataforma && elegida" type="button" class="soporte__volver" aria-label="Volver a la lista" @click="elegida = null">
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6" /></svg>
        </button>
        <template v-if="esPlataforma">
          <div v-if="empresaElegida" class="soporte__quien">
            <span class="soporte__avatar" aria-hidden="true">{{ inicial(empresaElegida.nombre) }}</span>
            <div>
              <strong>{{ empresaElegida.nombre }}</strong>
              <small v-if="escribeElOtro" class="soporte__escribe-texto">escribiendo…</small>
              <small v-else>
                <template v-if="empresaElegida.ruc">RUC {{ empresaElegida.ruc }}</template>
                <template v-if="empresaElegida.telefono">
                  · <a :href="`tel:${empresaElegida.telefono}`">{{ empresaElegida.telefono }}</a>
                </template>
              </small>
            </div>
          </div>
        </template>
        <div v-else class="soporte__quien">
          <span class="soporte__avatar soporte__avatar--marca" aria-hidden="true">
            <img src="/logo-cercoapp.png" alt="" width="24" height="24" />
          </span>
          <div>
            <strong>Soporte CercoApp</strong>
            <small v-if="escribeElOtro" class="soporte__escribe-texto">escribiendo…</small>
            <small v-else>Te respondemos por aquí. Solo tu empresa y CercoApp ven este chat.</small>
          </div>
        </div>
        <button v-if="ofrecerAvisos" type="button" class="soporte__activar-avisos" :disabled="activandoAvisos" @click="activarAvisos">
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
          {{ activandoAvisos ? 'Activando…' : 'Avisarme de respuestas' }}
        </button>
      </header>

      <div v-if="esPlataforma && !elegida" class="soporte__nada">
        <svg viewBox="0 0 24 24" width="44" height="44" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" /></svg>
        <p><strong>Elige una conversación</strong></p>
        <p>O busca una empresa a la izquierda para escribirle.</p>
      </div>

      <div v-else ref="lista" class="soporte__mensajes" aria-live="polite">
        <p v-if="cargando && !mensajes.length" class="soporte__estado">Cargando…</p>
        <div v-else-if="!mensajes.length && !pendientes.length" class="soporte__bienvenida">
          <p v-if="esPlataforma">Todavía no hay mensajes con esta empresa. Escríbele el primero.</p>
          <template v-else>
            <p><strong>¡Hola! ¿En qué te ayudamos?</strong></p>
            <p>Escríbenos tu duda, un problema o una sugerencia. Si es un error, cuéntanos en qué pantalla estabas.</p>
          </template>
        </div>
        <template v-for="grupo in porDia" :key="grupo.dia">
          <p class="soporte__dia"><span>{{ grupo.dia === fechaCorta(new Date()) ? 'Hoy' : grupo.dia }}</span></p>
          <div
            v-for="mensaje in grupo.mensajes"
            :key="mensaje.id"
            :class="[
              'soporte__burbuja',
              esMio(mensaje) ? 'soporte__burbuja--mia' : 'soporte__burbuja--suya',
              { 'soporte__burbuja--fallo': mensaje.estado === 'fallo' },
            ]"
          >
            <small v-if="!esMio(mensaje)" class="soporte__autor">{{ autorDe(mensaje) }}</small>
            <p>{{ mensaje.texto }}</p>
            <span class="soporte__meta">
              {{ horaCorta(mensaje.creado_en) }}
              <template v-if="esMio(mensaje)">
                <svg v-if="mensaje.estado === 'enviando'" class="soporte__marca" viewBox="0 0 16 16" width="13" height="13" aria-label="Enviando" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="8" cy="8" r="6" /><path d="M8 5v3l2 1.5" /></svg>
                <span v-else-if="mensaje.estado === 'fallo'" class="soporte__marca" aria-label="No enviado">!</span>
                <svg v-else :class="['soporte__marca', { 'soporte__marca--leido': mensaje.leido_en }]" viewBox="0 0 20 12" width="18" height="12" :aria-label="mensaje.leido_en ? 'Leído' : 'Enviado'" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M1 6.5 4.5 10 11 2" />
                  <path v-if="mensaje.leido_en" d="M8 9.5 8.5 10 15 2" />
                </svg>
              </template>
            </span>
            <span v-if="mensaje.estado === 'fallo'" class="soporte__fallo">
              No se envió{{ mensaje.motivo ? `: ${mensaje.motivo}` : '' }}.
              <button type="button" @click="enviar(mensaje)">Reintentar</button>
              <button type="button" @click="descartar(mensaje)">Descartar</button>
            </span>
          </div>
        </template>
        <div v-if="escribeElOtro" class="soporte__burbuja soporte__burbuja--suya soporte__escribiendo" aria-label="Escribiendo">
          <span></span><span></span><span></span>
        </div>
      </div>

      <p v-if="error" class="soporte__error" role="alert">{{ error }}</p>

      <form v-if="!esPlataforma || elegida" class="soporte__escribir" @submit.prevent="enviar()">
        <textarea
          ref="entrada"
          v-model="texto"
          rows="1"
          :maxlength="LARGO"
          :placeholder="esPlataforma ? 'Escribe una respuesta' : 'Escribe un mensaje'"
          aria-label="Mensaje"
          @input="alEscribir"
          @keydown="alTeclear"
        ></textarea>
        <button type="submit" class="soporte__enviar" :disabled="!texto.trim()" aria-label="Enviar">
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="currentColor"><path d="M3.4 20.4 21 12 3.4 3.6 3.4 10l12.6 2-12.6 2z" /></svg>
        </button>
      </form>
    </section>
  </div>
</template>

<style scoped>
.soporte {
  --chat-fondo: color-mix(in srgb, var(--acento) 5%, var(--superficie-2));
  --chat-mia: color-mix(in srgb, var(--acento) 16%, var(--superficie));
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  height: min(760px, calc(100vh - 150px));
  min-height: 480px;
  overflow: hidden;
  border: 1px solid var(--borde);
  border-radius: var(--r-3);
  background: var(--superficie);
  box-shadow: var(--sombra-1);
}
.soporte--plataforma { grid-template-columns: minmax(280px, 360px) minmax(0, 1fr); }

/* Bandeja */
.soporte__bandeja { display: flex; flex-direction: column; min-height: 0; border-right: 1px solid var(--borde); background: var(--superficie); }
.soporte__bandeja-cabecera { padding: var(--e-4) var(--e-4) var(--e-2); }
.soporte__titulo { font-size: var(--t-lg); font-weight: 700; }
.soporte__sub { margin-top: 2px; color: var(--texto-tenue); font-size: var(--t-xs); }
.soporte__sub-nuevos { color: var(--acento); font-weight: 700; }
.soporte__buscar { display: flex; align-items: center; gap: var(--e-2); margin: var(--e-1) var(--e-3) var(--e-2); padding: 0 var(--e-3); border-radius: var(--r-redondo); background: var(--superficie-2); color: var(--texto-tenue); }
.soporte__buscar input { flex: 1; min-width: 0; padding: 9px 0; border: 0; background: none; box-shadow: none; outline: none; }
.soporte__conversaciones { flex: 1; overflow-y: auto; margin: 0; padding: 0 0 var(--e-2); list-style: none; }
.soporte__conversacion { display: flex; gap: var(--e-3); width: 100%; padding: 10px var(--e-4); border: 0; border-bottom: 1px solid color-mix(in srgb, var(--borde) 60%, transparent); background: none; color: var(--texto); text-align: left; cursor: pointer; }
.soporte__conversacion:hover { background: var(--superficie-2); }
.soporte__conversacion--activa { background: var(--superficie-3); }
.soporte__conversacion--nueva strong { font-weight: 750; }
.soporte__conversacion--nueva .soporte__vista-previa { color: var(--texto); }
.soporte__conversacion-cuerpo { display: flex; flex: 1; flex-direction: column; justify-content: center; gap: 3px; min-width: 0; }
.soporte__conversacion-fila { display: flex; align-items: center; justify-content: space-between; gap: var(--e-2); min-width: 0; }
.soporte__conversacion-fila strong { overflow: hidden; font-size: var(--t-sm); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.soporte__conversacion-fila small { flex: none; color: var(--texto-tenue); font-size: 0.7rem; }
.soporte__hora-nueva { color: var(--acento) !important; font-weight: 700; }
.soporte__vista-previa { overflow: hidden; color: var(--texto-tenue); font-size: var(--t-xs); text-overflow: ellipsis; white-space: nowrap; }
.soporte__insignia { flex: none; min-width: 20px; height: 20px; padding: 0 6px; border-radius: var(--r-redondo); background: var(--acento); color: #fff; font-size: 0.7rem; font-weight: 700; line-height: 20px; text-align: center; }
.soporte__vacio-lista { padding: var(--e-5) var(--e-4); color: var(--texto-tenue); font-size: var(--t-sm); line-height: 1.5; text-align: center; }
.soporte__avatar { display: grid; flex: none; place-items: center; width: 44px; height: 44px; border-radius: 50%; background: var(--acento-suave); color: var(--acento-fuerte); font-size: var(--t-md); font-weight: 700; }
.soporte__avatar--marca { background: var(--superficie-2); }
.soporte__avatar--marca img { border-radius: 50%; }

/* Conversación */
.soporte__chat { display: flex; flex-direction: column; min-width: 0; min-height: 0; background: var(--chat-fondo); }
.soporte__chat-cabecera { display: flex; align-items: center; gap: var(--e-2); min-height: 62px; padding: var(--e-2) var(--e-4); border-bottom: 1px solid var(--borde); background: var(--superficie); }
.soporte__quien { display: flex; align-items: center; gap: var(--e-3); min-width: 0; }
.soporte__quien .soporte__avatar { width: 40px; height: 40px; }
.soporte__quien div { display: flex; flex-direction: column; min-width: 0; }
.soporte__quien strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.soporte__quien small { overflow: hidden; color: var(--texto-tenue); font-size: var(--t-xs); text-overflow: ellipsis; white-space: nowrap; }
.soporte__quien a { color: var(--acento); }
.soporte__escribe-texto { color: var(--ok) !important; font-weight: 600; }
.soporte__activar-avisos { display: inline-flex; flex: none; align-items: center; gap: 6px; margin-left: auto; padding: 6px 12px; border: 1px solid var(--acento-suave); border-radius: var(--r-redondo); background: var(--acento-tenue); color: var(--acento-fuerte); font-size: var(--t-xs); font-weight: 650; cursor: pointer; }
.soporte__activar-avisos:hover:not(:disabled) { background: var(--acento-suave); }
.soporte__volver { display: none; place-items: center; width: 36px; height: 36px; border: 0; border-radius: 50%; background: none; color: var(--texto); cursor: pointer; }
.soporte__volver:hover { background: var(--superficie-2); }
.soporte__nada { display: flex; flex: 1; flex-direction: column; align-items: center; justify-content: center; gap: 4px; color: var(--texto-tenue); font-size: var(--t-sm); text-align: center; }
.soporte__nada svg { margin-bottom: var(--e-2); color: var(--borde-fuerte); }
.soporte__nada strong { color: var(--texto-suave); }
.soporte__mensajes { display: flex; flex: 1; flex-direction: column; gap: 3px; overflow-y: auto; padding: var(--e-3) clamp(12px, 5%, 64px) var(--e-4); scroll-behavior: smooth; }
.soporte__estado { margin: auto; color: var(--texto-tenue); font-size: var(--t-sm); }
.soporte__bienvenida { margin: auto; max-width: 44ch; padding: var(--e-4) var(--e-5); border-radius: var(--r-3); background: var(--superficie); color: var(--texto-suave); font-size: var(--t-sm); line-height: 1.55; text-align: center; box-shadow: var(--sombra-1); }
.soporte__bienvenida p + p { margin-top: 6px; }
.soporte__dia { position: sticky; top: 0; z-index: 1; display: flex; justify-content: center; margin: var(--e-3) 0 var(--e-2); pointer-events: none; }
.soporte__dia span { padding: 4px 12px; border-radius: var(--r-2); background: var(--superficie); color: var(--texto-suave); font-size: 0.7rem; font-weight: 600; box-shadow: var(--sombra-1); }
.soporte__burbuja { position: relative; display: flex; flex-direction: column; max-width: min(75%, 540px); padding: 6px 10px 4px; border-radius: 10px; font-size: var(--t-sm); line-height: 1.45; box-shadow: 0 1px 0.5px rgb(0 0 0 / 10%); animation: entra-burbuja 160ms ease-out both; }
.soporte__burbuja p { white-space: pre-wrap; overflow-wrap: anywhere; }
.soporte__burbuja--mia { align-self: flex-end; border-top-right-radius: 3px; background: var(--chat-mia); color: var(--texto); }
.soporte__burbuja--suya { align-self: flex-start; border-top-left-radius: 3px; background: var(--superficie); color: var(--texto); }
.soporte__burbuja--fallo { outline: 1px solid var(--error); }
.soporte__autor { margin-bottom: 1px; color: var(--acento-fuerte); font-size: 0.72rem; font-weight: 650; }
.soporte__meta { display: inline-flex; align-items: center; align-self: flex-end; gap: 3px; margin-top: 1px; color: var(--texto-tenue); font-size: 0.66rem; font-variant-numeric: tabular-nums; }
.soporte__marca { color: var(--texto-tenue); }
.soporte__marca--leido { color: #34b7f1; }
.soporte__fallo { margin-top: 4px; color: var(--error); font-size: 0.72rem; }
.soporte__fallo button { margin-left: 6px; padding: 0; border: 0; background: none; color: var(--acento); font: inherit; font-weight: 650; cursor: pointer; }
.soporte__escribiendo { flex-direction: row; gap: 4px; padding: 12px 14px; }
.soporte__escribiendo span { width: 7px; height: 7px; border-radius: 50%; background: var(--texto-tenue); animation: punto 1.2s infinite ease-in-out; }
.soporte__escribiendo span:nth-child(2) { animation-delay: 0.15s; }
.soporte__escribiendo span:nth-child(3) { animation-delay: 0.3s; }
@keyframes punto { 0%, 60%, 100% { opacity: 0.35; transform: translateY(0); } 30% { opacity: 1; transform: translateY(-3px); } }
@keyframes entra-burbuja { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@media (prefers-reduced-motion: reduce) { .soporte__burbuja, .soporte__escribiendo span { animation: none; } }
.soporte__error { padding: var(--e-2) var(--e-4); background: var(--error-suave); color: var(--error); font-size: var(--t-sm); }
.soporte__escribir { display: flex; align-items: flex-end; gap: var(--e-2); padding: var(--e-2) var(--e-3); background: var(--superficie); border-top: 1px solid var(--borde); }
.soporte__escribir textarea { flex: 1; min-height: 42px; max-height: 160px; padding: 10px 16px; border: 1px solid var(--borde); border-radius: 22px; background: var(--superficie-2); line-height: 1.4; resize: none; overflow-y: auto; }
.soporte__escribir textarea:focus { border-color: var(--acento); background: var(--superficie); }
.soporte__enviar { display: grid; flex: none; place-items: center; width: 44px; height: 44px; border: 0; border-radius: 50%; background: var(--acento); color: #fff; cursor: pointer; transition: transform 120ms ease, opacity 120ms ease; }
.soporte__enviar:hover:not(:disabled) { transform: scale(1.06); }
.soporte__enviar:disabled { opacity: 0.45; cursor: default; }

/* Móvil y tableta: o la lista o la conversación, como en el teléfono. */
@media (max-width: 800px) {
  .soporte { height: calc(100vh - 140px); min-height: 420px; }
  .soporte--plataforma { grid-template-columns: minmax(0, 1fr); }
  .soporte--plataforma .soporte__chat { display: none; }
  .soporte--plataforma.soporte--con-elegida .soporte__bandeja { display: none; }
  .soporte--plataforma.soporte--con-elegida .soporte__chat { display: flex; }
  .soporte__volver { display: grid; }
  .soporte__burbuja { max-width: 85%; }
}
</style>
