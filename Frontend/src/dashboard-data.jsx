import React, { useEffect, useState } from 'react';
import { CalendarPlus, ChevronLeft, ChevronRight } from 'lucide-react';
import { Badge, Button, Empty, ErrorBox, Field } from './components';
import { dateTime, errorText, formLabel } from './domain';

export function useApiQuery(api, path, revision = 0) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    const abort = new AbortController();
    api(path, { signal: abort.signal }).then(
      data => { if (!abort.signal.aborted) setResult({ path, revision, data, error: '' }); },
      error => { if (!abort.signal.aborted) setResult({ path, revision, data: null, error: errorText(error) }); },
    );
    return () => abort.abort();
  }, [api, path, revision]);
  if (result?.path !== path) return { data: null, error: '', loading: true };
  return { data: result.data, error: result.revision === revision ? result.error : '', loading: result.revision !== revision };
}

export function Pager({ page, total, size, onChange, loading }) {
  const last = total == null ? null : Math.max(1, Math.ceil(total / size));
  useEffect(() => {
    if (!loading && last !== null && page > last) onChange(last);
  }, [last, loading, page, onChange]);
  if (last === null || last <= 1) return null;
  return <nav className="pagination" aria-label="Paginación">
    <Button disabled={loading || page <= 1} onClick={() => onChange(page - 1)}><ChevronLeft size={16}/>Anterior</Button>
    <span aria-live="polite">Página {page} de {last} · {total} registros</span>
    <Button disabled={loading || page >= last} onClick={() => onChange(page + 1)}>Siguiente<ChevronRight size={16}/></Button>
  </nav>;
}

const healthMetrics = {
  steps: { label: 'Pasos', unit: 'pasos' },
  heart_rate_mean: { label: 'Pulso', unit: 'lpm' },
  sleep_minutes: { label: 'Sueño', unit: 'min' },
};
const healthValue = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 1 });
const healthSources = { fitpro: 'FitPro · smartwatch', gadgetbridge: 'Gadgetbridge · smartwatch' };

export function ParticipantHealth({ code, api, revision }) {
  const [metric, setMetric] = useState('steps');
  const [page, setPage] = useState(1);
  const size = 20;
  const path = `/participants/${encodeURIComponent(code)}/health-observations?metric=${metric}&page=${page}&size=${size}`;
  const { data, loading, error } = useApiQuery(api, path, revision);
  return <section aria-label="Datos de salud">
    <div className="manage-heading"><div><h3>Mediciones de salud</h3><p>Origen y hora de cada registro. Hora de Lima.</p></div></div>
    <div className="detail-nav" role="group" aria-label="Métrica de salud">
      {Object.entries(healthMetrics).map(([key, option]) => (
        <Button key={key} aria-pressed={metric === key}
          onClick={() => { setMetric(key); setPage(1); }}>{option.label}</Button>
      ))}
    </div>
    <ErrorBox>{error}</ErrorBox>
    {data?.items.length > 0 && <div className="table-wrap"><table>
      <thead><tr><th scope="col">MEDICIÓN</th><th scope="col">ORIGEN</th><th scope="col">INICIO</th><th scope="col">FIN</th><th scope="col">RECIBIDO</th></tr></thead>
      <tbody>{data.items.map(item => <tr key={item.id}>
        <td>{healthValue.format(item.value)} {healthMetrics[metric].unit}</td>
        <td>{healthSources[item.source] ?? 'Health Connect'}</td>
        <td>{dateTime(item.window_start)}</td>
        <td>{dateTime(item.window_end)}</td>
        <td>{dateTime(item.received_at)}</td>
      </tr>)}</tbody>
    </table></div>}
    {!data?.items.length && !error && <Empty>{loading ? 'Consultando mediciones…' : 'Aún no hay mediciones de este tipo.'}</Empty>}
    <Pager page={page} total={data?.total} size={size} onChange={setPage} loading={loading}/>
  </section>;
}

