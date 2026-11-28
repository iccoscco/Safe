import React, { useState } from 'react';
import { Button, Empty, ErrorBox, Field, Modal } from './components';
import { Pager, useApiQuery } from './dashboard-data';
import { dateTime, errorText } from './domain';

export function StudyRequests({ api, revision, onChanged }) {
  const [page, setPage] = useState(1);
  const [review, setReview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const size = 20;
  const { data, error: queryError, loading } = useApiQuery(api, `/study-requests?page=${page}&size=${size}`, revision);

  function open(request, action) {
    setError('');
    setNotice('');
    setReview({ request, action });
  }

  async function resolve(event) {
    event.preventDefault();
    if (busy || !review) return;
    const approval = review.action === 'approve';
    const form = new FormData(event.currentTarget);
    const body = approval ? {
      consent_version: String(form.get('consent_version')).trim(),
      cohort: String(form.get('cohort')).trim() || null,
      consent_confirmed: form.get('confirmed') === 'on',
    } : undefined;
    if (approval && !body.consent_version) {
      setError('Indica la versión del consentimiento.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const result = await api(`/study-requests/${encodeURIComponent(review.request.id)}/${review.action}`, {
        method: 'POST', body,
      });
      setNotice(approval ? `Solicitud aprobada. Participante ${result.code} registrado.` : 'Solicitud rechazada.');
      setReview(null);
      onChanged();
    } catch (problem) {
      setError(errorText(problem));
      if ([404, 409].includes(problem.status)) onChanged();
    } finally {
      setBusy(false);
    }
  }

  return <>
    <div className="page-heading"><div><h1>Solicitudes del estudio</h1>
      <p>Revisa las solicitudes enviadas desde Android.</p></div></div>
    <section className="card management-card">
      <ErrorBox>{queryError}</ErrorBox>
      {notice && <p className="inline-note" role="status">{notice}</p>}
      {data?.items.length > 0 && <div className="table-wrap"><table>
        <thead><tr><th scope="col">CORREO DE CONTACTO</th><th scope="col">RECIBIDA (LIMA)</th><th scope="col">DECISIÓN</th></tr></thead>
        <tbody>{data.items.map(request => <tr key={request.id}>
          <td>{request.contact_email}</td><td>{dateTime(request.requested_at)}</td>
          <td><div className="action-row">
            <Button primary onClick={() => open(request, 'approve')}>Aprobar</Button>
            <Button onClick={() => open(request, 'decline')}>Rechazar</Button>
          </div></td>
        </tr>)}</tbody>
      </table></div>}
      {!data?.items.length && !queryError && <Empty>{loading ? 'Cargando solicitudes…' : 'No hay solicitudes pendientes.'}</Empty>}
      <Pager page={page} total={data?.total} size={size} onChange={setPage} loading={loading}/>
    </section>
    {review && <Modal title={review.action === 'approve' ? 'Aprobar solicitud' : 'Rechazar solicitud'}
      onClose={() => { if (!busy) setReview(null); }}>
      <form className="stack-form" onSubmit={resolve}>
        <p>{review.request.contact_email}</p>
        {review.action === 'approve' && <>
          <Field label="Versión de consentimiento" name="consent_version" required maxLength={40}/>
          <Field label="Cohorte (opcional)" name="cohort" maxLength={60}/>
          <label><input name="confirmed" type="checkbox" required/> Confirmo que el equipo obtuvo el consentimiento y las autorizaciones correspondientes.</label>
        </>}
        <ErrorBox>{error}</ErrorBox>
        <div className="action-row">
          <Button disabled={busy} onClick={() => setReview(null)}>Cancelar</Button>
          <Button primary type="submit" disabled={busy}>{busy ? 'Guardando…' : 'Confirmar decisión'}</Button>
        </div>
      </form>
    </Modal>}
  </>;
}
