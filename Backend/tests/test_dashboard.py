from datetime import UTC, datetime, timedelta

from tests.conftest import new_id, now_iso


def test_alert_pagination_and_priority_cover_all_alerts(app_client, staff_tokens, enrolled, sql):
    code, _, enrollment = enrolled
    clinical = staff_tokens["clinician"]
    before = app_client.get("/api/v1/alerts/summary", headers=clinical).json()
    participant_id = enrollment["participant"]["id"]
    alert_ids = []
    for severity, state in [("high", "closed"), ("moderate", "open"), ("high", "open"), ("high", "acknowledged")]:
        [row] = sql("INSERT INTO core.alerts (participant_id, source_type, rule_code, severity, status, created_at) "
                    "VALUES (%s, 'questionnaire', 'synthetic', %s, %s, now()+interval '10 seconds') RETURNING id",
                    participant_id, severity, state)
        alert_ids.append(str(row[0]))

    summary = app_client.get("/api/v1/alerts/summary", headers=clinical)
    assert summary.status_code == 200, summary.text
    assert summary.json()["priorities"][code] == "high"
    assert summary.json()["active"] == before["active"] + 3
    assert summary.json()["high"] == before["high"] + 2

    pages = [app_client.get(f"/api/v1/alerts/page?state=active&severity=high&size=1&page={page}", headers=clinical)
             for page in (1, 2)]
    assert all(result.status_code == 200 for result in pages)
    assert {result.json()["items"][0]["id"] for result in pages} == set(alert_ids[2:])
    assert pages[0].json()["total"] >= 2
    assert app_client.get("/api/v1/alerts/page", headers=staff_tokens["researcher"]).status_code == 403
    assert app_client.get("/api/v1/alerts/summary", headers=staff_tokens["researcher"]).status_code == 403


def test_ema_calendar_lists_and_cancels_prompts_with_study_roles(app_client, staff_tokens, enrolled):
    code, device, _ = enrolled
    root = f"/api/v1/participants/{code}/ema-schedule"
    clinician = staff_tokens["clinician"]
    researcher = staff_tokens["researcher"]
    schedule = {"start_date": (datetime.now(UTC).date() + timedelta(days=1)).isoformat(),
                "days": 2, "prompts_per_day": 1, "seed": 49}
    assert app_client.post(root, headers=clinician, json=schedule).status_code == 403
    created = app_client.post(root, headers=researcher, json=schedule)
    assert created.status_code == 201, created.text
    first = created.json()[0]["id"]

    upcoming = app_client.get(f"{root}?size=1", headers=clinician).json()
    assert upcoming["total"] == 2
    assert upcoming["items"][0]["id"] == first
    assert app_client.post(f"{root}/{first}/cancel", headers=clinician).status_code == 403
    canceled = app_client.post(f"{root}/{first}/cancel", headers=researcher)
    assert canceled.status_code == 200, canceled.text
    assert canceled.json()["status"] == "cancelled"
    assert app_client.get(root, headers=researcher).json()["total"] == 1
    assert app_client.get(f"{root}?view=all", headers=researcher).json()["total"] == 2
    phone = app_client.get("/api/v1/ema/prompts?hours=168", headers=device)
    assert phone.status_code == 200
    assert first not in {prompt["id"] for prompt in phone.json()}


def test_clinical_items_and_predictions_are_scoped_and_audited(app_client, staff_tokens, enrolled):
    code, device, _ = enrolled
    submitted = app_client.post("/api/v1/questionnaires/responses", headers=device, json={
        "client_response_id": new_id(), "instrument": "PHQ9", "context": "adhoc", "completed_at": now_iso(),
        "answers": [{"item": item, "value": 0} for item in range(1, 10)],
    })
    assert submitted.status_code == 201, submitted.text
    response_id = submitted.json()["response_id"]
    items_path = f"/api/v1/participants/{code}/responses/{response_id}/items"
    assert app_client.get(items_path, headers=staff_tokens["researcher"]).status_code == 403
    items = app_client.get(items_path, headers=staff_tokens["clinician"])
    assert items.status_code == 200, items.text
    assert items.json() == [{"item_no": item, "value": 0} for item in range(1, 10)]
    other = app_client.post("/api/v1/participants", headers=staff_tokens["researcher"], json={"consent_version": "v1"})
    other_path = items_path.replace(f"/{code}/", f"/{other.json()['participant']['code']}/")
    assert app_client.get(other_path, headers=staff_tokens["clinician"]).status_code == 404

    prediction = app_client.post("/api/v1/predictions", headers=staff_tokens["service"], json={"predictions": [{
        "participant_code": code, "week_start": "2026-11-23", "model_name": "synthetic", "model_version": "1", "score": 0.1,
    }]})
    assert prediction.status_code == 200, prediction.text
    path = f"/api/v1/participants/{code}/predictions"
    assert app_client.get(path, headers=staff_tokens["researcher"]).status_code == 403
    history = app_client.get(path, headers=staff_tokens["clinician"])
    assert history.status_code == 200, history.text
    assert history.json()["items"][0]["score"] == 0.1

    audit_path = "/api/v1/audit?action=questionnaire.items.view"
    assert app_client.get(audit_path, headers=staff_tokens["clinician"]).status_code == 403
    log = app_client.get(audit_path, headers=staff_tokens["admin"])
    assert log.status_code == 200, log.text
    entry = next(item for item in log.json()["items"] if item["target_id"] == response_id)
    assert entry["staff_name"] == "Clinician"
    assert "detail" not in entry


def test_team_lists_only_human_accounts_without_private_credentials(app_client, staff_tokens):
    path = "/api/v1/auth/staff"
    assert app_client.get(path, headers=staff_tokens["researcher"]).status_code == 403
    reply = app_client.get(path, headers=staff_tokens["admin"])
    assert reply.status_code == 200, reply.text
    assert {row["role"] for row in reply.json()} == {"admin", "clinician", "researcher"}
    assert all(set(row) == {"id", "email", "full_name", "role", "is_active"} for row in reply.json())
