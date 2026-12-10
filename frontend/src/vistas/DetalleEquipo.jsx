// W2 — Detalle del equipo y acciones remotas (CU05, CU07; RF03, RF04, RF06, RF08 a RF12).
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/cliente'
import { EtiquetaComando, EtiquetaEstado, MensajeError, MensajeExito, Modal } from '../componentes/comunes.jsx'
import { useSesion } from '../sesion.jsx'
import { DESENLACES_AVISO, METRICAS, fechaHora, haceCuanto, valorMetrica } from '../util/formato'

const RANGOS = [['24h', '24 h'], ['7d', '7 días'], ['30d', '30 días']]

export default function DetalleEquipo() {
  const { id } = useParams()
  const { puede } = useSesion()
  const navegar = useNavigate()
  const [equipo, setEquipo] = useState(null)
  const [lecturas, setLecturas] = useState([])
  const [umbrales, setUmbrales] = useState({})
  const [ordenes, setOrdenes] = useState([])
  const [rango, setRango] = useState('24h')
  const [error, setError] = useState(null)
  const [exito, setExito] = useState(null)
  const [dialogo, setDialogo] = useState(null)  // 'Reiniciar' | 'Apagar' | 'Formatear' | 'Instalar' | 'ActualizarSO'

  const cargarEquipo = useCallback(() => {
    api(`/equipos/${id}`).then(setEquipo).catch(setError)
    api('/comandos', { parametros: { equipo: id } }).then(setOrdenes).catch(setError)
  }, [id])

  useEffect(() => {
    cargarEquipo()
    api('/umbrales').then((us) => setUmbrales(Object.fromEntries(us.map((u) => [u.metrica, u])))).catch(() => {})
    const t = setInterval(cargarEquipo, 15000)
    return () => clearInterval(t)
  }, [cargarEquipo])

  useEffect(() => {
    api(`/equipos/${id}/lecturas`, { parametros: { rango } }).then(setLecturas).catch(setError)
  }, [id, rango])

  async function ordenar(cuerpo, mensaje) {
    setError(null)
    try {
      const orden = await api(`/equipos/${id}/comandos`, { metodo: 'POST', cuerpo })
      setDialogo(null)
      setExito(mensaje)
      cargarEquipo()
      return orden
    } catch (err) {
      setDialogo(null)
      setError(err)
      return null
    }
  }

  // RF12: la sesión simulada se abre en su propia vista, que registra el inicio y el fin.
  async function escritorioRemoto() {
    const orden = await ordenar({ tipo: 'EscritorioRemoto' }, null)
    if (orden) navegar(`/equipos/${id}/escritorio/${orden.idComando}`)
  }

  async function cancelar(orden) {
    setError(null)
    try {
      await api(`/comandos/${orden.idComando}/cancelar`, { metodo: 'POST' })
      setExito(`Se canceló la orden de ${orden.descripcion.toLowerCase()}.`)
      cargarEquipo()
    } catch (err) { setError(err) }
  }

  if (!equipo) return error ? <MensajeError error={error} /> : <p className="sub">Cargando…</p>
  const ultima = equipo.ultimaLectura

  return (
    <>
      <div className="migas"><Link to="/">Parque</Link> › {equipo.nombre}</div>
      <h1>{equipo.nombre} <EtiquetaEstado estado={equipo.estado} /></h1>
      <p className="sub">
        Último usuario: {equipo.ultimoUsuario ?? '—'} · IP {equipo.direccionIp ?? '—'} · Último reporte: {haceCuanto(equipo.fechaUltimoReporte)}
      </p>
      <MensajeError error={error} />
      <MensajeExito texto={exito} />

      {puede('OrdenarAccion') && (
        <div className="acciones">
          <button className="boton" onClick={() => setDialogo('Reiniciar')}>Reiniciar</button>
          <button className="boton" onClick={() => setDialogo('Apagar')}>Apagar</button>
          <button className="boton" onClick={() => setDialogo('Instalar')}>Instalar aplicación…</button>
          <button className="boton" onClick={() => setDialogo('ActualizarSO')}>Actualizar SO (simulado)</button>
          <button className="boton" onClick={escritorioRemoto}>Escritorio remoto (simulado)</button>
          {/* RF11 / RNF07: el formateo solo aparece para el Administrador y tiene un estilo distinto. */}
          {puede('Formatear') && <button className="boton peligro" onClick={() => setDialogo('Formatear')}>Formatear… (simulado)</button>}
        </div>
      )}

      {equipo.alertasAbiertas.length > 0 && (
        <div className="mensaje critico">
          <strong>Alertas abiertas:</strong>{' '}
          {equipo.alertasAbiertas.map((a) => a.metrica
            ? `${METRICAS[a.metrica].texto} ${valorMetrica(a.valor, METRICAS[a.metrica].unidad)} desde ${fechaHora(a.fechaApertura)}`
            : `equipo desconectado desde ${fechaHora(a.fechaApertura)}`).join(' · ')}
        </div>
      )}

      <div className="rango" role="group" aria-label="Rango de los gráficos">
        Rango de los gráficos:
        {RANGOS.map(([valor, texto]) => (
          <button key={valor} className={`boton chico ${rango === valor ? 'primario' : ''}`} aria-pressed={rango === valor} onClick={() => setRango(valor)}>{texto}</button>
        ))}
        <span className="pie">{lecturas.length} lecturas en el rango</span>
      </div>

      <div className="grilla">
        {Object.entries(METRICAS).map(([clave, m]) => (
          <Grafico key={clave} metrica={m} umbral={umbrales[clave]} lecturas={lecturas} rango={rango}
            actual={ultima ? valorMetrica(ultima[m.campo], m.unidad) : '—'} />
        ))}
        <div className="caja">
          <h3>Equipo</h3>
          <dl className="ficha">
            <dt>Modelo</dt><dd>{equipo.modelo ?? '—'}</dd>
            <dt>N.º de serie</dt><dd>{equipo.numeroSerie}</dd>
            <dt>Sistema operativo</dt><dd>{equipo.sistemaOperativo ?? '—'}</dd>
            <dt>Enrolado</dt><dd>{fechaHora(equipo.fechaEnrolamiento)}</dd>
            <dt>Discos</dt><dd>{ultima ? ultima.discos.map((d) => `${d.unidad} ${valorMetrica(d.usoPorcentaje, '%')}`).join(' · ') : '—'}</dd>
          </dl>
          <h3 className="separado">Actualizaciones del sistema</h3>
          <EstadoActualizaciones estado={equipo.estadoActualizacionSo} />
        </div>
        <Aplicaciones inventario={equipo.inventario} />
      </div>

      <h2>Órdenes recientes</h2>
      {ordenes.length === 0 ? <p className="sub">Este equipo no tiene órdenes.</p> : (
        <table className="tabla">
          <thead><tr><th>Acción</th><th>Estado</th><th>Ordenada por</th><th>Fecha de la orden</th><th>Resultado</th><th>Aviso al usuario</th><th></th></tr></thead>
          <tbody>
            {ordenes.slice(0, 10).map((o) => (
              <tr key={o.idComando}>
                <td>{o.descripcion}</td>
                <td><EtiquetaComando estado={o.estado} /></td>
                <td>{o.ordenadoPor}</td>
                <td>{fechaHora(o.fechaOrden)}</td>
                <td>{o.fechaResultado ? fechaHora(o.fechaResultado) : '—'}{o.motivoFallo && <div className="pie">{o.motivoFallo}</div>}</td>
                <td>{o.desenlaceAviso ? DESENLACES_AVISO[o.desenlaceAviso] : '—'}</td>
                <td className="celda-botones">
                  {o.estado === 'Pendiente' && <button className="boton chico" onClick={() => cancelar(o)}>Cancelar orden</button>}
                  {o.tipo === 'EscritorioRemoto' && o.estado === 'Entregado' &&
                    <Link className="boton chico" to={`/equipos/${id}/escritorio/${o.idComando}`}>Abrir sesión</Link>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {(dialogo === 'Reiniciar' || dialogo === 'Apagar') && (
        <ConfirmacionApagado modo={dialogo} equipo={equipo} onCerrar={() => setDialogo(null)}
          onConfirmar={() => ordenar({ tipo: 'ReiniciarApagar', modo: dialogo },
            `Orden de ${dialogo === 'Reiniciar' ? 'reinicio' : 'apagado'} creada. El equipo la recibirá en su próximo sondeo (≤ 60 s).`)} />
      )}
      {dialogo === 'Instalar' && (
        <SeleccionAplicacion equipo={equipo} onCerrar={() => setDialogo(null)}
          onConfirmar={(app) => ordenar({ tipo: 'InstalarApp', idAplicacion: app.idAplicacion },
            `Orden de instalación de ${app.nombre} creada. Cuando termine, la aplicación aparecerá en el inventario del equipo.`)} />
      )}
      {dialogo === 'ActualizarSO' && (
        <ConfirmacionActualizacion equipo={equipo} onCerrar={() => setDialogo(null)}
          onConfirmar={() => ordenar({ tipo: 'ActualizarSO' }, 'Orden de actualización del SO (simulada) creada y registrada en la bitácora.')} />
      )}
      {dialogo === 'Formatear' && (
        <ConfirmacionFormateo equipo={equipo} onCerrar={() => setDialogo(null)}
          onConfirmar={(nombre) => ordenar({ tipo: 'Formatear', nombreConfirmado: nombre },
            'Orden de formateo (simulado) creada y registrada en la bitácora.')} />
      )}
    </>
  )
}

function Grafico({ metrica, umbral, lecturas, rango, actual }) {
  const formatoEje = (iso) => new Date(iso).toLocaleString('es-CL', rango === '24h'
    ? { hour: '2-digit', minute: '2-digit' } : { day: '2-digit', month: '2-digit' })
  const sinDatos = lecturas.every((l) => l[metrica.campo] === null || l[metrica.campo] === undefined)
  return (
    <div className="caja">
      <h3>{metrica.texto} <span className="valor-actual">{actual}</span></h3>
      {sinDatos ? <div className="sin-datos">{lecturas.length ? 'Sensor no disponible en este equipo' : 'Sin lecturas en el rango'}</div> : (
        <ResponsiveContainer width="100%" height={150}>
          <LineChart data={lecturas} margin={{ top: 6, right: 12, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="#e3e7e8" vertical={false} />
            <XAxis dataKey="marcaTiempo" tickFormatter={formatoEje} minTickGap={40} fontSize={11} />
            <YAxis fontSize={11} domain={metrica.unidad === '%' ? [0, 100] : ['auto', 'auto']} />
            <Tooltip labelFormatter={fechaHora} formatter={(v) => [valorMetrica(v, metrica.unidad), metrica.texto]} />
            {umbral && <ReferenceLine y={umbral.advertencia} stroke="#b7791f" strokeDasharray="4 3" />}
            {umbral && <ReferenceLine y={umbral.critico} stroke="#b02a2a" strokeDasharray="4 3" />}
            <Line type="monotone" dataKey={metrica.campo} stroke="#1F6F78" dot={false} strokeWidth={1.6} isAnimationActive={false} connectNulls={false} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}

function ConfirmacionApagado({ modo, equipo, onCerrar, onConfirmar }) {
  const [enviando, setEnviando] = useState(false)
  const verbo = modo === 'Reiniciar' ? 'reiniciará' : 'apagará'
  return (
    <Modal titulo={`${modo} ${equipo.nombre}`} onCerrar={onCerrar}>
      {(refCancelar) => (
        <>
          <p>El equipo se {verbo}. Qué ocurrirá:</p>
          <ul>
            <li>La orden queda <b>Pendiente</b> hasta que el equipo la reciba; mientras tanto puede cancelarla.</li>
            <li>El usuario del equipo recibe un aviso con cuenta regresiva de 5 minutos, que puede posponer una vez 30 minutos.</li>
            <li>La orden queda registrada en la bitácora con su nombre.</li>
          </ul>
          {equipo.estado === 'Desconectado' && <div className="mensaje aviso">El equipo está desconectado: la orden se entregará cuando vuelva a reportar (o expirará en 24 h).</div>}
          <div className="fila-botones">
            <button className="boton primario" ref={refCancelar} onClick={onCerrar}>Cancelar</button>
            <button className="boton" disabled={enviando} onClick={() => { setEnviando(true); onConfirmar() }}>{modo} equipo</button>
          </div>
        </>
      )}
    </Modal>
  )
}

function ConfirmacionFormateo({ equipo, onCerrar, onConfirmar }) {
  const [nombre, setNombre] = useState('')
  const [enviando, setEnviando] = useState(false)
  const coincide = nombre === equipo.nombre
  return (
    <Modal titulo={`Formatear ${equipo.nombre}`} onCerrar={onCerrar}>
      {(refCancelar) => (
        <>
          <div className="advertencia"><b>Esta acción borra todo el contenido del equipo y no se puede deshacer.</b><br />En esta versión del prototipo la ejecución es simulada.</div>
          <p>Qué ocurrirá:</p>
          <ul>
            <li>La orden queda <b>Pendiente</b> hasta que el equipo la reciba; mientras tanto puede cancelarla desde «Acciones».</li>
            <li>El usuario del equipo recibe un aviso con cuenta regresiva de 5 minutos antes de la ejecución.</li>
            <li>La orden queda registrada en la bitácora con su nombre.</li>
          </ul>
          <label>Para confirmar, escriba el nombre del equipo:
            <input value={nombre} onChange={(e) => setNombre(e.target.value)} autoComplete="off" spellCheck={false} />
          </label>
          {nombre && !coincide && <div className="pie error-texto">El nombre no coincide todavía.</div>}
          <div className="fila-botones">
            <button className="boton primario" ref={refCancelar} onClick={onCerrar}>Cancelar</button>
            <button className="boton peligro" disabled={!coincide || enviando} onClick={() => { setEnviando(true); onConfirmar(nombre) }}>Formatear equipo</button>
          </div>
        </>
      )}
    </Modal>
  )
}

// RF04: «No disponible» si Windows Update no respondió (no se muestra 0, que significaría «al día»).
function EstadoActualizaciones({ estado }) {
  if (!estado) return <p className="pie">El equipo todavía no informa sus actualizaciones (se reportan cada 24 h).</p>
  const pendientes = estado.pendientes
  return (
    <dl className="ficha">
      <dt>Pendientes</dt>
      <dd>{pendientes === null ? 'No disponible' : pendientes === 0 ? 'Al día (0 pendientes)' : <b>{pendientes} pendientes</b>}</dd>
      <dt>Última instalada</dt><dd>{fechaHora(estado.fechaUltimaInstalada)}</dd>
      <dt>Informado</dt><dd>{haceCuanto(estado.fechaReporte)}</dd>
    </dl>
  )
}

// RF03: aplicaciones instaladas con búsqueda (un equipo típico tiene más de cien).
function Aplicaciones({ inventario }) {
  const [texto, setTexto] = useState('')
  if (!inventario) {
    return <div className="caja"><h3>Aplicaciones instaladas</h3><p className="pie">El equipo todavía no informa su inventario (se reporta al enrolarse y cada 24 h).</p></div>
  }
  const filtro = texto.trim().toLowerCase()
  const visibles = inventario.aplicaciones.filter((a) => !filtro || `${a.nombre} ${a.editor ?? ''}`.toLowerCase().includes(filtro))
  return (
    <div className="caja">
      <h3>Aplicaciones instaladas <span className="valor-actual">{inventario.aplicaciones.length}</span></h3>
      <input className="ancho-completo" placeholder="Buscar por nombre o editor" value={texto} onChange={(e) => setTexto(e.target.value)} aria-label="Buscar aplicación instalada" />
      <div className="lista-apps">
        <table className="tabla compacta">
          <thead><tr><th>Nombre</th><th>Versión</th><th>Editor</th></tr></thead>
          <tbody>
            {visibles.map((a, i) => <tr key={`${a.nombre}-${i}`}><td>{a.nombre}</td><td>{a.version ?? '—'}</td><td>{a.editor ?? '—'}</td></tr>)}
            {visibles.length === 0 && <tr><td colSpan={3}>Ninguna aplicación coincide con «{texto}».</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="pie">Informado {haceCuanto(inventario.fechaReporte)}.</p>
    </div>
  )
}

// RF09: solo se puede elegir una aplicación del catálogo aprobado (no hay campo de texto libre).
function SeleccionAplicacion({ equipo, onCerrar, onConfirmar }) {
  const [catalogo, setCatalogo] = useState(null)
  const [error, setError] = useState(null)
  const [elegida, setElegida] = useState('')
  const [enviando, setEnviando] = useState(false)
  useEffect(() => { api('/catalogo').then(setCatalogo).catch(setError) }, [])
  const app = catalogo?.find((a) => a.idAplicacion === elegida)
  const yaInstalada = app && equipo.inventario?.aplicaciones.some((a) => a.nombre.toLowerCase().includes(app.nombre.toLowerCase()))
  return (
    <Modal titulo={`Instalar una aplicación en ${equipo.nombre}`} onCerrar={onCerrar}>
      {(refCancelar) => (
        <>
          <MensajeError error={error} />
          <label>Aplicación del catálogo aprobado por la organización:
            <select value={elegida} onChange={(e) => setElegida(e.target.value)}>
              <option value="">Seleccione una aplicación…</option>
              {(catalogo ?? []).map((a) => <option key={a.idAplicacion} value={a.idAplicacion}>{a.nombre}{a.editor ? ` — ${a.editor}` : ''}</option>)}
            </select>
          </label>
          <p>Qué ocurrirá:</p>
          <ul>
            <li>El equipo instala la aplicación en segundo plano, <b>sin interrumpir al usuario</b> (no se muestra aviso).</li>
            <li>Al terminar, la aplicación aparece en el inventario del equipo.</li>
            <li>La orden queda registrada en la bitácora con su nombre.</li>
          </ul>
          {yaInstalada && <div className="mensaje aviso">Según el último inventario, {app.nombre} ya está instalada en este equipo.</div>}
          <div className="fila-botones">
            <button className="boton primario" ref={refCancelar} onClick={onCerrar}>Cancelar</button>
            <button className="boton" disabled={!app || enviando} onClick={() => { setEnviando(true); onConfirmar(app) }}>Instalar</button>
          </div>
        </>
      )}
    </Modal>
  )
}

function ConfirmacionActualizacion({ equipo, onCerrar, onConfirmar }) {
  const [enviando, setEnviando] = useState(false)
  const pendientes = equipo.estadoActualizacionSo?.pendientes
  return (
    <Modal titulo={`Actualizar el sistema operativo de ${equipo.nombre}`} onCerrar={onCerrar}>
      {(refCancelar) => (
        <>
          <div className="mensaje aviso">En esta versión la actualización es <b>simulada</b>: la orden recorre todo su ciclo pero el equipo no se modifica.</div>
          {pendientes !== undefined && pendientes !== null && <p>El equipo informa <b>{pendientes}</b> actualizaciones pendientes.</p>}
          <ul>
            <li>El usuario del equipo recibe un aviso con cuenta regresiva de 5 minutos, que puede posponer una vez 30 minutos.</li>
            <li>La orden queda registrada en la bitácora con su nombre.</li>
          </ul>
          <div className="fila-botones">
            <button className="boton primario" ref={refCancelar} onClick={onCerrar}>Cancelar</button>
            <button className="boton" disabled={enviando} onClick={() => { setEnviando(true); onConfirmar() }}>Actualizar (simulado)</button>
          </div>
        </>
      )}
    </Modal>
  )
}
