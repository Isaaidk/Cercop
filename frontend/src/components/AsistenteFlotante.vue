<script setup>
/**
 * Bolita del asistente: siempre abajo a la derecha, en todas las pantallas del panel.
 *
 * Antes vivía dentro de «Preparar oferta», así que solo aparecía después de entrar ahí. Ahora la
 * monta el panel entero. Si en «Preparar oferta» hay un TDR leído, las preguntas se responden sobre
 * ese TDR (`tdrActivo`); si no, el asistente contesta en general.
 *
 * Cada cierto tiempo enseña un mini mensaje al lado con lo que puede hacer. Se calla si está abierto,
 * si ya se conversó o si la persona los cierra.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { api } from '@/api/endpoints'
import { tdrActivo } from '@/stores/tdrActivo'

const emit = defineEmits(['ir'])

const props = defineProps({
  /** Se esconde en pantallas que ya son un chat (asistente, soporte) para no taparlas. */
  oculto: { type: Boolean, default: false },
})

const abierto = ref(false)
const conversacion = ref([])
const pregunta = ref('')
const pensando = ref(false)
const entrada = ref(null)
const chat = ref(null)
// La conversación del asistente general (sin TDR), para que recuerde lo que se habló.
let conversacionId = null

const conTdr = computed(() => Boolean(tdrActivo.lecturaId))

const EJEMPLOS_TDR = [
  '¿Qué solicita este TDR?',
  '¿Cuál es el plazo de entrega?',
  '¿Qué requisitos pide el TDR?',
  '¿Cuál es la forma de pago?',
  '¿Qué requisitos me faltan?',
]
const EJEMPLOS_GENERALES = [
  '¿Qué es CercoApp?',
  '¿Qué oportunidades nuevas tengo?',
  '¿Qué ínfimas no están adjudicadas?',
  'Mis alertas',
]
const ejemplos = computed(() => (conTdr.value ? EJEMPLOS_TDR : EJEMPLOS_GENERALES))

function alternar() {
  abierto.value = !abierto.value
  pista.value = ''
  if (abierto.value) nextTick(() => entrada.value?.focus())
}

async function bajar() {
  await nextTick()
  if (chat.value) chat.value.scrollTop = chat.value.scrollHeight
}

async function preguntar(texto) {
  const consulta = (texto ?? pregunta.value).trim()
  if (!consulta || pensando.value) return
  conversacion.value.push({ quien: 'usuario', texto: consulta })
  pregunta.value = ''
  pensando.value = true
  bajar()
  try {
    if (tdrActivo.lecturaId) {
      // Con un TDR leído: el asistente del TDR responde sobre él.
      const respuesta = await api.preguntar(consulta, tdrActivo.lecturaId)
      conversacion.value.push({ quien: 'asistente', ...respuesta })
    } else {
      // Sin TDR: el asistente general (oportunidades, alertas, procesos, qué es CercoApp…).
      const respuesta = await api.asistenteEnviar({ texto: consulta, conversacion_id: conversacionId })
      conversacionId = respuesta.conversacion?.id || conversacionId
      const ultimo = (respuesta.mensajes || []).at(-1) || {}
      conversacion.value.push({
        quien: 'asistente',
        texto: ultimo.texto || 'No encontré una respuesta clara.',
        tarjetas: ultimo.tarjetas?.length || 0,
        sugerencias: (ultimo.sugerencias || []).slice(0, 3),
      })
    }
  } catch (fallo) {
    conversacion.value.push({ quien: 'asistente', texto: fallo.message, fallo: true })
  } finally {
    pensando.value = false
    bajar()
  }
}

function fechaLegible(iso) {
  return iso ? new Date(iso).toLocaleString('es-EC') : ''
}

// --- Mini mensajes ---------------------------------------------------------------------------------
const PISTAS_CON_TDR = [
  '¿Dudas con el plazo de entrega? Pregúntame.',
  'Te resumo los requisitos del TDR en segundos.',
  '¿Qué entregables pide la entidad? Te los digo.',
  'Pregúntame por la forma de pago.',
]
const PISTAS_SIN_TDR = [
  '¿Tienes dudas? Pregúntame lo que necesites.',
  'Te ayudo a encontrar oportunidades para tu empresa.',
  'Trae un TDR en «Preparar oferta» y te lo explico.',
]
const pista = ref('')
const pistasCalladas = ref(false)
let turno = 0
let reloj = null
let primera = null
let apagar = null

