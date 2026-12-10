"""ST-09 · RNF03: el agente no supera en promedio 2 % de CPU ni 100 MB de RAM durante 1 hora de
operación normal (intervalo de reporte de 5 min y sondeo de órdenes cada 60 s, como en producción).

Se mide el proceso del agente y sus procesos hijos (PowerShell de Windows Update e inventario) con
psutil cada 2 s, igual que el Monitor de rendimiento: el % de CPU se expresa sobre la capacidad total
del equipo (todos los núcleos). Uso: python sistema/st_rnf03_consumo_agente.py [minutos]
"""
import statistics
import sys
import tempfile
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).parent))
from comun import agente, api, guardar_evidencia  # noqa: E402

MINUTOS = float(sys.argv[1]) if len(sys.argv) > 1 else 60
NUCLEOS = psutil.cpu_count()


def medir(proceso: psutil.Process, cache: dict) -> tuple[float, float]:
    """CPU (% del total del equipo) y memoria de trabajo (MB) del agente más sus hijos."""
    cpu, rss = 0.0, 0.0
    for p in [proceso, *proceso.children(recursive=True)]:
        try:
            if p.pid not in cache:
                cache[p.pid] = p
                p.cpu_percent(None)  # la primera medición de psutil es 0 por definición
            cpu += cache[p.pid].cpu_percent(None)
            rss += p.memory_info().rss
        except psutil.NoSuchProcess:
            continue
    return cpu / NUCLEOS, rss / 2**20


def main():
    with api(8021) as (url, _, _carpeta):
        datos = Path(tempfile.mkdtemp(prefix="agente_rnf03_"))
        proceso = agente(url, datos, "--sin-bandeja", esperar=False)
        p = psutil.Process(proceso.pid)
        cache, muestras = {}, []
        fin = time.monotonic() + MINUTOS * 60
        time.sleep(2)
        while time.monotonic() < fin and proceso.poll() is None:
            cpu, ram = medir(p, cache)
            muestras.append((round(time.monotonic(), 1), round(cpu, 3), round(ram, 2)))
            time.sleep(2)
        vivo = proceso.poll() is None
        proceso.terminate()
        proceso.wait(10)
    cpus, rams = [m[1] for m in muestras], [m[2] for m in muestras]
    resultado = {
        "prueba": "ST-09 RNF03 consumo del agente", "minutos": MINUTOS, "nucleos": NUCLEOS, "muestras": len(muestras),
        "agente_vivo_al_final": vivo,
        "cpu_promedio_pct": round(statistics.mean(cpus), 3), "cpu_p95_pct": round(sorted(cpus)[int(len(cpus) * .95)], 3),
        "cpu_maximo_pct": max(cpus), "ram_promedio_mb": round(statistics.mean(rams), 1), "ram_maximo_mb": max(rams),
        "limite_cpu_pct": 2.0, "limite_ram_mb": 100.0,
    }
    resultado["aprobada"] = vivo and resultado["cpu_promedio_pct"] <= 2.0 and resultado["ram_promedio_mb"] <= 100.0
    resultado["serie"] = muestras
    print(guardar_evidencia("st09_rnf03_consumo_agente", resultado))
    print({k: v for k, v in resultado.items() if k != "serie"})


if __name__ == "__main__":
    main()
