import re
from datetime import datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationInfo,
    field_validator,
    model_validator,
)

UserRole = Literal["user", "admin"]

RESERVED_USERNAMES = {
    "admin",
    "root",
    "support",
    "finsight",
    "api",
    "null",
    "system",
}

TOP_100_COMMON_PASSWORDS = {
    "123456",
    "password",
    "12345678",
    "qwerty",
    "123456789",
    "12345",
    "1234",
    "111111",
    "1234567",
    "dragon",
    "welcome",
    "123123",
    "baseball",
    "football",
    "monkey",
    "letmein",
    "shadow",
    "master",
    "sunshine",
    "princess",
    "starwars",
    "secret",
    "trustno1",
    "admin",
    "p@ssword",
    "password123",
    "iloveyou",
    "superman",
    "killer",
    "matrix",
    "michael",
    "charlie",
    "jordan",
    "donald",
    "london",
    "chelsea",
    "ashley",
    "hockey",
    "soccer",
    "rookie",
    "ninja",
    "pepper",
    "freedom",
    "hunter",
    "harley",
    "barbie",
    "cheese",
    "summer",
    "thomas",
    "walter",
    "bailey",
    "orange",
    "william",
    "corvette",
    "yellow",
    "ferrari",
    "peanut",
    "bubbles",
    "access",
    "cougar",
    "silver",
    "dagger",
    "monster",
    "batman",
    "spiderman",
    "thunder",
    "cookie",
    "buster",
    "bullet",
    "wizard",
    "diamond",
    "phantom",
    "falcon",
    "guitar",
    "testing",
    "welcome1",
    "security",
    "pass1234",
    "1234pass",
    "master12",
    "shadow12",
    "qwerty123",
    "p@ssw0rd",
    "p@ssw0rd1",
    "password1",
    "password12",
    "password!",
    "admin123",
    "root123",
    "system123",
    "iloveyou1",
    "login123",
    "qwertyuiop",
    "trustno1!",
    "dragon123",
    "monkey123",
    "superman1",
}

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")
SPECIAL_CHAR_REGEX = re.compile(r"[!@#$%^&*(),.?\":{}|<>\-_+=\[\]\\;'/`~]")


def has_sequential_chars(s: str, min_length: int = 4) -> bool:
    """Check for 4+ consecutive ascending or descending digits or letters."""
    s_lower = s.lower()
    for i in range(len(s_lower) - min_length + 1):
        window = s_lower[i : i + min_length]
        if window.isdigit():
            diffs = [ord(window[j + 1]) - ord(window[j]) for j in range(min_length - 1)]
            if all(d == 1 for d in diffs) or all(d == -1 for d in diffs):
                return True
        if window.isalpha():
            diffs = [ord(window[j + 1]) - ord(window[j]) for j in range(min_length - 1)]
            if all(d == 1 for d in diffs) or all(d == -1 for d in diffs):
                return True
    return False


def has_repeated_chars(s: str, max_allowed: int = 3) -> bool:
    """Check for 4+ consecutive repeated identical characters."""
    return bool(re.search(r"(.)\1{" + str(max_allowed) + r",}", s))


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str
    email: str
    password: str
    confirm_password: str

    @model_validator(mode="before")
    @classmethod
    def pre_validate_and_trim(cls, data: Any) -> Any:
        if isinstance(data, dict):
            # Accept both confirm_password and confirmPassword
            if "confirm_password" not in data and "confirmPassword" in data:
                data["confirm_password"] = data["confirmPassword"]
        return data

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        u = (v or "").strip()
        if len(u) < 3 or len(u) > 20:
            raise ValueError("Username must be between 3 and 20 characters.")
        if not re.match(r"^[a-zA-Z]", u):
            raise ValueError("Username must start with a letter.")
        if " " in u:
            raise ValueError("Username cannot contain spaces.")
        if "@" in u:
            raise ValueError("Username cannot contain '@'.")
        if not re.match(r"^[a-zA-Z0-9_.]+$", u):
            raise ValueError(
                "Username can only contain letters, numbers, underscores, and periods."
            )
        if ".." in u or "__" in u:
            raise ValueError("Username cannot contain consecutive dots or underscores.")
        if u.endswith((".", "_")):
            raise ValueError("Username cannot end with a period or underscore.")
        if u.lower() in RESERVED_USERNAMES:
            raise ValueError(f"Username '{u}' is reserved.")
        return u

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        e = (v or "").strip().lower()
        if not e or not EMAIL_REGEX.match(e):
            raise ValueError("Please provide a valid email address.")
        if len(e) > 254:
            raise ValueError("Email cannot exceed 254 characters.")
        return e

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str, info: ValidationInfo) -> str:
        p = v or ""
        if len(p) < 8 or len(p) > 64:
            raise ValueError("Password must be between 8 and 64 characters.")
        if " " in p:
            raise ValueError("Password cannot contain spaces.")

        # Common password check (checked before character classes)
        if p.lower() in TOP_100_COMMON_PASSWORDS:
            raise ValueError(
                "Password is too common. Please choose a stronger password."
            )

        if not any(c.isupper() for c in p):
            raise ValueError("Password must contain at least one uppercase letter.")
        if not any(c.islower() for c in p):
            raise ValueError("Password must contain at least one lowercase letter.")
        if not any(c.isdigit() for c in p):
            raise ValueError("Password must contain at least one digit.")
        if not SPECIAL_CHAR_REGEX.search(p):
            raise ValueError("Password must contain at least one special character.")

        # Must not contain username
        username = info.data.get("username", "") if info.data else ""
        if username and len(username) >= 3 and username.lower() in p.lower():
            raise ValueError("Password must not contain your username.")

        # Must not contain email local part
        email = info.data.get("email", "") if info.data else ""
        local_part = email.split("@")[0].lower() if "@" in email else ""
        if local_part and len(local_part) >= 3 and local_part in p.lower():
            raise ValueError("Password must not contain your email username.")

        # 4+ repeated chars
        if has_repeated_chars(p, max_allowed=3):
            raise ValueError("Password cannot contain 4 or more repeated characters.")

        # Sequence check (1234, abcd, 4321, etc.)
        if has_sequential_chars(p, min_length=4):
            raise ValueError(
                "Password cannot contain sequential characters (e.g. 1234, abcd)."
            )

        return p

    @field_validator("confirm_password")
    @classmethod
    def validate_confirm_password(cls, v: str, info: ValidationInfo) -> str:
        if info.data and "password" in info.data:
            if v != info.data["password"]:
                raise ValueError("Passwords do not match.")
        return v


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")

    id: str
    username: str
    email: str
    role: UserRole = "user"
    created_at: datetime | None = None
    last_login_at: datetime | None = None
    is_active: bool = True