function mostrarPista() {
  if (props.oculto || abierto.value || pistasCalladas.value || conversacion.value.length || document.hidden) return
  const lista = conTdr.value ? PISTAS_CON_TDR : PISTAS_SIN_TDR
  pista.value = lista[turno++ % lista.length]
  clearTimeout(apagar)
  apagar = setTimeout(() => { pista.value = '' }, 6000)
}

function callarPistas() {
  pista.value = ''
  pistasCalladas.value = true
}

onMounted(() => {
  primera = setTimeout(mostrarPista, 5000)
  reloj = setInterval(mostrarPista, 30000)
})
onBeforeUnmount(() => {
  clearTimeout(primera)
  clearTimeout(apagar)
  clearInterval(reloj)
})

watch(
  () => props.oculto,
  (oculto) => {
    if (oculto) {
      abierto.value = false
      pista.value = ''
    }
  },
)
</script>

<template>
  <div v-show="!oculto" class="flotante">
    <Transition name="pista">
      <div v-if="pista && !abierto" class="flotante__pista" role="status">
        <button type="button" class="flotante__pista-texto" @click="alternar">{{ pista }}</button>
        <button type="button" class="flotante__pista-cerrar" aria-label="No mostrar más sugerencias" @click="callarPistas">×</button>
      </div>
    </Transition>

    <button
      type="button"
      :class="['flotante__bolita', { 'flotante__bolita--abierta': abierto }]"
      :aria-expanded="abierto"
      aria-controls="asistente-flotante"
      :title="abierto ? 'Cerrar el asistente' : 'Asistente con IA'"
      @click="alternar"
    >
      <!-- Chispas de IA, simétricas y centradas en su caja (el globo anterior se veía torcido). -->
      <svg v-if="!abierto" class="flotante__icono" viewBox="0 0 24 24" width="26" height="26" aria-hidden="true" fill="currentColor">
        <path d="M12 3.5c.4 3.9 2.6 6.1 6.5 6.5-3.9.4-6.1 2.6-6.5 6.5-.4-3.9-2.6-6.1-6.5-6.5 3.9-.4 6.1-2.6 6.5-6.5Z" />
        <path d="M18.5 15c.2 1.6 1 2.4 2.5 2.5-1.5.2-2.3 1-2.5 2.5-.2-1.5-1-2.3-2.5-2.5 1.5-.1 2.3-.9 2.5-2.5Z" opacity=".85" />
        <path d="M5.5 15.5c.15 1.1.7 1.65 1.8 1.8-1.1.15-1.65.7-1.8 1.8-.15-1.1-.7-1.65-1.8-1.8 1.1-.15 1.65-.7 1.8-1.8Z" opacity=".7" />
      </svg>
      <svg v-else viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18" /></svg>
      <span class="sr-solo">{{ abierto ? 'Cerrar el asistente' : 'Abrir el asistente' }}</span>
      <span v-if="!abierto && conversacion.length" class="flotante__punto" aria-hidden="true"></span>
    </button>

    <section
      v-show="abierto"
      id="asistente-flotante"
      class="flotante__panel"
      role="dialog"
      aria-label="Asistente"
      @keydown.esc="abierto = false"
    >
      <header class="flotante__cabecera">
        <span class="flotante__avatar" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 3.5c.4 3.9 2.6 6.1 6.5 6.5-3.9.4-6.1 2.6-6.5 6.5-.4-3.9-2.6-6.1-6.5-6.5 3.9-.4 6.1-2.6 6.5-6.5Z" /></svg>
        </span>
        <div>
          <strong>Asistente CercoApp</strong>
          <small v-if="conTdr">Respondo sobre el TDR {{ tdrActivo.codigo || 'que tienes abierto' }}</small>
          <small v-else>Plazos, requisitos, oportunidades y cómo ofertar</small>
        </div>
      </header>

      <div ref="chat" class="flotante__chat" aria-live="polite">
        <div v-if="!conversacion.length" class="flotante__vacio">
          <p>{{ conTdr ? 'El TDR ya está leído: pregúntame lo que quieras de él.' : 'Hola, ¿en qué te ayudo?' }}</p>
          <div class="flotante__ejemplos">
            <button v-for="ejemplo in ejemplos" :key="ejemplo" type="button" class="flotante__chip" :disabled="pensando" @click="preguntar(ejemplo)">
              {{ ejemplo }}
            </button>
          </div>
        </div>
        <div
          v-for="(mensaje, n) in conversacion"
          :key="n"
          :class="['flotante__burbuja', `flotante__burbuja--${mensaje.quien}`, { 'flotante__burbuja--fallo': mensaje.fallo }]"
        >
          <p>{{ mensaje.texto || mensaje.respuesta }}</p>
          <ul v-if="mensaje.datos?.length">
            <li v-for="(dato, posicion) in mensaje.datos" :key="posicion">
              {{ typeof dato === 'string' ? dato : dato.texto || dato.necesita || JSON.stringify(dato) }}
            </li>
          </ul>
          <small v-if="mensaje.aviso">{{ mensaje.aviso }}</small>
          <small v-for="fuente in mensaje.fuentes || []" :key="fuente.consultado_en">
            Fuente: {{ fuente.origen }} · {{ fechaLegible(fuente.consultado_en) }}
          </small>
          <button v-if="mensaje.tarjetas" type="button" class="flotante__ver" @click="emit('ir', 'asistente')">
            Ver los {{ mensaje.tarjetas }} resultados en el Asistente →
          </button>
          <div v-if="mensaje.sugerencias?.length && n === conversacion.length - 1" class="flotante__ejemplos flotante__sugerencias">
            <button v-for="sugerencia in mensaje.sugerencias" :key="sugerencia" type="button" class="flotante__chip" :disabled="pensando" @click="preguntar(sugerencia)">
              {{ sugerencia }}
            </button>
          </div>
        </div>
        <div v-if="pensando" class="flotante__burbuja flotante__burbuja--asistente flotante__pensando" aria-label="Pensando">
          <span></span><span></span><span></span>
        </div>
      </div>

      <form class="flotante__preguntar" @submit.prevent="preguntar()">
        <input ref="entrada" v-model="pregunta" placeholder="Escribe tu pregunta…" aria-label="Pregunta" maxlength="500" />
        <button type="submit" class="flotante__enviar" :disabled="pensando || pregunta.trim().length < 2" aria-label="Preguntar">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="currentColor"><path d="M3.4 20.4 21 12 3.4 3.6 3.4 10l12.6 2-12.6 2z" /></svg>
        </button>
      </form>
    </section>
  </div>
