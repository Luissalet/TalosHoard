import { T } from "../say.js";

export function captureState(status) {
  if (status.watching) return { label: T("Guardando", "Keeping"), message: T("Se guarda lo que copias.", "What you copy is kept.") };
  if (status.paused) return { label: T("En pausa", "Paused"), message: T("En pausa: no se guarda nada.", "Paused: nothing is kept.") };
  return { label: T("Captura detenida", "Capture stopped"), message: T("Sin pausa, pero la captura sigue detenida.", "Not paused, but the capture is still stopped.") };
}
