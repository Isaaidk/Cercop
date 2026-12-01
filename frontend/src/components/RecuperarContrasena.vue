<script setup>
/**
 * Recuperar la contraseña: 1) correo → código de 6 cifras por correo; 2) código + contraseña nueva.
 * El servidor responde lo mismo exista o no el correo, así que aquí tampoco se distingue.
 */
import { computed, onBeforeUnmount, ref } from 'vue'

import { api } from '@/api/endpoints'
import CampoContrasena from '@/components/CampoContrasena.vue'

const props = defineProps({ correoInicial: { type: String, default: '' } })
const emit = defineEmits(['volver', 'listo'])

const paso = ref('correo')
const email = ref(props.correoInicial || '')
const codigo = ref('')
const clave = ref('')
const clave2 = ref('')
const ver = ref(false)
const enviando = ref(false)
const error = ref('')
const aviso = ref('')
const espera = ref(0)
let reloj = null

const correoValido = computed(() => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value.trim()))
const listoParaCambiar = computed(
  () => codigo.value.replace(/\D/g, '').length === 6 && clave.value.length >= 12 && clave.value === clave2.value,
)

function contarEspera() {
  espera.value = 60
  clearInterval(reloj)
  reloj = setInterval(() => {
    espera.value -= 1
    if (espera.value <= 0) clearInterval(reloj)
  }, 1000)
}

async function pedir() {
  if (!correoValido.value || enviando.value || espera.value > 0) return
  enviando.value = true
  error.value = ''
  try {
    const respuesta = await api.pedirCodigoRecuperacion(email.value.trim())
    aviso.value = respuesta.mensaje
    paso.value = 'codigo'
    contarEspera()
  } catch (fallo) {
    error.value = fallo.message
  } finally {
    enviando.value = false
  }
}

async function cambiar() {
  if (!listoParaCambiar.value || enviando.value) return
  enviando.value = true
  error.value = ''
  try {
    const respuesta = await api.restablecerContrasena({
      email: email.value.trim(),
      codigo: codigo.value.replace(/\D/g, ''),
      contrasena_nueva: clave.value,
    })
    emit('listo', { email: email.value.trim(), mensaje: respuesta.mensaje })
  } catch (fallo) {
    error.value = fallo.message
  } finally {
    enviando.value = false
  }
}

onBeforeUnmount(() => clearInterval(reloj))
</script>

<template>
  <div class="recuperar">
    <h2>Recuperar contraseña</h2>

    <form v-if="paso === 'correo'" class="recuperar__formulario" @submit.prevent="pedir">
      <p class="recuperar__ayuda">
        Escribe el correo de tu cuenta. Te enviaremos un código de 6 cifras para elegir una contraseña nueva.
      </p>
      <div class="campo">
        <label class="campo__etiqueta" for="correo-recuperar">Correo electrónico</label>
        <input
          id="correo-recuperar"
          v-model="email"
          class="entrada"
          type="email"
          autocomplete="username"
          required
          placeholder="nombre@empresa.ec"
        />
      </div>
      <p v-if="error" class="recuperar__error" role="alert">{{ error }}</p>
      <button type="submit" class="boton boton--principal recuperar__boton" :disabled="!correoValido || enviando">
        <span v-if="enviando" class="girador" aria-hidden="true" />
        {{ enviando ? 'Enviando…' : 'Enviarme el código' }}
      </button>
    </form>

    <form v-else class="recuperar__formulario" @submit.prevent="cambiar">
      <p class="recuperar__aviso" role="status">{{ aviso }}</p>
      <div class="campo">
        <label class="campo__etiqueta" for="codigo-recuperar">Código de 6 cifras</label>
        <input
          id="codigo-recuperar"
          v-model="codigo"
          class="entrada recuperar__codigo numeros"
          inputmode="numeric"
          autocomplete="one-time-code"
          maxlength="7"
          placeholder="000000"
          required
        />
      </div>
      <CampoContrasena
        id="clave-nueva"
        v-model="clave"
        v-model:visible="ver"
        etiqueta="Contraseña nueva"
        ajuste="new-password"
        ayuda="Mínimo 12 caracteres. Mejor si mezcla letras, números y símbolos."
      />
      <CampoContrasena
        id="clave-nueva-2"
        v-model="clave2"
        v-model:visible="ver"
        etiqueta="Repite la contraseña nueva"
        ajuste="new-password"
        :error="clave2 && clave2 !== clave ? 'No coincide con la anterior.' : ''"
      />
      <p v-if="error" class="recuperar__error" role="alert">{{ error }}</p>
      <button type="submit" class="boton boton--principal recuperar__boton" :disabled="!listoParaCambiar || enviando">
        <span v-if="enviando" class="girador" aria-hidden="true" />
        {{ enviando ? 'Cambiando…' : 'Cambiar contraseña' }}
      </button>
      <button type="button" class="boton boton--fantasma boton--pequeno" :disabled="espera > 0 || enviando" @click="pedir">
        {{ espera > 0 ? `Reenviar código en ${espera} s` : 'Reenviar código' }}
      </button>
    </form>

    <button type="button" class="boton boton--fantasma recuperar__volver" @click="emit('volver')">← Volver a entrar</button>
  </div>
</template>

<style scoped>
.recuperar { display: flex; flex-direction: column; gap: var(--e-3); }
.recuperar__formulario { display: flex; flex-direction: column; gap: var(--e-3); }
.recuperar__ayuda { color: var(--texto-suave); font-size: var(--t-sm); line-height: 1.5; }
.recuperar__aviso { padding: var(--e-3); border-radius: var(--r-2); background: var(--info-suave); color: var(--info); font-size: var(--t-sm); line-height: 1.5; }
.recuperar__error { padding: var(--e-3); border-left: 3px solid var(--error); border-radius: var(--r-2); background: var(--error-suave); color: var(--error); font-size: var(--t-sm); }
.recuperar__codigo { font-size: 1.4rem; letter-spacing: 0.4em; text-align: center; }
.recuperar__boton { justify-content: center; width: 100%; }
.recuperar__volver { align-self: center; }
.girador { width: 13px; height: 13px; border: 2px solid rgb(255 255 255 / 40%); border-top-color: #fff; border-radius: 50%; animation: girar 0.7s linear infinite; }
@keyframes girar { to { transform: rotate(360deg); } }
</style>