</template>

<style scoped>
.flotante { position: fixed; right: 20px; bottom: 20px; z-index: 900; display: flex; flex-direction: column; align-items: flex-end; gap: var(--e-3); pointer-events: none; }
.flotante > * { pointer-events: auto; }

.flotante__bolita { position: relative; order: 3; display: grid; place-items: center; width: 58px; height: 58px; padding: 0; border: 0; border-radius: 50%; background: var(--ia-degradado); color: var(--ia-sobre); box-shadow: 0 10px 28px -8px color-mix(in srgb, var(--ia) 70%, transparent), var(--sombra-3); cursor: pointer; transition: transform var(--rapido) var(--curva); animation: entra 500ms var(--curva) both; }
.flotante__bolita::after { content: ""; position: absolute; inset: 0; border-radius: 50%; animation: late 2.8s ease-out 1s infinite; pointer-events: none; }
.flotante__bolita--abierta::after { animation: none; }
.flotante__bolita:hover { transform: translateY(-2px) scale(1.05); }
.flotante__bolita:focus-visible { outline: 3px solid var(--ia-borde); outline-offset: 3px; }
.flotante__icono { display: block; }
.flotante__punto { position: absolute; top: 4px; right: 4px; width: 12px; height: 12px; border: 2px solid var(--superficie); border-radius: 50%; background: var(--ok); }

