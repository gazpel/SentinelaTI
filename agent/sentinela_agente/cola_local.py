"""ColaLocalLecturas (L4, decisión D5) — RNF04: sin conexión se guardan al menos 72 h de lecturas
y se reenvían en orden cronológico, sin pérdidas ni duplicados.

Cada lectura recuerda si su hora ya se contrastó con la del servidor. Las tomadas antes de poder
hacerlo (equipo sin red y con el reloj mal puesto) se corrigen al recuperar la conexión.

Usa SQLite (incluido en Python): no hay que instalar nada en el equipo.
"""
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .modelo import Lectura


class ColaLocalLecturas:
    def __init__(self, ruta: Path | str, retencion_horas: int = 72):
        self.retencion = timedelta(hours=retencion_horas)
        self._bd = sqlite3.connect(str(ruta), check_same_thread=False)
        self._bd.execute("""CREATE TABLE IF NOT EXISTS lecturas_pendientes (
                                marca_tiempo TEXT PRIMARY KEY,   -- evita duplicados en la cola
                                contenido    TEXT NOT NULL)""")
        columnas = [c[1] for c in self._bd.execute("PRAGMA table_info(lecturas_pendientes)")]
        if "reloj_verificado" not in columnas:  # cola creada por una versión anterior del agente
            self._bd.execute("ALTER TABLE lecturas_pendientes ADD COLUMN reloj_verificado INTEGER NOT NULL DEFAULT 0")
        self._bd.commit()

    def encolar(self, l: Lectura, desfase_reloj: timedelta | None = None) -> None:
        """``desfase_reloj``: el que ya se aplicó a la marca de tiempo, o None si aún no se conoce."""
        self._insertar(l, desfase_reloj is not None)
        self._bd.commit()
        self._depurar(desfase_reloj)

    def _insertar(self, l: Lectura, verificada: bool) -> None:
        self._bd.execute("INSERT OR IGNORE INTO lecturas_pendientes (marca_tiempo, contenido, reloj_verificado) "
                         "VALUES (?, ?, ?)", (l.marca_tiempo.isoformat(), json.dumps(l.a_json()), int(verificada)))

    def corregir_reloj(self, desfase: timedelta) -> int:
        """Aplica el desfase a las lecturas con hora sin verificar. Devuelve cuántas se corrigieron."""
        filas = self._bd.execute("SELECT contenido FROM lecturas_pendientes WHERE reloj_verificado = 0").fetchall()
        with self._bd:  # una sola transacción: un corte de luz no deja la cola a medias
            if not desfase:
                self._bd.execute("UPDATE lecturas_pendientes SET reloj_verificado = 1")
                return 0
            self._bd.execute("DELETE FROM lecturas_pendientes WHERE reloj_verificado = 0")
            for (contenido,) in filas:
                lectura = Lectura.desde_json(json.loads(contenido))
                lectura.marca_tiempo += desfase
                self._insertar(lectura, True)
        return len(filas)

    def pendientes(self) -> list[Lectura]:
        filas = self._bd.execute("SELECT contenido FROM lecturas_pendientes ORDER BY marca_tiempo").fetchall()
        return [Lectura.desde_json(json.loads(f[0])) for f in filas]

    def confirmar_envio(self, l: Lectura) -> None:
        self._bd.execute("DELETE FROM lecturas_pendientes WHERE marca_tiempo = ?", (l.marca_tiempo.isoformat(),))
        self._bd.commit()

    def cantidad(self) -> int:
        return self._bd.execute("SELECT COUNT(*) FROM lecturas_pendientes").fetchone()[0]

    def _depurar(self, desfase: timedelta | None) -> None:
        """Descarta lo más antiguo que la ventana de retención (como mínimo 72 h). Si la hora local no está
        verificada, no se usa para juzgar la antigüedad de las lecturas que sí lo están."""
        limite = (datetime.now(timezone.utc) + (desfase or timedelta(0)) - self.retencion).isoformat()
        self._bd.execute("DELETE FROM lecturas_pendientes WHERE marca_tiempo < ? AND (? OR reloj_verificado = 0)",
                         (limite, desfase is not None))
        self._bd.commit()

    def cerrar(self) -> None:
        self._bd.close()
