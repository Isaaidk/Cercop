<script setup>
/**
 * Ventana emergente con el comunicado de CercoApp. Un solo botón: «OK». Si hay varios pendientes,
 * salen de uno en uno; al pulsar OK queda leído en la bandeja de avisos y no vuelve a salir.
 */
import { computed, nextTick, ref, watch } from 'vue'

const props = defineProps({
  comunicados: { type: Array, default: () => [] },
})
const emit = defineEmits(['ok'])

const actual = computed(() => props.comunicados[0] || null)
const boton = ref(null)

function fecha(valor) {
  if (!valor) return ''
  return new Date(valor).toLocaleString('es-EC', { dateStyle: 'medium', timeStyle: 'short' })
}

watch(
  () => actual.value?.id,
  async (id) => {
    if (!id) return
    await nextTick()
    boton.value?.focus()
  },
  { immediate: true },
)
</script>

<template>
  <Teleport to="body">
    <div v-if="actual" class="comunicado-velo">
      <div
        class="comunicado aparece"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="comunicado-titulo"
        aria-describedby="comunicado-texto"
        @keydown.esc.prevent
      >
        <div class="comunicado__cabeza">
          <img src="/logo-cercoapp.png" alt="" width="28" height="28" />
          <span>Mensaje de CercoApp</span>
          <span v-if="comunicados.length > 1" class="comunicado__cuenta numeros">1 de {{ comunicados.length }}</span>
        </div>
        <h2 id="comunicado-titulo" class="comunicado__titulo">{{ actual.titulo }}</h2>
        <p id="comunicado-texto" class="comunicado__texto">{{ actual.texto }}</p>
        <div class="comunicado__pie">
          <small>{{ fecha(actual.creado_en) }}</small>
          <button ref="boton" type="button" class="boton boton--principal" @click="emit('ok', actual.id)">OK</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.comunicado-velo {
  position: fixed;
  inset: 0;
  z-index: 90;
  display: grid;
  place-items: center;
  padding: var(--e-4);
  background: rgb(0 0 0 / 45%);
  overflow-y: auto;
}
.comunicado {
  display: flex;
  flex-direction: column;
  gap: var(--e-3);
  width: min(460px, 100%);
  padding: var(--e-5);
  border: 1px solid var(--borde);
  border-radius: var(--r-3);
  background: var(--superficie);
  box-shadow: var(--sombra-3);
}
.comunicado__cabeza {
  display: flex;
  align-items: center;
  gap: var(--e-2);
  color: var(--texto-suave);
  font-size: var(--t-xs);
  font-weight: 600;
}
.comunicado__cabeza img { border-radius: var(--r-1); }
.comunicado__cuenta { margin-left: auto; color: var(--texto-tenue); }
.comunicado__titulo { font-size: var(--t-lg); font-weight: 700; line-height: 1.3; overflow-wrap: anywhere; }
.comunicado__texto {
  max-height: 50vh;
  overflow-y: auto;
  color: var(--texto-suave);
  font-size: var(--t-base);
  line-height: 1.55;
  white-space: pre-line;
  overflow-wrap: anywhere;
}
.comunicado__pie { display: flex; align-items: center; justify-content: space-between; gap: var(--e-3); }
.comunicado__pie small { color: var(--texto-tenue); font-size: var(--t-xs); }
.comunicado__pie .boton { min-width: 96px; justify-content: center; }
</style>
