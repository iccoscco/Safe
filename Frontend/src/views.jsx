import React, { useEffect, useState } from 'react';
import { Bell, CheckCircle2 } from 'lucide-react';
import { Badge, Button, Empty, ErrorBox, Field, Modal } from './components';
import { activeAlert, clinicalRole, dateTime, enrollRole, errorText, formLabel, roleLabel, selectedResponses, severity, statuses } from './domain';
import { Pager, ParticipantCalendar, ParticipantHealth, PredictionHistory, ResponseItems, useApiQuery } from './dashboard-data';
const enc = encodeURIComponent;

function AppAccessFields({ email, password, required, onEmail, onPassword }) {
  return <>
    <Field label={required ? 'Correo para la app' : 'Correo para la app (opcional)'}
      type="email" autoComplete="off" required={required} value={email} onChange={e=>onEmail(e.target.value)}/>
    <Field label="Contraseña para la app (opcional)" type="password" autoComplete="new-password"
      minLength={12} maxLength={128} disabled={!email.trim()} value={password} onChange={e=>onPassword(e.target.value)}/>
  </>;
}

export function ParticipantModal({ code, api, user, revision, onClose, onChanged }) {
  const [data,setData]=useState(null); const [error,setError]=useState(''); const [busy,setBusy]=useState(false); const [identity,setIdentity]=useState(null);
  const [editingAccess,setEditingAccess]=useState(false); const [accessSaved,setAccessSaved]=useState(false);
  const [email,setEmail]=useState(''); const [password,setPassword]=useState('');
  const [confirm,setConfirm]=useState(null); const [reason,setReason]=useState('');
  const [panel, setPanel] = useState('summary');
  const [response, setResponse] = useState(null);
  const clinical = clinicalRole(user.role);
  useEffect(()=>{const ac=new AbortController();setError('');
    Promise.all([api(`/participants/${enc(code)}`,{signal:ac.signal}),api(`/participants/${enc(code)}/responses`,{signal:ac.signal}),api(`/participants/${enc(code)}/devices`,{signal:ac.signal})])
      .then(([summary,responses,devices])=>{if(!ac.signal.aborted)setData({summary,responses:selectedResponses(responses),devices});})
      .catch(e=>{if(!ac.signal.aborted)setError(errorText(e));});return()=>ac.abort();
  },[code,api,revision]);
  async function perform() {
    setBusy(true);setError('');
    try {
      if(confirm.type==='revoke')await api(`/devices/${enc(confirm.id)}/revoke`,{method:'POST',body:{}});
      if(confirm.type==='withdraw')await api(`/participants/${enc(code)}/withdraw`,{method:'POST',body:{reason:reason.trim(),purge_identity:true,purge_data:false}});
      setConfirm(null);onChanged();
    }catch(e){setError(errorText(e));}finally{setBusy(false);}
  }
  async function saveAccess(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api(`/participants/${enc(code)}/app-access`, {
        method: 'PUT', body: { email: email.trim(), ...(password ? { password } : {}) },
      });
      setEditingAccess(false);
      setEmail('');
      setPassword('');
      setAccessSaved(true);
    } catch(e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function reveal() { setBusy(true);setError('');try{setIdentity(await api(`/participants/${enc(code)}/identity`));}catch(e){setError(errorText(e));}finally{setBusy(false);} }
  return <Modal title={`Participante ${code}`} onClose={()=>{if(!busy)onClose();}} wide><ErrorBox>{error}</ErrorBox>{!data ? <Empty>{error?'No se pudo cargar la ficha.':'Cargando ficha…'}</Empty> : <>
    <div className="detail-nav" role="group" aria-label="Secciones del participante">
      <Button aria-pressed={panel === 'summary'} onClick={() => setPanel('summary')}>Resumen</Button>
      {clinical && <Button aria-pressed={panel === 'health'} onClick={() => { setPanel('health'); setResponse(null); }} disabled={busy}>Datos de salud</Button>}
      <Button aria-pressed={panel === 'ema'} onClick={() => { setPanel('ema'); setResponse(null); }} disabled={busy}>Calendario EMA</Button>
      {clinical && <Button aria-pressed={panel === 'predictions'} onClick={() => { setPanel('predictions'); setResponse(null); }} disabled={busy}>Predicciones</Button>}
    </div>
    {panel === 'health' && clinical && <ParticipantHealth code={code} api={api} revision={revision}/>}
    {panel === 'ema' && <ParticipantCalendar code={code} api={api} revision={revision} canManage={enrollRole(user.role) && data.summary.participant.status !== 'withdrawn'} onChanged={onChanged}/>}
    {panel === 'predictions' && clinical && <PredictionHistory key={code} code={code} api={api} revision={revision}
      canEstimate={data.summary.participant.status !== 'withdrawn'}/>}
    {panel === 'summary' && <>
    <div className="detail-stats"><div><small>Dispositivos</small><b>{data.summary.devices}</b></div><div><small>Respuestas totales</small><b>{data.summary.responses_total}</b></div><div><small>Alertas abiertas</small><b>{data.summary.open_alerts}</b></div></div>
    <div className="meta-grid"><div><small>Cohorte</small><b>{data.summary.participant.cohort||'—'}</b></div><div><small>Último contacto</small><b>{dateTime(data.summary.last_seen_at)}</b></div><div><small>Inscripción</small><b>{dateTime(data.summary.participant.enrolled_at)}</b></div><div><small>Consentimiento</small><b>{data.summary.participant.consent_version}</b></div><div><small>Adherencia EMA</small><b>{data.summary.ema_adherence == null ? '—' : new Intl.NumberFormat('es-PE', { style: 'percent', maximumFractionDigits: 1 }).format(data.summary.ema_adherence)}</b></div></div>
    <h3 className="subheading">Resultados recibidos · cuatro instrumentos</h3><div className="table-wrap"><table><thead><tr><th>INSTRUMENTO</th><th>FECHA (LIMA)</th><th>PUNTAJE REGISTRADO</th>{clinical && <th>RESPUESTAS</th>}</tr></thead><tbody>{data.responses.map(r=><tr key={r.id}><td>{formLabel(r.instrument_code)}</td><td>{dateTime(r.completed_at)}</td><td>{r.total_score ?? '—'}</td>{clinical && <td><button className="view-btn" aria-expanded={response?.id === r.id} onClick={() => setResponse(response?.id === r.id ? null : r)}>{response?.id === r.id ? 'Ocultar ítems' : 'Ver ítems'}</button></td>}</tr>)}</tbody></table></div>{!data.responses.length&&<Empty>No hay respuestas de estos cuatro instrumentos.</Empty>}
    {clinical && response && <ResponseItems key={response.id} code={code} response={response} api={api}/>}
    <p className="small-note">Valores devueltos por el servidor para revisión profesional; no son diagnósticos. El total superior incluye todas las respuestas del participante.</p>
    <h3 className="subheading">Dispositivos registrados</h3>{data.devices.map(d=><div className="device-line" key={d.id}><div><b>{d.model||d.kind}</b><small>{d.platform||'Sin plataforma'} · Último contacto: {dateTime(d.last_seen_at)}</small></div>{d.revoked_at?<Badge>Revocado</Badge>:enrollRole(user.role)?<button className="view-btn" disabled={busy} onClick={()=>setConfirm({type:'revoke',id:d.id})}>Revocar</button>:<Badge tone="green">Registrado</Badge>}</div>)}{!data.devices.length&&<Empty>No hay dispositivos registrados.</Empty>}
    {clinicalRole(user.role)&&<section className="detail-section"><h3>Contacto del participante</h3>{!identity?<Button onClick={reveal} disabled={busy}>Consultar contacto autorizado</Button>:<div className="detail-box"><p>{identity.full_name||'Sin nombre registrado'}</p><p>{identity.email||'Sin correo'} · {identity.phone||'Sin teléfono'}</p></div>}<p className="small-note">Esta consulta queda registrada en la auditoría del backend.</p></section>}
    {data.summary.participant.status!=='withdrawn'&&<div className="action-row">{enrollRole(user.role)&&<Button disabled={busy||editingAccess} onClick={()=>{setEditingAccess(true);setAccessSaved(false);}}>Configurar acceso a la app</Button>}{user.role==='admin'&&<button className="danger-button" disabled={busy||editingAccess} onClick={()=>setConfirm({type:'withdraw'})}>Retirar participante</button>}</div>}
    {editingAccess&&<form className="detail-section stack-form" onSubmit={saveAccess}>
      <h3>Acceso a la app</h3>
      <p className="small-note">El participante usará este correo para entrar. Para actualizar la contraseña, escribe el correo que ya autorizaste.</p>
      <AppAccessFields email={email} password={password} required onEmail={setEmail} onPassword={setPassword}/>
      <div className="action-row"><Button disabled={busy} onClick={()=>{setEditingAccess(false);setEmail('');setPassword('');}}>Cancelar</Button>
        <Button primary type="submit" disabled={busy||!email.trim()}>{busy?'Guardando…':'Guardar acceso'}</Button></div>
    </form>}
    {accessSaved&&<p className="small-note" role="status">Se guardó el acceso a la app.</p>}
    {confirm&&<section className="confirm-panel"><h3>{confirm.type==='revoke'?'¿Revocar este dispositivo?':'¿Retirar al participante?'}</h3><p>{confirm.type==='revoke'?'El dispositivo dejará de tener acceso a la API.':'Se revocarán sus dispositivos, se cancelarán los avisos futuros y se eliminarán sus datos de contacto. Se conservan los registros de investigación.'}</p>{confirm.type==='withdraw'&&<Field label="Motivo del retiro" value={reason} onChange={e=>setReason(e.target.value)} maxLength={300}/>}
      <div className="action-row"><Button disabled={busy} onClick={()=>setConfirm(null)}>Cancelar</Button><Button primary disabled={busy||(confirm.type==='withdraw'&&!reason.trim())} onClick={perform}>{busy?'Guardando…':'Confirmar'}</Button></div></section>}
    </>}</>}</Modal>;
}

export function CreateParticipant({ api, onClose, onCreated }) {
  const [values,setValues]=useState({cohort:'',consent_version:'',age_band:'',semester:'',assent_at:'',guardian_consent_at:''});const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [result,setResult]=useState(null);
  const [email,setEmail]=useState(''); const [password,setPassword]=useState('');
  const [contact, setContact] = useState({ full_name: '', email: '', phone: '', student_code: '' });
  function field(key){return {value:values[key],onChange:e=>setValues({...values,[key]:e.target.value})};}
  function contactField(key) {
    return { value: contact[key], onChange: event => setContact({ ...contact, [key]: event.target.value }) };
  }
  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const body = {
        consent_version: values.consent_version.trim(),
        ...(values.cohort.trim() ? { cohort: values.cohort.trim() } : {}),
        ...(values.age_band ? { age_band: values.age_band } : {}),
        ...(values.semester ? { semester: Number(values.semester) } : {}),
      };
      if (values.age_band === '16-17') {
        body.assent_at = new Date(values.assent_at).toISOString();
        body.guardian_consent_at = new Date(values.guardian_consent_at).toISOString();
      }
      const identity = Object.fromEntries(Object.entries(contact).filter(([, value]) => value.trim()).map(([key, value]) => [key, value.trim()]));
      if (Object.keys(identity).length) body.identity = identity;
      if (email.trim()) body.app_access = { email: email.trim(), ...(password ? { password } : {}) };
      const { participant } = await api('/participants', { method: 'POST', body });
      setResult(participant);
      setEmail('');
      setPassword('');
      setContact({ full_name: '', email: '', phone: '', student_code: '' });
      onCreated();
    } catch(e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return <Modal title="Registrar participante" onClose={()=>{if(!busy)onClose();}}><ErrorBox>{error}</ErrorBox>{result?<div className="enrollment-result" role="status"><CheckCircle2 size={30}/><h3>{result.code} registrado</h3><Button onClick={onClose}>Listo</Button></div>:<form onSubmit={submit} className="stack-form"><p className="muted">Registra la versión de consentimiento que corresponde a la participación autorizada.</p><Field label="Versión de consentimiento" required maxLength={40} {...field('consent_version')}/><Field label="Cohorte (opcional)" maxLength={60} {...field('cohort')}/><Field label="Rango de edad"><select {...field('age_band')}><option value="">Sin especificar</option>{['16-17','18-20','21-23','24-26','27-29','30-35'].map(v=><option key={v}>{v}</option>)}</select></Field><Field label="Semestre (opcional)" type="number" min="1" max="14" {...field('semester')}/>{values.age_band==='16-17'&&<><Field label="Fecha y hora de asentimiento" type="datetime-local" required {...field('assent_at')}/><Field label="Autorización del representante legal" type="datetime-local" required {...field('guardian_consent_at')}/></>}
    <AppAccessFields email={email} password={password} onEmail={setEmail} onPassword={setPassword}/>
    <details className="contact-fields"><summary>Datos de contacto (opcionales)</summary>
      <p className="small-note">Se guardan en la bóveda de identidad y se consultan con acceso clínico.</p>
      <div className="form-pairs">
        <Field label="Nombre del participante" maxLength={160} {...contactField('full_name')}/>
        <Field label="Correo de contacto" type="email" {...contactField('email')}/>
        <Field label="Teléfono de contacto" type="tel" maxLength={30} {...contactField('phone')}/>
        <Field label="Código de estudiante" maxLength={30} {...contactField('student_code')}/>
      </div>
    </details>
    <Button primary type="submit" disabled={busy||!values.consent_version.trim()}>{busy?'Registrando…':'Registrar participante'}</Button></form>}</Modal>;
}

export function AlertList({ api, revision, onChanged, onSelect }) {
  const [filter, setFilter] = useState('active');
  const [priority, setPriority] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState(null);
  const [note, setNote] = useState('');
  const [action, setAction] = useState('referred');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const params = new URLSearchParams({ state: filter, page, size: 20, ...(priority ? { severity: priority } : {}) });
  const { data, error: listError, loading } = useApiQuery(api, `/alerts/page?${params}`, revision);

  async function changeAlert(alert, route, body) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api(`/alerts/${enc(alert.id)}/${route}`, { method: 'POST', body });
      setSelected(null);
      setNotice(route === 'acknowledge' ? 'Alerta en revisión.' : 'Resolución registrada.');
      onChanged();
    } catch (problem) { setError(errorText(problem)); }
    finally { setBusy(false); }
  }

  return <>
    <div className="page-heading"><div><h1>Alertas</h1><p>Historial y seguimiento para revisión profesional.</p></div></div>
    <section className="card alert-list">
      <div className="management-filters alert-filters">
        <Field label="Estado de alerta"><select value={filter} onChange={event => { setFilter(event.target.value); setPage(1); }}>
          <option value="active">Abiertas y en revisión</option><option value="all">Todos los estados</option>
          {Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></Field>
        <Field label="Prioridad"><select value={priority} onChange={event => { setPriority(event.target.value); setPage(1); }}>
          <option value="">Todas las prioridades</option>{Object.entries(severity).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}
        </select></Field>
      </div>
      <ErrorBox>{listError || (!selected && error)}</ErrorBox>
      {notice && <p className="inline-note" role="status">{notice}</p>}
      {data?.items.map(alert => <article className="alert-row" key={alert.id}>
        <div className={`alert-symbol ${severity[alert.severity]?.tone || 'neutral'}`}><Bell size={19}/></div>
        <div className="alert-body"><div className="alert-title">
          <button className="text-link" onClick={() => onSelect(alert.participant_code)}>{alert.participant_code}</button>
          <Badge tone={severity[alert.severity]?.tone}>{severity[alert.severity]?.label || alert.severity}</Badge>
          {alert.source_type === 'chat' && <Badge>Chat de apoyo</Badge>}
          <Badge>{statuses[alert.status] || alert.status}</Badge></div>
          <p>{alert.detail?.action || alert.rule_code}</p><small>{alert.rule_code} · {dateTime(alert.created_at)}</small>
          {alert.resolution_note && <p className="resolution-note">{alert.resolution_note}</p>}
        </div>
        {activeAlert(alert) && <div className="alert-actions">
          {alert.status === 'open' && <Button disabled={busy || loading} onClick={() => changeAlert(alert, 'acknowledge')}>Iniciar revisión</Button>}
          <Button disabled={busy || loading} onClick={() => { setSelected(alert); setNote(''); setAction('referred'); setError(''); }}>Registrar resolución</Button>
        </div>}
      </article>)}
      {!data?.items.length && !listError && <Empty>{loading ? 'Cargando alertas…' : 'No hay alertas con este filtro.'}</Empty>}
      <Pager page={page} total={data?.total} size={20} onChange={setPage} loading={loading}/>
    </section>
    {selected && <Modal title={`Resolver alerta · ${selected.participant_code}`} onClose={() => { if (!busy) { setSelected(null); setError(''); } }}>
      <form className="stack-form" onSubmit={event => { event.preventDefault(); changeAlert(selected, 'resolve', { status: action, note: note.trim() }); }}>
        <ErrorBox>{error}</ErrorBox>
        <Field label="Acción"><select value={action} onChange={event => setAction(event.target.value)}><option value="referred">Derivar</option><option value="closed">Cerrar</option></select></Field>
        <Field label="Nota de seguimiento"><textarea required minLength={3} maxLength={2000} rows={5} value={note} onChange={event => setNote(event.target.value)}/></Field>
        <Button primary type="submit" disabled={busy || note.trim().length < 3}>{busy ? 'Guardando…' : 'Guardar resolución'}</Button>
      </form>
    </Modal>}
  </>;
}

