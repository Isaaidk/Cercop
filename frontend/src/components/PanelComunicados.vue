<script setup>
/**
 * Comunicados del superadministrador: un mensaje que a cada persona le sale como ventana emergente
 * con un solo botón «OK», para todas las empresas o solo las elegidas.
 *
 * No hay tabla ni historial aparte: cada comunicado queda como un aviso en la bandeja de cada
 * persona («Oportunidades para ti → Avisos»), y la ventana viaja en la consulta de mensajes sin leer
 * que el panel ya hace cada 20 s, así que no cuesta peticiones nuevas.
 */
import { computed, onMounted, ref } from 'vue'

import { api } from '@/api/endpoints'

const LARGO_TITULO = 120
const LARGO_TEXTO = 4000

const titulo = ref('')
const texto = ref('')
const destino = ref('todas')
const elegidas = ref(new Set())
const filtro = ref('')
const empresas = ref([])
const cargando = ref(true)
const enviando = ref(false)
const error = ref('')
const hecho = ref('')
const confirmar = ref(false)

const filtradas = computed(() => {
  const buscar = filtro.value.trim().toLowerCase()
  if (!buscar) return empresas.value
  return empresas.value.filter((empresa) =>
    `${empresa.nombre || ''} ${empresa.ruc || ''}`.toLowerCase().includes(buscar),
  )
})

const listo = computed(
  () =>
    titulo.value.trim() &&
    texto.value.trim() &&
    (destino.value === 'todas' || elegidas.value.size > 0),
)

const resumenDestino = computed(() => {
  if (destino.value === 'todas') return `todas las empresas (${empresas.value.length})`
  const n = elegidas.value.size
  return n === 1
    ? `«${empresas.value.find((e) => elegidas.value.has(e.negocio_id))?.nombre || '1 empresa'}»`
    : `${n} empresas`
})

function alternar(id) {
  const copia = new Set(elegidas.value)
  if (copia.has(id)) copia.delete(id)
  else copia.add(id)
  elegidas.value = copia
}

function elegirVisibles(marcar) {
  const copia = new Set(elegidas.value)
  for (const empresa of filtradas.value) {
    if (marcar) copia.add(empresa.negocio_id)
    else copia.delete(empresa.negocio_id)
  }
  elegidas.value = copia
}

async function enviar() {
  if (!listo.value || enviando.value) return
  enviando.value = true
  error.value = ''
  hecho.value = ''
  try {
    const { personas } = await api.soporteComunicar({
      titulo: titulo.value.trim(),
      texto: texto.value.trim(),
      negocios: destino.value === 'todas' ? null : [...elegidas.value],
    })
    hecho.value = personas
      ? `Enviado. Lo verán ${personas} ${personas === 1 ? 'persona' : 'personas'} al abrir el panel (o en menos de un minuto si ya lo tienen abierto).`
      : 'No había cuentas activas en las empresas elegidas: no se envió a nadie.'
    titulo.value = ''
    texto.value = ''
    confirmar.value = false
  } catch (fallo) {
    error.value = fallo.message
  } finally {
    enviando.value = false
  }
}

onMounted(async () => {
  try {
    const lista = await api.listarEmpresas()
    empresas.value = lista.empresas || []
  } catch (fallo) {
    error.value = fallo.message
  } finally {
    cargando.value = false
  }
})
</script>

<template>
  <div class="comunicados">
    <form class="tarjeta comunicados__formulario" @submit.prevent="confirmar = true">
      <label class="campo">
        <span class="campo__etiqueta">Título</span>
        <input v-model="titulo" class="entrada" :maxlength="LARGO_TITULO" placeholder="Ej.: Mantenimiento programado esta noche" />
      </label>

      <label class="campo">
        <span class="campo__etiqueta">Mensaje</span>
        <textarea
          v-model="texto"
          class="entrada comunicados__texto"
          :maxlength="LARGO_TEXTO"
          rows="5"
          placeholder="Lo que quieres que lean. Les saldrá en una ventana con un botón OK."
        />
        <small class="comunicados__cuenta numeros">{{ texto.length }} / {{ LARGO_TEXTO }}</small>
      </label>

      <fieldset class="comunicados__destino">
        <legend class="campo__etiqueta">¿Para quién?</legend>
        <label class="comunicados__opcion">
          <input v-model="destino" type="radio" value="todas" />
          Todas las empresas
        </label>
        <label class="comunicados__opcion">
          <input v-model="destino" type="radio" value="elegidas" />
          Solo las que elija
          <span v-if="destino === 'elegidas'" class="comunicados__contador numeros">{{ elegidas.size }} elegidas</span>
        </label>
      </fieldset>

      <div v-if="destino === 'elegidas'" class="comunicados__empresas">
        <div class="comunicados__buscar">
          <input v-model="filtro" class="entrada" type="search" placeholder="Buscar por nombre o RUC" />
          <button type="button" class="boton boton--fantasma boton--pequeno" @click="elegirVisibles(true)">Marcar todas</button>
          <button type="button" class="boton boton--fantasma boton--pequeno" @click="elegirVisibles(false)">Quitar</button>
        </div>
        <p v-if="cargando" class="comunicados__nota">Cargando empresas…</p>
        <ul v-else class="comunicados__lista">
          <li v-for="empresa in filtradas" :key="empresa.negocio_id">
            <label class="comunicados__empresa">
              <input type="checkbox" :checked="elegidas.has(empresa.negocio_id)" @change="alternar(empresa.negocio_id)" />
              <span>
                <strong>{{ empresa.nombre }}</strong>
                <small v-if="empresa.ruc" class="numeros">RUC {{ empresa.ruc }}</small>
              </span>
              <span v-if="!empresa.activa" class="comunicados__suspendida">Suspendida</span>
            </label>
          </li>
          <li v-if="!filtradas.length" class="comunicados__nota">Ninguna empresa coincide.</li>
        </ul>
      </div>

      <section v-if="titulo.trim() || texto.trim()" class="comunicados__vista" aria-label="Así lo verán">
        <span class="comunicados__vista-etiqueta">Así lo verán</span>
        <div class="comunicados__ventana">
          <strong>{{ titulo.trim() || 'Título' }}</strong>
          <p>{{ texto.trim() || 'Mensaje' }}</p>
          <span class="boton boton--principal boton--pequeno" aria-hidden="true">OK</span>
        </div>
      </section>

      <p v-if="error" class="comunicados__error" role="alert">{{ error }}</p>
      <p v-if="hecho" class="comunicados__hecho" role="status">✓ {{ hecho }}</p>

      <div v-if="confirmar" class="comunicados__confirmar" role="alert">
        <p>¿Enviar «{{ titulo.trim() }}» a {{ resumenDestino }}? No se puede retirar después.</p>
        <div class="comunicados__acciones">
          <button type="button" class="boton boton--principal" :disabled="enviando" @click="enviar">
            {{ enviando ? 'Enviando…' : 'Sí, enviar' }}
          </button>
          <button type="button" class="boton boton--fantasma" :disabled="enviando" @click="confirmar = false">Cancelar</button>
        </div>
      </div>
      <div v-else class="comunicados__acciones">
        <button type="submit" class="boton boton--principal" :disabled="!listo">Enviar comunicado</button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.comunicados { max-width: 760px; }
