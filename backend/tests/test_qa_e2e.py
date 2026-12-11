from concurrent.futures import TimeoutError as FuturesTimeoutError
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.middleware.rate_limit import SlidingWindowRateLimiter

app = create_app()
client = TestClient(app)


def test_gemini_error_invalid_api_key_returns_401():
    cfg = Settings(gemini_api_key="invalid-key", gemini_model="gemini-2.5-flash")
    with patch("app.routers.analyze.get_settings", return_value=cfg), patch(
        "app.services.ai_engine.genai.Client"
    ) as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.side_effect = RuntimeError(
            "401 PERMISSION_DENIED: API key not valid"
        )
        res = client.post(
            "/api/analyze",
            json={"request_text": "Build a modern portfolio website.", "demo_mode": False},
        )
    assert res.status_code == 401
    assert res.json()["detail"]["code"] == "API_KEY_INVALID"


def test_gemini_error_quota_exceeded_returns_429():
    cfg = Settings(gemini_api_key="valid-looking-key-12345", gemini_model="gemini-2.5-flash")
    with patch("app.routers.analyze.get_settings", return_value=cfg), patch(
        "app.services.ai_engine.genai.Client"
    ) as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.side_effect = RuntimeError(
            "429 RESOURCE_EXHAUSTED: Quota exceeded"
        )
        res = client.post(
            "/api/analyze",
            json={"request_text": "Build a modern portfolio website.", "demo_mode": False},
        )
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "QUOTA_EXCEEDED"


def test_gemini_error_timeout_returns_504():
    cfg = Settings(
        gemini_api_key="valid-looking-key-12345",
        gemini_model="gemini-2.5-flash",
        ai_timeout_seconds=1,
    )
    with patch("app.routers.analyze.get_settings", return_value=cfg), patch(
        "app.services.ai_engine.genai.Client"
    ) as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.side_effect = FuturesTimeoutError()
        res = client.post(
            "/api/analyze",
            json={"request_text": "Build a modern portfolio website.", "demo_mode": False},
        )
    assert res.status_code == 504
    assert res.json()["detail"]["code"] == "AI_TIMEOUT"


def test_gemini_error_malformed_json_returns_502():
    cfg = Settings(gemini_api_key="valid-looking-key-12345", gemini_model="gemini-2.5-flash")
    with patch("app.routers.analyze.get_settings", return_value=cfg), patch(
        "app.services.ai_engine.genai.Client"
    ) as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.return_value.text = (
            "NOT VALID JSON AT ALL"
        )
        res = client.post(
            "/api/analyze",
            json={"request_text": "Build a modern portfolio website.", "demo_mode": False},
        )
    assert res.status_code == 502
    assert res.json()["detail"]["code"] == "INVALID_AI_RESPONSE"


def test_gemini_error_deprecated_model_falls_back_then_raises_model_not_found():
    cfg = Settings(gemini_api_key="valid-looking-key-12345", gemini_model="gemini-2.5-flash")
    with patch("app.routers.analyze.get_settings", return_value=cfg), patch(
        "app.services.ai_engine.genai.Client"
    ) as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.side_effect = RuntimeError(
            "404 NOT_FOUND: This model is no longer available"
        )
        res = client.post(
            "/api/analyze",
            json={"request_text": "Build a modern portfolio website.", "demo_mode": False},
        )
    assert res.status_code == 502
    assert res.json()["detail"]["code"] == "MODEL_NOT_FOUND"
    assert mock_client_cls.return_value.models.generate_content.call_count == 2


def test_gemini_error_network_returns_503():
    cfg = Settings(gemini_api_key="valid-looking-key-12345", gemini_model="gemini-3.5-flash-lite")
    with patch("app.routers.analyze.get_settings", return_value=cfg), patch(
        "app.services.ai_engine.genai.Client"
    ) as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.side_effect = RuntimeError(
            "ConnectError: getaddrinfo failed"
        )
        res = client.post(
            "/api/analyze",
            json={"request_text": "Build a modern portfolio website.", "demo_mode": False},
        )
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "AI_NETWORK_ERROR"


def test_gemini_transient_503_retries_fallback_and_reports_service_unavailable():
    cfg = Settings(gemini_api_key="valid-looking-key-12345", gemini_model="gemini-3.5-flash-lite")
    with patch("app.routers.analyze.get_settings", return_value=cfg), patch(
        "app.services.ai_engine.time.sleep"
    ), patch("app.services.ai_engine.genai.Client") as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.side_effect = RuntimeError(
            "503 UNAVAILABLE. This model is currently experiencing high demand."
        )
        res = client.post(
            "/api/analyze",
            json={"request_text": "Build a website", "demo_mode": False},
        )
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "AI_SERVICE_UNAVAILABLE"
    assert mock_client_cls.return_value.models.generate_content.call_count == 3


def test_rate_limiter_blocks_excess_requests():
    limiter = SlidingWindowRateLimiter(max_requests_per_minute=2)

    class DummyClient:
        host = "10.0.0.99"

    class DummyRequest:
        client = DummyClient()

    limiter.check(DummyRequest())
    limiter.check(DummyRequest())
    try:
        limiter.check(DummyRequest())
        assert False, "Expected HTTPException 429"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 429


def test_end_to_end_persistence_questions_deliverables_brief_and_pdf():
    # 1. Create analysis
    res = client.post(
        "/api/analyze",
        json={
            "request_text": "Build a modern e-commerce website with payment integration and finish ASAP.",
            "demo_mode": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    aid = data["analysis_id"]

    # 2. Update deliverables checklist & verify persistence via GET /api/history/{id}
    deliverables = data["deliverables"]
    deliverables[0]["completed"] = True
    del_upd = client.put(
        f"/api/history/{aid}/deliverables",
        json={"deliverables": deliverables},
    )
    assert del_upd.status_code == 200
    assert del_upd.json()["deliverables"][0]["completed"] is True

    # 3. Update clarification questions & verify persistence
    questions = data["clarification_questions"][:1]
    questions[0]["question"] = "Edited: Which Stripe region will you use?"
    q_upd = client.put(
        f"/api/history/{aid}/questions",
        json={"clarification_questions": questions},
    )
    assert q_upd.status_code == 200
    assert len(q_upd.json()["clarification_questions"]) == 1
    assert (
        q_upd.json()["clarification_questions"][0]["question"]
        == "Edited: Which Stripe region will you use?"
    )

    # 4. Regenerate questions & brief endpoints
    q_gen = client.post("/api/questions/generate", json={"analysis_id": aid})
    assert q_gen.status_code == 200
    assert len(q_gen.json()) >= 1

    b_gen = client.post("/api/brief/generate", json={"analysis_id": aid})
    assert b_gen.status_code == 200
    assert len(b_gen.json()["sections"]) == 14

    # 5. Fetch persisted record & export PDF
    fetched = client.get(f"/api/history/{aid}")
    assert fetched.status_code == 200
    assert fetched.json()["deliverables"][0]["completed"] is True

    pdf_res = client.post("/api/export/pdf", json={"analysis": fetched.json()})
    assert pdf_res.status_code == 200
    assert pdf_res.content[:4] == b"%PDF"

    # 6. Delete & confirm 404 afterwards
    assert client.delete(f"/api/history/{aid}").status_code == 200
    assert client.get(f"/api/history/{aid}").status_code == 404
