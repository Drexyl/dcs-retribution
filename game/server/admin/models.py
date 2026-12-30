from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ..auth.accounts import MAX_PASSWORD_LENGTH
from game.viewer import AccountId
from ..network import NetworkMode


class AccountJs(BaseModel):
    id: AccountId
    enabled: bool
    #: False if the password is too short for internet access.
    internet_ok: bool

    class Config:
        title = "Account"


class PasswordJs(BaseModel):
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)


class AuditEntryJs(BaseModel):
    time: str
    action: str
    account: str
    address: str
    ok: bool
    detail: str

    class Config:
        title = "AuditEntry"


class CertificateJs(BaseModel):
    domains: list[str]
    issuer: str
    expires: datetime
    expired: bool
    automatic: bool
    staging: bool

    class Config:
        title = "Certificate"


class NetworkStatusJs(BaseModel):
    mode: NetworkMode
    active: NetworkMode
    changing: bool
    error: str | None
    urls: list[str]
    lan_port: int
    internet_port: int
    domain: str | None
    certificate: CertificateJs | None
    certificate_requesting: bool
    certificate_error: str | None

    class Config:
        title = "NetworkStatus"


class NetworkConfigJs(BaseModel):
    mode: NetworkMode
    lan_port: int = Field(ge=1, le=65535)
    internet_port: int = Field(ge=1, le=65535)
    domain: str | None = Field(default=None, max_length=253)


class CertificateRequestJs(BaseModel):
    domain: str = Field(max_length=253)
    staging: bool
    accept_terms: bool


class OwnCertificateJs(BaseModel):
    certificate_pem: str = Field(max_length=100_000)
    private_key_pem: str = Field(max_length=20_000)


class TermsJs(BaseModel):
    url: str
