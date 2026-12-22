// RF12 — Sesión de escritorio remoto simulada (CU07 1e). La vista sigue el estado de la orden:
// espera a que el equipo acepte la sesión (inicio), la muestra y permite terminarla (fin).
// Inicio y fin quedan en la bitácora con la entrada de la orden.
import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/cliente'
import { EtiquetaComando, MensajeError } from '../componentes/comunes.jsx'
import { fechaHora } from '../util/formato'

export default function EscritorioRemoto() {
  const { id, idComando } = useParams()
  const [orden, setOrden] = useState(null)
  const [error, setError] = useState(null)
  const [terminando, setTerminando] = useState(false)

  const cargar = useCallback(() => api(`/comandos/${idComando}`).then(setOrden).catch(setError), [idComando])
  useEffect(() => {
    cargar()
    const t = setInterval(cargar, 3000)
    return () => clearInterval(t)
  }, [cargar])

  async function terminar() {
    setTerminando(true)
    setError(null)
    try { setOrden(await api(`/comandos/${idComando}/terminar-sesion`, { metodo: 'POST' })) } catch (err) { setError(err) }
    setTerminando(false)
  }

  if (!orden) return error ? <MensajeError error={error} /> : <p className="sub">Cargando…</p>
  // «Ejecutado»: sesiones registradas antes de que existiera el estado «Simulado».
  const terminada = orden.estado === 'Simulado' || orden.estado === 'Ejecutado'
  const esperando = !orden.sesionActiva && (orden.estado === 'Pendiente' || orden.estado === 'Entregado')

  return (
    <>
      <div className="migas"><Link to="/">Parque</Link> › <Link to={`/equipos/${id}`}>{orden.nombreEquipo}</Link> › Escritorio remoto</div>
      <h1>Escritorio remoto — {orden.nombreEquipo} <EtiquetaComando estado={orden.estado} /></h1>
      <p className="sub">Sesión simulada: en esta versión no se transmite la pantalla del equipo. Se registran el inicio y el fin de la sesión en la bitácora.</p>
      <MensajeError error={error} />

      {esperando && (
        <div className="vacio" role="status">
          Esperando que el equipo acepte la sesión. El agente revisa sus órdenes cada 60 segundos.
          <div className="fila-botones"><Link className="boton" to={`/equipos/${id}`}>Volver al equipo</Link></div>
        </div>
      )}

      {orden.sesionActiva && (
        <>
          <div className="escritorio" aria-label="Vista simulada del escritorio">
            <div className="barra-sesion">
              <span>Conectado a {orden.nombreEquipo} · sesión iniciada {fechaHora(orden.inicioSesion)}</span>
              <span>Simulación</span>
            </div>
            <div className="lienzo">
              <div><b>Vista simulada del escritorio de {orden.nombreEquipo}</b>
                El usuario del equipo fue informado de la sesión. Cuando termine, pulse «Terminar sesión».</div>
            </div>
          </div>
          <div className="fila-botones">
            <button className="boton primario" disabled={terminando} onClick={terminar}>Terminar sesión</button>
          </div>
        </>
      )}

      {!esperando && !orden.sesionActiva && (
        <div className={`mensaje ${terminada ? 'exito' : 'error'}`} role="status">
          {terminada
            ? `Sesión terminada. Inicio: ${fechaHora(orden.inicioSesion)} · fin: ${fechaHora(orden.fechaResultado)} (quedó registrada en la bitácora).`
            : `La sesión no se realizó (${orden.estado}${orden.motivoFallo ? `: ${orden.motivoFallo}` : ''}).`}
          <div className="fila-botones"><Link className="boton" to={`/equipos/${id}`}>Volver al equipo</Link></div>
        </div>
      )}
    </>
  )
}
