/**
 * El TDR que está leído ahora en «Preparar oferta».
 *
 * Lo escribe la pantalla de documentos y lo lee la bolita del asistente, que vive en todo el panel:
 * si hay un TDR leído, las preguntas se responden sobre él; si no, el asistente contesta en general.
 */
import { reactive } from 'vue'

export const tdrActivo = reactive({ lecturaId: null, codigo: '' })