.flotante__pista { order: 2; display: flex; align-items: flex-start; gap: 4px; max-width: min(280px, calc(100vw - 100px)); padding: 10px 8px 10px 14px; border: 1px solid var(--ia-borde); border-radius: 16px 16px 4px 16px; background: var(--superficie); color: var(--texto); box-shadow: var(--sombra-3); font-size: var(--t-sm); line-height: 1.4; }
.flotante__pista-texto { padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.flotante__pista-cerrar { flex: none; width: 22px; height: 22px; border: 0; border-radius: 50%; background: none; color: var(--texto-tenue); font-size: 16px; line-height: 1; cursor: pointer; }
.flotante__pista-cerrar:hover { background: var(--superficie-2); color: var(--texto); }
.pista-enter-active, .pista-leave-active { transition: opacity 240ms var(--curva), transform 240ms var(--curva); }
.pista-enter-from, .pista-leave-to { opacity: 0; transform: translateY(8px) scale(0.96); }

.flotante__panel { order: 1; display: flex; flex-direction: column; width: min(400px, calc(100vw - 32px)); height: min(580px, calc(100vh - 120px)); overflow: hidden; border: 1px solid var(--ia-borde); border-radius: var(--r-3); background: var(--superficie); box-shadow: var(--sombra-3); animation: aparecer var(--rapido) var(--curva) both; transform-origin: bottom right; }
.flotante__cabecera { display: flex; align-items: center; gap: var(--e-3); padding: var(--e-3) var(--e-4); background: var(--ia-degradado); color: var(--ia-sobre); }
.flotante__cabecera div { display: flex; flex-direction: column; min-width: 0; }
.flotante__cabecera small { overflow: hidden; opacity: 0.85; font-size: var(--t-xs); text-overflow: ellipsis; white-space: nowrap; }
.flotante__avatar { display: grid; flex: none; place-items: center; width: 34px; height: 34px; border-radius: 50%; background: rgb(255 255 255 / 20%); }
.flotante__chat { display: flex; flex: 1; flex-direction: column; gap: var(--e-2); overflow-y: auto; padding: var(--e-4); background: var(--ia-tenue); }
.flotante__vacio { display: flex; flex-direction: column; gap: var(--e-3); color: var(--texto-suave); font-size: var(--t-sm); }
.flotante__ejemplos { display: flex; flex-wrap: wrap; gap: var(--e-2); }
.flotante__chip { padding: 0.4rem 0.8rem; border: 1px solid var(--ia-borde); border-radius: var(--r-redondo); background: var(--superficie); color: var(--ia-fuerte); font-size: var(--t-xs); text-align: left; cursor: pointer; }
.flotante__chip:hover:not(:disabled) { background: var(--ia-suave); }
.flotante__burbuja { max-width: 88%; padding: 8px 12px; border-radius: 12px; font-size: var(--t-sm); line-height: 1.5; }
.flotante__burbuja p { white-space: pre-wrap; overflow-wrap: anywhere; }
.flotante__burbuja ul { margin-top: var(--e-2); padding-left: 1.1rem; }
.flotante__burbuja small { display: block; margin-top: var(--e-2); color: var(--texto-tenue); font-size: 0.7rem; }
.flotante__burbuja--usuario { align-self: flex-end; border-top-right-radius: 3px; background: var(--ia); color: var(--ia-sobre); }
.flotante__burbuja--asistente { align-self: flex-start; border: 1px solid var(--ia-borde); border-top-left-radius: 3px; background: var(--superficie); color: var(--texto); }
.flotante__ver { display: block; margin-top: var(--e-2); padding: 0; border: 0; background: none; color: var(--ia-fuerte); font: inherit; font-size: var(--t-xs); font-weight: 650; cursor: pointer; }
.flotante__sugerencias { margin-top: var(--e-2); }
.flotante__burbuja--fallo { border-color: var(--error); background: var(--error-suave); color: var(--error); }
.flotante__pensando { display: flex; gap: 4px; padding: 12px 14px; }
.flotante__pensando span { width: 7px; height: 7px; border-radius: 50%; background: var(--ia); animation: punto 1.2s infinite ease-in-out; }
.flotante__pensando span:nth-child(2) { animation-delay: 0.15s; }
.flotante__pensando span:nth-child(3) { animation-delay: 0.3s; }
.flotante__preguntar { display: flex; align-items: center; gap: var(--e-2); padding: var(--e-2) var(--e-3); border-top: 1px solid var(--borde); }
.flotante__preguntar input { flex: 1; min-width: 0; border-radius: var(--r-redondo); }
.flotante__enviar { display: grid; flex: none; place-items: center; width: 40px; height: 40px; border: 0; border-radius: 50%; background: var(--ia-degradado); color: var(--ia-sobre); cursor: pointer; }
.flotante__enviar:disabled { opacity: 0.45; cursor: default; }
.sr-solo { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

@keyframes entra { from { opacity: 0; transform: translateY(16px) scale(0.6); } to { opacity: 1; transform: none; } }
@keyframes late { 0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--ia) 45%, transparent); } 70%, 100% { box-shadow: 0 0 0 16px transparent; } }
@keyframes punto { 0%, 60%, 100% { opacity: 0.35; transform: translateY(0); } 30% { opacity: 1; transform: translateY(-3px); } }
@media (prefers-reduced-motion: reduce) { .flotante__bolita, .flotante__bolita::after, .flotante__panel, .flotante__pensando span { animation: none; } }
@media (max-width: 640px) { .flotante { right: 16px; bottom: 16px; } }
</style>