function dateInLima(date = new Date()) {
  const parts = new Intl.DateTimeFormat('en', {
    timeZone: 'America/Lima', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(date);
  return ['year', 'month', 'day'].map(type => parts.find(part => part.type === type).value).join('-');
}

const emaStatuses = {
  scheduled: 'Programado', delivered: 'Entregado', answered: 'Respondido',
  answered_late: 'Respondido fuera de plazo', cancelled: 'Cancelado', expired: 'Vencido',
};
const isLivePrompt = prompt => ['scheduled', 'delivered'].includes(prompt.status) && Date.parse(prompt.expires_at) > Date.now();

export function ParticipantCalendar({ code, api, revision, canManage, onChanged }) {
  const [view, setView] = useState('upcoming');
  const [page, setPage] = useState(1);
  const [showForm, setShowForm] = useState(false);
  const [cancel, setCancel] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const root = `/participants/${encodeURIComponent(code)}/ema-schedule`;
  const { data, error: queryError, loading } = useApiQuery(api, `${root}?view=${view}&page=${page}&size=10`, revision);

  async function schedule(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const body = Object.fromEntries([...form].map(([name, value]) => [name, name === 'start_date' ? value : Number(value)]));
      if (body.window_end_hour <= body.window_start_hour) throw new Error('La hora de fin debe ser posterior a la de inicio.');
      const prompts = await api(root, { method: 'POST', body });
      setNotice(`${prompts.length} ${prompts.length === 1 ? 'aviso programado' : 'avisos programados'}.`);
      setView('upcoming');
      setPage(1);
      setShowForm(false);
      onChanged();
    } catch (problem) { setError(errorText(problem)); }
    finally { setBusy(false); }
  }

  async function confirmCancellation() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api(`${root}/${encodeURIComponent(cancel.id)}/cancel`, { method: 'POST' });
      setCancel(null);
      setNotice('Aviso cancelado.');
      onChanged();
    } catch (problem) { setError(errorText(problem)); }
    finally { setBusy(false); }
  }

  return <section aria-label="Calendario EMA">
    <div className="manage-heading"><div><h3>Calendario EMA</h3><p>Check-ins programados para este participante. Hora de Lima.</p></div>
      {canManage && <Button primary disabled={busy || showForm || !!cancel} onClick={() => setShowForm(true)}><CalendarPlus size={16}/>Programar avisos</Button>}
    </div>
    <ErrorBox>{error || queryError}</ErrorBox>
    {notice && <p className="inline-note" role="status">{notice}</p>}
    {showForm && <form className="detail-box stack-form calendar-form" onSubmit={schedule}>
      <div className="form-pairs">
        <Field label="Fecha de inicio" type="date" name="start_date" required min={dateInLima()}
          defaultValue={dateInLima(new Date(Date.now() + 86_400_000))}/>
        <Field label="Número de días" type="number" name="days" required min="1" max="120" defaultValue="7"/>
        <Field label="Avisos por día" type="number" name="prompts_per_day" required min="1" max="10" defaultValue="3"/>
        <Field label="Vigencia en minutos" type="number" name="expiry_minutes" required min="10" max="240" defaultValue="60"/>
        <Field label="Hora de inicio (0–23)" type="number" name="window_start_hour" required min="0" max="23" defaultValue="9"/>
        <Field label="Hora de fin (1–24)" type="number" name="window_end_hour" required min="1" max="24" defaultValue="21"/>
      </div>
      <div className="action-row"><Button disabled={busy} onClick={() => setShowForm(false)}>Cancelar</Button>
        <Button primary type="submit" disabled={busy}>{busy ? 'Programando…' : 'Confirmar programación'}</Button></div>
    </form>}
    <div className="management-filters"><Field label="Mostrar"><select value={view} onChange={event => {
      setView(event.target.value); setPage(1);
    }}><option value="upcoming">Avisos vigentes</option><option value="all">Historial completo</option></select></Field></div>
    {data?.items.length > 0 && <div className="table-wrap"><table><thead><tr><th>PROGRAMADO</th><th>VENCE</th><th>ESTADO</th>{canManage && <th>ACCIÓN</th>}</tr></thead>
      <tbody>{data.items.map(prompt => {
        const live = isLivePrompt(prompt);
        const status = !live && ['scheduled', 'delivered'].includes(prompt.status) ? 'expired' : prompt.status;
        return <tr key={prompt.id}><td>{dateTime(prompt.scheduled_at)}</td><td>{dateTime(prompt.expires_at)}</td>
          <td><Badge tone={status === 'answered' ? 'green' : 'neutral'}>{emaStatuses[status] || status}</Badge></td>
          {canManage && <td>{live && <button className="view-btn" disabled={busy || showForm || !!cancel} onClick={() => setCancel(prompt)}>Cancelar aviso</button>}</td>}</tr>;
      })}</tbody></table></div>}
    {!data?.items.length && !queryError && <Empty>{loading ? 'Cargando avisos…' : 'No hay avisos para esta vista.'}</Empty>}
    {cancel && <section className="confirm-panel" aria-label="Confirmar cancelación"><h3>¿Cancelar este aviso?</h3>
      <p>El check-in del {dateTime(cancel.scheduled_at)} dejará de estar disponible en Android.</p>
      <div className="action-row"><Button onClick={() => setCancel(null)} disabled={busy}>Conservar aviso</Button>
        <Button primary onClick={confirmCancellation} disabled={busy}>{busy ? 'Cancelando…' : 'Sí, cancelar aviso'}</Button></div>
    </section>}
    <Pager page={page} total={data?.total} size={10} onChange={setPage} loading={loading}/>
  </section>;
}

