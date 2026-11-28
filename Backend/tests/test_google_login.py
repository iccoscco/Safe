import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.services.security import sha256_hex

CLIENT_ID = "safe-test.apps.googleusercontent.com"
GOOGLE_LOGIN = "/api/v1/auth/google"


@pytest.fixture
def google_credential(app_client, monkeypatch):
    from app.config import get_settings
    from app.services import google_sign_in

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(get_settings(), "google_client_id", CLIENT_ID)
    monkeypatch.setattr(
        google_sign_in._KEYS, "get_signing_key_from_jwt",
        lambda credential: SimpleNamespace(key=key.public_key()),
    )

    def make_credential(account_email, subject, **overrides):
        verifier = str(uuid.uuid4())
        now = datetime.now(UTC)
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "nonce": sha256_hex(verifier),
            "sub": subject,
            "email": account_email,
            "email_verified": True,
            **overrides,
        }
        return {
            "credential": jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"}),
            "verifier": verifier,
        }

    return make_credential


def add_staff(sql, email, role="admin", active=True):
    return sql(
        "INSERT INTO admin.staff_users (email, full_name, role, password_hash, is_active)"
        " VALUES (%s, 'Personal de prueba', %s, 'unused', %s) RETURNING id",
        email, role, active,
    )[0][0]


def test_google_login_links_staff_and_reuses_internal_roles(app_client, sql, google_credential):
    email = "safe-admin@gmail.com"
    staff_id = add_staff(sql, email)
    assert app_client.get("/api/v1/auth/options").json() == {"google_client_id": CLIENT_ID}

    for _ in range(2):
        result = app_client.post(GOOGLE_LOGIN, json=google_credential(email, "google-safe-admin"))
        assert result.status_code == 200, result.text
        assert result.json()["role"] == "admin"
        staff = app_client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {result.json()['access_token']}"},
        )
        assert staff.json()["id"] == str(staff_id)
    assert sql("SELECT google_subject FROM admin.staff_users WHERE id = %s", staff_id) == [("google-safe-admin",)]
    assert sql("SELECT detail->>'method' FROM admin.audit_log WHERE staff_id = %s", staff_id) == [
        ("google",), ("google",),
    ]

    other_subject = app_client.post(GOOGLE_LOGIN, json=google_credential(email, "different-subject"))
    another_email = "safe-other-admin@gmail.com"
    add_staff(sql, another_email)
    reused_subject = app_client.post(GOOGLE_LOGIN, json=google_credential(another_email, "google-safe-admin"))
    assert other_subject.status_code == reused_subject.status_code == 403


@pytest.mark.parametrize("role,active", [(None, True), ("admin", False), ("service", True)])
def test_google_login_requires_active_dashboard_staff(app_client, sql, google_credential, role, active):
    email = f"safe-{role}-{active}@gmail.com".lower()
    if role:
        add_staff(sql, email, role, active)
    result = app_client.post(GOOGLE_LOGIN, json=google_credential(email, f"subject-{role}-{active}"))
    assert result.status_code == 403


@pytest.mark.parametrize("claims", [
    {"aud": "another.apps.googleusercontent.com"},
    {"iss": "https://example.org"},
    {"exp": 1},
    {"nonce": "wrong-nonce"},
    {"email_verified": False},
    {"email": "staff@example.org"},
])
def test_google_login_rejects_invalid_claims(app_client, google_credential, claims):
    body = google_credential("safe-invalid@gmail.com", "invalid-claims-subject", **claims)
    assert app_client.post(GOOGLE_LOGIN, json=body).status_code == 401


def test_google_login_accepts_managed_workspace_email(app_client, sql, google_credential):
    email = "safe-researcher@example.org"
    add_staff(sql, email, role="researcher")
    response = app_client.post(GOOGLE_LOGIN, json=google_credential(email, "workspace-user", hd="example.org"))
    assert response.status_code == 200
    assert response.json()["role"] == "researcher"


def test_google_login_disabled_without_client_id(app_client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "google_client_id", "")
    assert app_client.get("/api/v1/auth/options").json() == {"google_client_id": None}
    assert app_client.post(GOOGLE_LOGIN, json={"credential": "unused", "verifier": str(uuid.uuid4())}).status_code == 503


