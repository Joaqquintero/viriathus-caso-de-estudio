"""
Bitácora de memoria y velocidad para una app web en Python (pensada para Streamlit, sirve para cualquiera).

Problema: «la página anda lenta» no dice dónde. Hacía falta saber qué sección o qué tarea en segundo plano
tarda, cuánto de ese tiempo es esperar a la base de datos y qué hace subir la memoria del servidor.

Qué mide:
  * por actividad (sección de la página o tarea): veces, segundos promedio y máximo, y cuántos MB subió;
  * cuánto de ese tiempo se fue esperando a la base de datos: se envuelve `httpx.Client.send`, la librería
    HTTP que usa el cliente de la base, y se cuenta por hilo, porque cada sesión corre en su propio hilo;
  * una lista de las actividades lentas (3 s o más) con hora, para cruzarlas con lo que pasaba en ese momento.

Todo vive en memoria, compartido por las sesiones, y se reinicia con la app. No guarda datos de usuarios.

Uso:
    with medir("Ventas › Pedidos"):
        dibujar_pedidos()
    resumen()   # → lista de dicts lista para mostrar en una tabla
"""
import collections
import datetime as dt
import threading
import time

_LOCK = threading.Lock()
_HILO = threading.local()
_TIEMPOS = {}                                  # actividad -> {veces, seg, max, bd_seg, bd_n, mb}
_LENTOS = collections.deque(maxlen=100)
LENTO_SEG = 3.0


def tiempo_bd():
    """(segundos esperando a la base, consultas) acumulados en este hilo."""
    return getattr(_HILO, "seg", 0.0), getattr(_HILO, "n", 0)


def _instalar_medidor_bd():
    try:
        import httpx
    except Exception:
        return
    if getattr(httpx.Client.send, "_bitacora", False):
        return                                 # ya instalado (los frameworks a veces reimportan el módulo)
    original = httpx.Client.send

    def send(self, *a, **k):
        t0 = time.perf_counter()
        try:
            return original(self, *a, **k)
        finally:
            _HILO.seg = getattr(_HILO, "seg", 0.0) + (time.perf_counter() - t0)
            _HILO.n = getattr(_HILO, "n", 0) + 1
    send._bitacora = True
    httpx.Client.send = send


_instalar_medidor_bd()


def rss_mb():
    """Memoria que usa el proceso ahora (MB). En macOS da el pico, porque el sistema no da el dato actual."""
    try:
        with open("/proc/self/status") as f:
            for linea in f:
                if linea.startswith("VmRSS:"):
                    return int(linea.split()[1]) / 1024
    except Exception:
        pass
    try:
        import resource
        import sys
        r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return r / 1048576 if sys.platform == "darwin" else r / 1024
    except Exception:
        return None


def anotar(actividad, seg, mb_antes=None, mb_despues=None, bd=(0.0, 0)):
    with _LOCK:
        t = _TIEMPOS.setdefault(actividad, {"veces": 0, "seg": 0.0, "max": 0.0, "bd_seg": 0.0, "bd_n": 0, "mb": 0.0})
        t["veces"] += 1
        t["seg"] += seg
        t["max"] = max(t["max"], seg)
        t["bd_seg"] += bd[0]
        t["bd_n"] += bd[1]
        if mb_antes is not None and mb_despues is not None:
            t["mb"] += max(mb_despues - mb_antes, 0)
        if seg >= LENTO_SEG:
            _LENTOS.append({"hora": dt.datetime.now().strftime("%H:%M:%S"), "actividad": actividad,
                            "seg": round(seg, 1), "esperando_bd": round(bd[0], 1), "consultas": bd[1]})


class medir:
    """with medir("Sección"): ...  → anota tiempo, espera a la base y memoria de ese bloque."""
    def __init__(self, actividad):
        self.actividad = actividad

    def __enter__(self):
        self.t0, self.bd0, self.mb0 = time.perf_counter(), tiempo_bd(), rss_mb()
        return self

    def __exit__(self, *exc):
        bd = tiempo_bd()
        anotar(self.actividad, time.perf_counter() - self.t0, self.mb0, rss_mb(),
               (bd[0] - self.bd0[0], bd[1] - self.bd0[1]))
        return False


def resumen():
    """Una fila por actividad, de la que más tiempo total consumió a la que menos."""
    with _LOCK:
        filas = [{"actividad": a, "veces": t["veces"], "promedio_s": round(t["seg"] / t["veces"], 2),
                  "max_s": round(t["max"], 1), "bd_promedio_s": round(t["bd_seg"] / t["veces"], 2),
                  "consultas_por_vez": round(t["bd_n"] / t["veces"], 1), "subio_mb": round(t["mb"], 1),
                  "total_s": round(t["seg"], 1)} for a, t in _TIEMPOS.items()]
    return sorted(filas, key=lambda f: -f["total_s"])


def lentos():
    with _LOCK:
        return list(reversed(_LENTOS))


if __name__ == "__main__":
    for i in range(3):
        with medir("Buscar"):
            time.sleep(0.2)
    with medir("Alta manual"):
        datos = [str(i) * 50 for i in range(200_000)]      # simula una sección que carga mucho en memoria
        time.sleep(0.4)
    for fila in resumen():
        print(fila)