export function Team({ api, revision, onChanged }) {
 const [values,setValues]=useState({email:'',full_name:'',role:'clinician',password:''});const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [success,setSuccess]=useState('');
 const [method, setMethod] = useState('password');
 const { data, error: listError, loading } = useApiQuery(api, '/auth/staff', revision);
 async function submit(event) {
   event.preventDefault();
   setBusy(true);
   setError('');
   setSuccess('');
   const { password, ...account } = values;
   const body = { ...account, ...(method === 'google' ? { google_only: true } : { password }) };
   try {
     const user = await api('/auth/staff', { method: 'POST', body });
     setSuccess(`Acceso creado para ${user.email} · ${roleLabel(user.role)}.`);
     setValues({email:'',full_name:'',role:'clinician',password:''});
     onChanged();
   } catch (problem) { setError(errorText(problem)); }
   finally { setBusy(false); }
 }
 return <><div className="page-heading"><div><h1>Accesos del equipo</h1><p>Consulta las cuentas de personal y sus permisos.</p></div></div>
  <div className="team-layout">
    <section className="card management-card"><h2>Personal registrado</h2><ErrorBox>{listError}</ErrorBox>
      {data?.length > 0 && <div className="table-wrap"><table><thead><tr><th>PERSONA</th><th>ROL</th><th>ESTADO</th></tr></thead>
        <tbody>{data.map(member => <tr key={member.id}><td><b>{member.full_name}</b><small className="cell-note">{member.email}</small></td>
          <td>{roleLabel(member.role)}</td><td><Badge tone={member.is_active ? 'green' : 'neutral'}>{member.is_active ? 'Activo' : 'Inactivo'}</Badge></td></tr>)}</tbody></table></div>}
      {!data?.length && !listError && <Empty>{loading ? 'Cargando personal…' : 'No hay cuentas de personal.'}</Empty>}
    </section>
    <form onSubmit={submit} className="card team-form stack-form">
      <h2>Nuevo acceso</h2>
      <ErrorBox>{error}</ErrorBox>
      {success && <div className="inline-note" role="status">{success}</div>}
      <Field label="Nombre completo" required minLength={2} maxLength={120} value={values.full_name} onChange={e=>setValues({...values,full_name:e.target.value})}/>
      <Field label="Correo" type="email" required value={values.email} onChange={e=>setValues({...values,email:e.target.value})}/>
      <Field label="Rol"><select value={values.role} onChange={e=>setValues({...values,role:e.target.value})}>
        {['clinician','researcher','admin'].map(role=><option key={role} value={role}>{roleLabel(role)}</option>)}
      </select></Field>
      <Field label="Método de acceso"><select value={method} onChange={event => {
        setMethod(event.target.value);
        setValues({ ...values, password: '' });
      }}><option value="password">Correo y contraseña</option><option value="google">Google</option></select></Field>
      {method === 'password' && <Field label="Contraseña inicial (mínimo 12 caracteres)" type="password"
        autoComplete="new-password" required minLength={12} value={values.password} onChange={e=>setValues({...values,password:e.target.value})}/>}
      <Button primary type="submit" disabled={busy}>{busy?'Creando…':'Crear acceso'}</Button>
    </form>
  </div></>;
}