export function ResponseItems({ code, response, api }) {
  const { data, error, loading } = useApiQuery(api, `/participants/${encodeURIComponent(code)}/responses/${encodeURIComponent(response.id)}/items`);
  return <section className="detail-box item-results" aria-label={`Respuestas de ${formLabel(response.instrument_code)}`}>
    <h3>{formLabel(response.instrument_code)} · {dateTime(response.completed_at)}</h3>
    <ErrorBox>{error}</ErrorBox>
    {loading && <p className="muted">Consultando las respuestas…</p>}
    {data?.length > 0 && <>
      <p className="small-note">Valores registrados por ítem. La consulta queda en la auditoría.</p>
      <dl className="item-grid">{data.map(item => <div key={item.item_no}><dt>Ítem {item.item_no}</dt><dd>{item.value}</dd></div>)}</dl>
    </>}
    {data?.length === 0 && <Empty>Esta respuesta no tiene valores por ítem.</Empty>}
  </section>;
}

const riskTone = { alto: 'red', moderado: 'amber', bajo: 'green' };
const percent = new Intl.NumberFormat('es-PE', { style: 'percent', maximumFractionDigits: 1 });

export function PredictionHistory({ code, api, revision, canEstimate }) {
  const [page, setPage] = useState(1);
  const [estimate, setEstimate] = useState(null);
  const [estimateError, setEstimateError] = useState('');
  const [estimating, setEstimating] = useState(false);
  const path = `/participants/${encodeURIComponent(code)}/predictions`;
  const { data, error, loading } = useApiQuery(api, `${path}?page=${page}&size=10`, revision);

  async function calculateEstimate() {
    setEstimating(true);
    setEstimate(null);
    setEstimateError('');
    try {
      setEstimate(await api(`${path}/estimate`, { method: 'POST', body: {} }));
    } catch (e) {
      setEstimateError(errorText(e));
    } finally {
      setEstimating(false);
    }
  }

  return <section aria-label="Historial de predicciones">
    {canEstimate && <div className="detail-box">
      <div className="manage-heading">
        <div><h3>Estimación experimental</h3><p>Modelo entrenado con datos sintéticos. Uso de prueba.</p></div>
        <Button onClick={calculateEstimate} disabled={estimating}>{estimating ? 'Calculando…' : 'Calcular estimación'}</Button>
      </div>
      <ErrorBox>{estimateError}</ErrorBox>
      {estimate && <div aria-live="polite">
        <p>Semana del {estimate.week_start} · {estimate.observed_indicators} de {estimate.total_indicators} indicadores registrados</p>
        <p>Nivel experimental <Badge>{estimate.risk_level}</Badge> · Puntaje para riesgo alto {percent.format(estimate.score)}</p>
      </div>}
    </div>}
    <div className="manage-heading"><div><h3>Historial de predicciones</h3><p>Resultados del modelo para revisión profesional.</p></div></div>
    <ErrorBox>{error}</ErrorBox>
    {data?.items.length > 0 && <div className="table-wrap"><table><thead><tr><th>SEMANA</th><th>MODELO</th><th>PUNTAJE</th><th>UMBRAL</th><th>NIVEL REGISTRADO</th></tr></thead>
      <tbody>{data.items.map(row => <tr key={row.id}><td>{row.week_start}</td><td>{row.model_name} <small>v{row.model_version}</small></td>
        <td>{percent.format(row.score)}</td><td>{percent.format(row.threshold)}</td>
        <td><Badge tone={riskTone[row.risk_level]}>{row.risk_level}</Badge>{row.clinical_bypass && <small className="cell-note">Regla clínica aplicada</small>}</td></tr>)}</tbody></table></div>}
    {!data?.items.length && !error && <Empty>{loading ? 'Cargando predicciones…' : 'Todavía no hay predicciones para este participante.'}</Empty>}
    <Pager page={page} total={data?.total} size={10} onChange={setPage} loading={loading}/>
  </section>;
}