.comunicados__formulario { display: flex; flex-direction: column; gap: var(--e-4); padding: var(--e-5); }
.comunicados__texto { min-height: 120px; resize: vertical; font: inherit; line-height: 1.5; }
.comunicados__cuenta { align-self: flex-end; color: var(--texto-tenue); font-size: var(--t-xs); }
.comunicados__destino { display: flex; flex-wrap: wrap; gap: var(--e-2) var(--e-5); margin: 0; padding: 0; border: 0; }
.comunicados__destino legend { width: 100%; margin-bottom: var(--e-2); }
.comunicados__opcion { display: inline-flex; align-items: center; gap: var(--e-2); font-size: var(--t-sm); cursor: pointer; }
.comunicados__contador { padding: 1px 8px; border-radius: var(--r-redondo); background: var(--acento-suave); color: var(--acento-fuerte); font-size: var(--t-xs); font-weight: 600; }
.comunicados__empresas { display: flex; flex-direction: column; gap: var(--e-2); }
.comunicados__buscar { display: flex; flex-wrap: wrap; gap: var(--e-2); align-items: center; }
.comunicados__buscar .entrada { flex: 1 1 220px; }
.comunicados__lista { max-height: 280px; overflow-y: auto; margin: 0; padding: var(--e-1); list-style: none; border: 1px solid var(--borde); border-radius: var(--r-2); background: var(--superficie-2); }
.comunicados__empresa { display: flex; align-items: center; gap: var(--e-3); padding: var(--e-2) var(--e-3); border-radius: var(--r-1); font-size: var(--t-sm); cursor: pointer; }
.comunicados__empresa:hover { background: var(--superficie-3); }
.comunicados__empresa span { display: flex; flex-direction: column; min-width: 0; }
.comunicados__empresa small { color: var(--texto-tenue); font-size: var(--t-xs); }
.comunicados__suspendida { margin-left: auto; color: var(--error); font-size: var(--t-xs); font-weight: 600; }
.comunicados__nota { padding: var(--e-2) var(--e-3); color: var(--texto-tenue); font-size: var(--t-sm); }
.comunicados__vista { display: flex; flex-direction: column; gap: var(--e-2); }
.comunicados__vista-etiqueta { color: var(--texto-tenue); font-size: var(--t-xs); font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; }
.comunicados__ventana { display: flex; flex-direction: column; align-items: flex-start; gap: var(--e-2); max-width: 420px; padding: var(--e-4); border: 1px solid var(--borde); border-radius: var(--r-3); background: var(--superficie); box-shadow: var(--sombra-2); }
.comunicados__ventana p { color: var(--texto-suave); font-size: var(--t-sm); line-height: 1.5; white-space: pre-line; overflow-wrap: anywhere; }
.comunicados__ventana .boton { align-self: flex-end; }
.comunicados__error { padding: var(--e-3); border-left: 3px solid var(--error); border-radius: var(--r-2); background: var(--error-suave); color: var(--error); font-size: var(--t-sm); }
.comunicados__hecho { padding: var(--e-3); border-radius: var(--r-2); background: var(--ok-suave); color: var(--ok); font-size: var(--t-sm); font-weight: 600; }
.comunicados__confirmar { display: flex; flex-direction: column; gap: var(--e-3); padding: var(--e-3) var(--e-4); border: 1px solid var(--borde-fuerte); border-radius: var(--r-2); background: var(--superficie-2); font-size: var(--t-sm); }
.comunicados__acciones { display: flex; flex-wrap: wrap; gap: var(--e-2); }
</style>