class UserInDB(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")

    id: str
    username: str
    username_lower: str
    email: str
    password_hash: str
    role: UserRole = "user"
    is_active: bool = True
    failed_login_attempts: int = 0
    locked_until: datetime | None = None
    created_at: datetime
    last_login_at: datetime | None = None


class SessionInDB(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")

    id: str
    session_id: str
    user_id: str
    refresh_token_hash: str
    remember_me: bool = False
    ip: str = ""
    user_agent: str = ""
    created_at: datetime
    expires_at: datetime
    revoked: bool = False


class AuthErrorDetail(BaseModel):
    code: str
    message: str
    field: str | None = None


class AuthErrorResponse(BaseModel):
    success: bool = False
    error: AuthErrorDetail


class RegisterResponse(BaseModel):
    success: bool = True
    message: str
    user: UserPublic


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    identifier: str
    password: str
    remember_me: bool = False

    @model_validator(mode="before")
    @classmethod
    def pre_validate(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "remember_me" not in data and "rememberMe" in data:
                data["remember_me"] = data["rememberMe"]
        return data

    @field_validator("identifier")
    @classmethod
    def validate_identifier(cls, v: str) -> str:
        clean = (v or "").strip()
        if not clean:
            raise ValueError("Please enter your email or username.")
        return clean

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if not v:
            raise ValueError("Please enter your password.")
        return v


class UserMeInfo(BaseModel):
    username: str
    email: str
    role: UserRole = "user"
    created_at: str | None = None
    last_login_at: str | None = None
    seconds_remaining: int | None = None
    transactions_count: int = 0
    budgets_count: int = 0
    goals_count: int = 0
    last_import: str | None = None


class UserMeResponse(BaseModel):
    success: bool = True
    user: UserMeInfo


class AdminRoleUpdateRequest(BaseModel):
    role: UserRole


class AdminStatusUpdateRequest(BaseModel):
    is_active: bool


class AdminUserItem(BaseModel):
    id: str
    username: str
    email: str
    role: UserRole = "user"
    is_active: bool = True
    created_at: str | None = None
    last_login_at: str | None = None
    active_sessions: int = 0


class AdminUserListResponse(BaseModel):
    success: bool = True
    users: list[AdminUserItem]
    total: int
    skip: int
    limit: int


class AdminSystemStatsResponse(BaseModel):
    success: bool = True
    stats: dict[str, Any]


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    identifier: str
    new_password: str
    confirm_password: str

    @model_validator(mode="before")
    @classmethod
    def pre_validate_and_trim(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "new_password" not in data and "password" in data:
                data["new_password"] = data["password"]
            if "confirm_password" not in data and "confirmPassword" in data:
                data["confirm_password"] = data["confirmPassword"]
        return data

    @field_validator("identifier")
    @classmethod
    def validate_identifier(cls, v: str) -> str:
        clean = (v or "").strip()
        if not clean:
            raise ValueError("Please enter your email or username.")
        return clean

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str, info: ValidationInfo) -> str:
        p = v or ""
        if len(p) < 8 or len(p) > 64:
            raise ValueError("Password must be between 8 and 64 characters.")
        if " " in p:
            raise ValueError("Password cannot contain spaces.")
        if p.lower() in TOP_100_COMMON_PASSWORDS:
            raise ValueError(
                "Password is too common. Please choose a stronger password."
            )
        if not any(c.isupper() for c in p):
            raise ValueError("Password must contain at least one uppercase letter.")
        if not any(c.islower() for c in p):
            raise ValueError("Password must contain at least one lowercase letter.")
        if not any(c.isdigit() for c in p):
            raise ValueError("Password must contain at least one digit.")
        if not SPECIAL_CHAR_REGEX.search(p):
            raise ValueError("Password must contain at least one special character.")

        identifier = info.data.get("identifier", "") if info.data else ""
        if identifier and len(identifier) >= 3 and identifier.lower() in p.lower():
            raise ValueError("Password must not contain your username or email.")

        if has_repeated_chars(p, max_allowed=3):
            raise ValueError("Password cannot contain 4 or more repeated characters.")
        if has_sequential_chars(p, min_length=4):
            raise ValueError("Password cannot contain sequential characters.")
        return p

    @field_validator("confirm_password")
    @classmethod
    def validate_confirm_password(cls, v: str, info: ValidationInfo) -> str:
        if info.data and "new_password" in info.data:
            if v != info.data["new_password"]:
                raise ValueError("Passwords do not match.")
        return v