const auditLabels = {
  login: 'Inicio de sesión', 'staff.create': 'Creación de acceso', 'participant.enroll': 'Inscripción de participante',
  'participant.app_access': 'Configuración de acceso a Android', 'participant.withdraw': 'Retiro de participante',
  'study_request.approve': 'Aprobación de solicitud', 'study_request.decline': 'Rechazo de solicitud',
  'participant.purge': 'Eliminación de datos de participante', 'identity.reveal': 'Consulta de contacto',
  'questionnaire.items.view': 'Consulta de respuestas por ítem', 'alert.acknowledge': 'Alerta en revisión',
  'alert.referred': 'Derivación de alerta', 'alert.closed': 'Cierre de alerta', 'ema.schedule': 'Programación EMA',
  'ema.cancel': 'Cancelación de aviso EMA', 'device.register': 'Registro de dispositivo', 'device.login': 'Inicio de sesión del dispositivo',
  'device.revoke': 'Revocación de dispositivo', 'predictions.store': 'Registro de predicciones',
  'predictions.estimate': 'Cálculo de estimación experimental',
};
const auditTargets = { participant: 'Participante', staff: 'Personal', alert: 'Alerta', device: 'Dispositivo', model: 'Modelo', response: 'Respuesta', study_request: 'Solicitud' };

export function AuditView({ api, revision }) {
  const [action, setAction] = useState('');
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page, size: 20, ...(action ? { action } : {}) });
  const { data, error, loading } = useApiQuery(api, `/audit?${params}`, revision);
  return <>
    <div className="page-heading"><div><h1>Auditoría</h1><p>Registro de accesos y operaciones del estudio.</p></div></div>
    <section className="card management-card">
      <div className="management-filters"><Field label="Operación"><select value={action} onChange={event => {
        setAction(event.target.value); setPage(1);
      }}><option value="">Todas las operaciones</option>{Object.entries(auditLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field></div>
      <ErrorBox>{error}</ErrorBox>
      {data?.items.length > 0 && <div className="table-wrap"><table><thead><tr><th>FECHA (LIMA)</th><th>RESPONSABLE</th><th>OPERACIÓN</th><th>REGISTRO</th></tr></thead>
        <tbody>{data.items.map(entry => <tr key={entry.id}><td>{dateTime(entry.at)}</td><td>{entry.staff_name || 'Sistema'}</td>
          <td>{auditLabels[entry.action] || entry.action}</td><td>{auditTargets[entry.target_type] || entry.target_type || '—'}
            {entry.target_id && <small className="cell-note">{entry.target_id}</small>}</td></tr>)}</tbody></table></div>}
      {!data?.items.length && !error && <Empty>{loading ? 'Cargando auditoría…' : 'No hay registros para este filtro.'}</Empty>}
      <Pager page={page} total={data?.total} size={20} onChange={setPage} loading={loading}/>
    </section>
  </>;
}
