"""
Tareas periódicas que NO hacen esperar a la interfaz.

Problema: en una app web con muchos usuarios a la vez (Streamlit), revisar una API externa
(por ejemplo, ventas de una tienda en línea) en cada recarga de página la volvía lenta para todos.

Solución:
  * La revisión corre en un hilo aparte, como máximo cada N segundos.
  * La página muestra siempre el ÚLTIMO resultado conocido, al instante.
  * El estado vive en el módulo, así que se comparte entre todas las sesiones:
    una sola revisión para todos los usuarios, no una por pestaña.
  * Al terminar cada tarea se devuelve al sistema operativo la memoria libre (en Linux, cada hilo
    nuevo puede reservar su propia «arena» de memoria que después no se libera).

Uso:
    revisar_ventas = TareaPeriodica(funcion_que_consulta_la_api, intervalo_seg=120)
    resultado = revisar_ventas.obtener(cliente_api)   # nunca bloquea
"""
import ctypes
import datetime as dt
import gc
import threading
import time

try:                                    # Linux: máximo 2 arenas de memoria (en Mac/Windows no hace nada)
    _LIBC = ctypes.CDLL("libc.so.6")
    _LIBC.mallopt(-8, 2)                # M_ARENA_MAX = 2
except Exception:
    _LIBC = None


def liberar_memoria():
    """Recolecta basura y devuelve al sistema la memoria libre (malloc_trim)."""
    gc.collect()
    if _LIBC is not None:
        try:
            _LIBC.malloc_trim(0)
        except Exception:
            pass


class TareaPeriodica:
    def __init__(self, funcion, intervalo_seg, al_terminar=None):
        """`al_terminar(nombre, segundos)` es opcional: sirve para anotar cuánto tardó cada corrida."""
        self.funcion = funcion
        self.intervalo = intervalo_seg
        self.al_terminar = al_terminar
        self._lock = threading.Lock()
        self._resultado = None
        self._ultimo_inicio = 0.0
        self._corriendo = False

    def _ejecutar(self, args):
        t0 = time.perf_counter()
        try:
            res = self.funcion(*args)
        except Exception as ex:          # un error no tumba la app: queda como resultado
            res = {"ok": False, "error": str(ex), "hora": dt.datetime.now().strftime("%H:%M")}
        with self._lock:
            self._resultado = res
            self._corriendo = False
        if self.al_terminar:
            self.al_terminar(getattr(self.funcion, "__name__", "tarea"), time.perf_counter() - t0)
        liberar_memoria()

    def obtener(self, *args):
        """Devuelve el último resultado al instante; si ya toca, lanza una revisión nueva en segundo plano."""
        with self._lock:
            if not self._corriendo and time.time() - self._ultimo_inicio >= self.intervalo:
                self._corriendo = True
                self._ultimo_inicio = time.time()
                threading.Thread(target=self._ejecutar, args=(args,), daemon=True).start()
            return self._resultado or {"ok": True, "pendiente": True, "hora": "…"}

    def invalidar(self):
        """La próxima llamada a obtener() lanza una revisión nueva."""
        with self._lock:
            self._ultimo_inicio = 0.0

    def ejecutar_ahora(self, *args):
        """Revisión inmediata (la página espera): para un botón «Sincronizar ahora»."""
        with self._lock:
            if self._corriendo:
                return self._resultado or {"ok": True, "pendiente": True, "hora": "…"}
            self._corriendo = True
            self._ultimo_inicio = time.time()
        self._ejecutar(args)
        return self._resultado


if __name__ == "__main__":
    def consulta_lenta():
        time.sleep(1.5)                  # simula una API externa lenta
        return {"ok": True, "ventas_nuevas": 3, "hora": dt.datetime.now().strftime("%H:%M:%S")}

    tarea = TareaPeriodica(consulta_lenta, intervalo_seg=60,
                           al_terminar=lambda n, s: print(f"  [{n}] terminó en {s:.1f} s"))
    t0 = time.perf_counter()
    print("1ª llamada:", tarea.obtener(), f"({time.perf_counter() - t0:.3f} s: no esperó)")
    time.sleep(2)
    print("2ª llamada:", tarea.obtener(), "(ya trae el resultado)")
