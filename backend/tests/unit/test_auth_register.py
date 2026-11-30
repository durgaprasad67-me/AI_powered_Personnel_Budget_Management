from datetime import timedelta

import pytest
from app.api.deps import get_user_repository
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_access_token,
    verify_password,
)
from app.main import app
from app.schemas.users import RegisterRequest
from fastapi.testclient import TestClient
from tests.fakes import FakeUserRepository

# ==============================================================================
# 1. SECURITY HELPERS TESTS
# ==============================================================================


def test_password_hashing_and_verification():
    plain = "SuperSecure#2026!Pass"
    pwd_hash = hash_password(plain)
    assert pwd_hash.startswith("$argon2id$")
    assert verify_password(plain, pwd_hash) is True
    assert verify_password("WrongPassword#2026!", pwd_hash) is False


def test_access_token_creation_and_verification():
    user_id = "user_12345"
    session_id = "sess_67890"

    token = create_access_token(user_id=user_id, session_id=session_id)
    payload = verify_access_token(token)

    assert payload["sub"] == user_id
    assert payload["sid"] == session_id
    assert payload["type"] == "access"
    assert "jti" in payload
    assert "iat" in payload
    assert "exp" in payload
    assert payload["exp"] > payload["iat"]


def test_access_token_expiration_fails_verification():
    import jwt

    token = create_access_token(
        user_id="user_123",
        session_id="sess_123",
        expires_delta=timedelta(seconds=-10),  # expired 10 seconds ago
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        verify_access_token(token)


def test_refresh_token_generation_and_hashing():
    t1 = generate_refresh_token()
    t2 = generate_refresh_token()
    assert t1 != t2
    assert len(t1) >= 32

    h1 = hash_refresh_token(t1)
    h2 = hash_refresh_token(t2)
    assert len(h1) == 64  # SHA-256 hex string
    assert h1 != h2
    assert hash_refresh_token(t1) == h1


# ==============================================================================
# 2. SCHEMA VALIDATION TESTS
# ==============================================================================


def test_username_validation_rules():
    # Valid username
    req = RegisterRequest(
        username="Valid_User.99",
        email="test@example.com",
        password="MySpecial#Pwd2026",
        confirm_password="MySpecial#Pwd2026",
    )
    assert req.username == "Valid_User.99"

    # Too short (< 3)
    with pytest.raises(ValueError, match="between 3 and 20"):
        RegisterRequest(
            username="ab",
            email="test@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="MySpecial#Pwd2026",
        )

    # Starts with digit
    with pytest.raises(ValueError, match="start with a letter"):
        RegisterRequest(
            username="9user",
            email="test@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="MySpecial#Pwd2026",
        )

    # Contains spaces
    with pytest.raises(ValueError, match="cannot contain spaces"):
        RegisterRequest(
            username="user name",
            email="test@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="MySpecial#Pwd2026",
        )

    # Contains @
    with pytest.raises(ValueError, match="cannot contain '@'"):
        RegisterRequest(
            username="user@name",
            email="test@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="MySpecial#Pwd2026",
        )

    # Double dots or underscores
    with pytest.raises(ValueError, match="consecutive dots or underscores"):
        RegisterRequest(
            username="user..name",
            email="test@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="MySpecial#Pwd2026",
        )
    with pytest.raises(ValueError, match="consecutive dots or underscores"):
        RegisterRequest(
            username="user__name",
            email="test@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="MySpecial#Pwd2026",
        )

    # Trailing dot or underscore
    with pytest.raises(ValueError, match="cannot end with a period or underscore"):
        RegisterRequest(
            username="username_",
            email="test@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="MySpecial#Pwd2026",
        )

    # Reserved names blocked
    for reserved in ["admin", "root", "support", "finsight", "api", "null", "system"]:
        with pytest.raises(ValueError, match="is reserved"):
            RegisterRequest(
                username=reserved,
                email="test@example.com",
                password="MySpecial#Pwd2026",
                confirm_password="MySpecial#Pwd2026",
            )


def test_password_validation_rules():
    # Passwords do not match
    with pytest.raises(ValueError, match="Passwords do not match"):
        RegisterRequest(
            username="johndoe",
            email="johndoe@example.com",
            password="MySpecial#Pwd2026",
            confirm_password="Different#Password2026",
        )

    # Contains username
    with pytest.raises(ValueError, match="must not contain your username"):
        RegisterRequest(
            username="johndoe",
            email="someone@example.com",
            password="Johndoe#Special2026",
            confirm_password="Johndoe#Special2026",
        )

    # Contains email local part
    with pytest.raises(ValueError, match="must not contain your email username"):
        RegisterRequest(
            username="validuser",
            email="financial.pro@example.com",
            password="Financial.pro#2026",
            confirm_password="Financial.pro#2026",
        )

    # Top-100 common password
    with pytest.raises(ValueError, match="too common"):
        RegisterRequest(
            username="validuser",
            email="test@example.com",
            password="password123",
            confirm_password="password123",
        )

    # 4+ repeated characters
    with pytest.raises(ValueError, match="4 or more repeated"):
        RegisterRequest(
            username="validuser",
            email="test@example.com",
            password="MySpecial#aaaa2026",
            confirm_password="MySpecial#aaaa2026",
        )

    # Sequential characters (1234 or abcd)
    with pytest.raises(ValueError, match="sequential characters"):
        RegisterRequest(
            username="validuser",
            email="test@example.com",
            password="MySpecial#1234Pwd",
            confirm_password="MySpecial#1234Pwd",
        )
    with pytest.raises(ValueError, match="sequential characters"):
        RegisterRequest(
            username="validuser",
            email="test@example.com",
            password="MySpecial#abcd99",
            confirm_password="MySpecial#abcd99",
        )


# ==============================================================================
# 3. ENDPOINT TESTS (POST /api/auth/register)
# ==============================================================================


@pytest.fixture
def fake_user_repo():
    return FakeUserRepository()


@pytest.fixture
def client(fake_user_repo):
    app.dependency_overrides[get_user_repository] = lambda: fake_user_repo
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def test_register_success_201_no_auto_login(client):
    payload = {
        "username": "alice_w",
        "email": "alice@example.com",
        "password": "Special#SecurePass2026",
        "confirm_password": "Special#SecurePass2026",
    }
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 201

    data = response.json()
    assert data["success"] is True
    assert data["message"] == "User registered successfully"
    assert "user" in data
    assert data["user"]["username"] == "alice_w"
    assert data["user"]["email"] == "alice@example.com"
    assert "id" in data["user"]

    # Ensure NO auto-login credentials returned (no access_token or refresh_token)
    assert "access_token" not in data
    assert "token" not in data
    set_cookie_str = response.headers.get("set-cookie", "")
    assert "access_token=" not in set_cookie_str
    assert "refresh_token=" not in set_cookie_str
    assert "csrf_token=" in set_cookie_str


def test_register_duplicate_email_409(client):
    payload1 = {
        "username": "user_one",
        "email": "shared@example.com",
        "password": "Special#SecurePass2026",
        "confirm_password": "Special#SecurePass2026",
    }
    res1 = client.post("/api/auth/register", json=payload1)
    assert res1.status_code == 201

    # Attempt registration with duplicate email (different case)
    payload2 = {
        "username": "user_two",
        "email": "SHARED@example.com",
        "password": "Special#SecurePass2026",
        "confirm_password": "Special#SecurePass2026",
    }
    res2 = client.post("/api/auth/register", json=payload2)
    assert res2.status_code == 409
    data = res2.json()
    assert data["success"] is False
    assert data["error"]["code"] == "DUPLICATE_EMAIL"
    assert data["error"]["field"] == "email"
    assert "already exists" in data["error"]["message"].lower()


def test_register_duplicate_username_409(client):
    payload1 = {
        "username": "uniquename",
        "email": "user1@example.com",
        "password": "Special#SecurePass2026",
        "confirm_password": "Special#SecurePass2026",
    }
    res1 = client.post("/api/auth/register", json=payload1)
    assert res1.status_code == 201

    # Attempt registration with duplicate username (case-insensitive)
    payload2 = {
        "username": "UniqueName",
        "email": "user2@example.com",
        "password": "Special#SecurePass2026",
        "confirm_password": "Special#SecurePass2026",
    }
    res2 = client.post("/api/auth/register", json=payload2)
    assert res2.status_code == 409
    data = res2.json()
    assert data["success"] is False
    assert data["error"]["code"] == "DUPLICATE_USERNAME"
    assert data["error"]["field"] == "username"
    assert "already taken" in data["error"]["message"].lower()


def test_register_validation_error_422_format(client):
    # Short username
    payload = {
        "username": "ab",
        "email": "valid@example.com",
        "password": "Special#SecurePass2026",
        "confirm_password": "Special#SecurePass2026",
    }
    res = client.post("/api/auth/register", json=payload)
    assert res.status_code == 422
    data = res.json()
    assert data["success"] is False
    assert data["error"]["code"] == "VALIDATION_ERROR"
    assert "error" in data
    assert "message" in data["error"]
    assert data["error"]["field"] == "username"


def test_register_v1_alias_works(client):
    payload = {
        "username": "bob_v1",
        "email": "bob@example.com",
        "password": "Special#SecurePass2026",
        "confirm_password": "Special#SecurePass2026",
    }
    res = client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == 201
    assert res.json()["success"] is True
