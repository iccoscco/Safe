"""Solicitud desde Android y revisión por el equipo del estudio."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_app_account_id
from app.api.participants import enrollers
from app.db import get_session
from app.models import Participant, StaffUser, StudyRequest
from app.schemas import PageOut, ParticipantOut, StaffStudyRequestOut, StudyApprovalIn, StudyRequestIn, StudyRequestStatus
from app.services import crypto
from app.services.audit import audit

mobile_router = APIRouter(prefix="/mobile/auth/study-request", tags=["mobile auth"])
staff_router = APIRouter(prefix="/study-requests", tags=["study requests"])


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


async def _request_status(session: AsyncSession, account_id: uuid.UUID) -> StudyRequestStatus:
    row = (await session.execute(
        select(StudyRequest.status, Participant.status)
        .outerjoin(Participant, Participant.id == StudyRequest.participant_id)
        .where(StudyRequest.account_id == account_id)
    )).one_or_none()
    if row is None:
        return StudyRequestStatus(status="none")
    request_status, participant_status = row
    return StudyRequestStatus(status="withdrawn" if participant_status == "withdrawn" else request_status)


@mobile_router.get("", response_model=StudyRequestStatus)
async def my_request(
    response: Response, account_id: uuid.UUID = Depends(current_app_account_id),
    session: AsyncSession = Depends(get_session),
) -> StudyRequestStatus:
    _private(response)
    return await _request_status(session, account_id)


@mobile_router.post("", response_model=StudyRequestStatus)
async def submit_request(
    body: StudyRequestIn, response: Response, account_id: uuid.UUID = Depends(current_app_account_id),
    session: AsyncSession = Depends(get_session),
) -> StudyRequestStatus:
    _private(response)
    existing = await _request_status(session, account_id)
    if existing.status != "none":
        return existing
    try:
        contact = crypto.encrypt(str(body.contact_email))
    except crypto.IdentityKeyMissing:
        raise HTTPException(503, "El registro de solicitudes no está disponible ahora") from None
    await session.execute(insert(StudyRequest).values(account_id=account_id, contact_email_enc=contact)
                          .on_conflict_do_nothing(index_elements=[StudyRequest.account_id]))
    await session.commit()
    return await _request_status(session, account_id)


@staff_router.get("", response_model=PageOut[StaffStudyRequestOut])
async def pending_requests(
    response: Response,
    page: int = Query(default=1, ge=1, le=2_000_000_000),
    size: int = Query(default=20, ge=1, le=100),
    _: StaffUser = Depends(enrollers), session: AsyncSession = Depends(get_session),
) -> PageOut[StaffStudyRequestOut]:
    _private(response)
    pending = StudyRequest.status == "pending"
    total = await session.scalar(select(func.count()).select_from(StudyRequest).where(pending))
    rows = await session.scalars(select(StudyRequest).where(pending)
                                .order_by(StudyRequest.requested_at, StudyRequest.id)
                                .offset((page - 1) * size).limit(size))
    try:
        items = [
            StaffStudyRequestOut(id=row.id, contact_email=crypto.decrypt(row.contact_email_enc),
                                 requested_at=row.requested_at)
            for row in rows
        ]
    except (crypto.IdentityKeyMissing, ValueError):
        raise HTTPException(503, "No se pudo consultar el contacto de las solicitudes") from None
    return PageOut(items=items, total=total)


async def _lock_request(session: AsyncSession, request_id: uuid.UUID) -> StudyRequest:
    request = await session.scalar(select(StudyRequest).where(StudyRequest.id == request_id).with_for_update())
    if request is None:
        raise HTTPException(404, "Solicitud no encontrada")
    return request


@staff_router.post("/{request_id}/approve", response_model=ParticipantOut)
async def approve_request(
    request_id: uuid.UUID, body: StudyApprovalIn, staff: StaffUser = Depends(enrollers),
    session: AsyncSession = Depends(get_session),
) -> ParticipantOut:
    request = await _lock_request(session, request_id)
    if request.status == "approved":
        return ParticipantOut.model_validate(await session.get(Participant, request.participant_id))
    if request.status != "pending":
        raise HTTPException(409, "La solicitud ya fue resuelta")

    participant = Participant(consent_version=body.consent_version, cohort=body.cohort or None)
    session.add(participant)
    await session.flush()
    request.status = "approved"
    request.participant_id = participant.id
    request.contact_email_enc = None
    audit(session, staff.id, "study_request.approve", "participant", participant.code, request_id=str(request.id))
    await session.commit()
    return ParticipantOut.model_validate(participant)


@staff_router.post("/{request_id}/decline", status_code=204)
async def decline_request(
    request_id: uuid.UUID, staff: StaffUser = Depends(enrollers),
    session: AsyncSession = Depends(get_session),
) -> Response:
    request = await _lock_request(session, request_id)
    if request.status == "approved":
        raise HTTPException(409, "La solicitud ya fue aprobada")
    if request.status == "pending":
        request.status = "declined"
        request.contact_email_enc = None
        audit(session, staff.id, "study_request.decline", "study_request", str(request.id))
        await session.commit()
    return Response(status_code=204)