def test_admin_can_create_google_only_staff_access(app_client, staff_tokens, google_credential):
    email = "pilot-google-clinician@gmail.com"
    payload = {"email": email, "full_name": "Profesional de prueba", "role": "clinician", "google_only": True}
    response = app_client.post("/api/v1/auth/staff", headers=staff_tokens["admin"], json=payload)
    assert response.status_code == 201, response.text
    login = app_client.post(GOOGLE_LOGIN, json=google_credential(email, "pilot-google-only-staff"))
    assert login.status_code == 200 and login.json()["role"] == "clinician"
    assert app_client.post("/api/v1/auth/login", json={"email": email, "password": "some-long-password"}).status_code == 401


def test_mobile_google_login_matches_an_authorized_participant(app_client, staff_tokens, google_credential, sql):
    from app.services.crypto import participant_google_hmac

    email = "safe-google-participant@gmail.com"
    subject = "google-participant-stable-subject"
    install = {"installation_id": str(uuid.uuid4())}
    path = "/api/v1/mobile/auth/google"
    body = install | google_credential(email, subject)
    personal = app_client.post(path, json=body)
    assert personal.status_code == 200, personal.text
    assert personal.json()["session_token"].startswith("app_")

    response = app_client.post("/api/v1/participants", headers=staff_tokens["researcher"], json={
        "consent_version": "v1", "app_access": {"email": email},
    })
    assert response.status_code == 201, response.text
    participant = response.json()["participant"]
    result = app_client.post(path, json=body)
    assert result.status_code == 200, result.text
    assert result.json()["participant_code"] == participant["code"]
    assert sql("SELECT google_subject_hmac FROM identity.participant_accounts WHERE participant_id = %s",
               participant["id"]) == [(participant_google_hmac(subject),)]

    other_google = app_client.post(path, json=install | google_credential(email, "another-subject"))
    assert other_google.status_code == 200
    assert "participant_code" not in other_google.json()
    assert other_google.json()["account_id"] != personal.json()["account_id"]
    assert app_client.post(path, json=install | google_credential(email, subject, nonce="another-nonce")).status_code == 401
    assert app_client.post(GOOGLE_LOGIN, json=body).status_code == 403
    assert app_client.post("/api/v1/mobile/auth/login", json=install | {
        "email": email, "password": "any-password",
    }).status_code == 401


def test_mobile_google_autoregisters_by_subject_without_adopting_password_account(app_client, google_credential):
    path = "/api/v1/mobile/auth"
    email = "personal-auth@example.com"
    install = {"installation_id": str(uuid.uuid4())}
    password = app_client.post(f"{path}/register", json=install | {"email": email, "password": "only-for-test-123!"})
    assert password.status_code == 201

    first = app_client.post(f"{path}/google", json=install | google_credential(email, "public-subject"))
    assert first.status_code == 200, first.text
    assert first.json()["account_id"] != password.json()["account_id"]
    assert "participant_code" not in first.json()

    again = app_client.post(f"{path}/google", json=install | google_credential("updated@gmail.com", "public-subject"))
    assert again.status_code == 200, again.text
    assert again.json()["account_id"] == first.json()["account_id"]
    assert again.json()["session_token"] != first.json()["session_token"]


def test_study_request_approval_is_bound_to_authenticated_google_account(
    app_client, staff_tokens, google_credential,
):
    path = "/api/v1/mobile/auth"
    install = {"installation_id": str(uuid.uuid4())}
    email = "study-applicant@gmail.com"
    contact = "google-application-contact@example.com"
    body = install | google_credential(email, "applicant-subject")
    opening = app_client.post(f"{path}/google", json=body).json()
    headers = {"Authorization": f"Bearer {opening['session_token']}"}
    assert app_client.post(f"{path}/study-request", headers=headers, json={"contact_email": contact}).json() == {
        "status": "pending",
    }
    admin = staff_tokens["admin"]
    queue = app_client.get("/api/v1/study-requests", headers=admin).json()
    request_id = next(x["id"] for x in queue["items"] if x["contact_email"] == contact)
    participant = app_client.post(f"/api/v1/study-requests/{request_id}/approve", headers=admin, json={
        "consent_version": "v1", "consent_confirmed": True,
    }).json()
    unrelated = app_client.post(f"{path}/google", json=install | google_credential(email, "unrelated-subject"))
    assert "participant_code" not in unrelated.json()
    approved = app_client.post(f"{path}/google", json=body)
    assert approved.json()["participant_code"] == participant["code"]
