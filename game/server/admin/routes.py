"""Accounts, web access and certificates. Every route here is for the admin only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from starlette.responses import Response

from ..auth import AccountId, AuthContext, Session, current_session
from ..auth.accounts import (
    MIN_INTERNET_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    PasswordError,
)
from ..auth.dependencies import client_address
from ..network import NetworkConfig, NetworkError, NetworkManager, NetworkMode
from ..tls import CertificateError
from .models import (
    AccountJs,
    AuditEntryJs,
    CertificateJs,
    CertificateRequestJs,
    NetworkConfigJs,
    NetworkStatusJs,
    OwnCertificateJs,
    PasswordJs,
    TermsJs,
)

router: APIRouter = APIRouter(prefix="/admin")


class Auditor:
    def __init__(self, session: Session, address: str) -> None:
        self.account = session.account.value
        self.address = address

    def record(self, action: str, detail: str) -> None:
        AuthContext.get().audit.record(action, self.account, self.address, True, detail)


async def auditor(
    request: Request, session: Session = Depends(current_session)
) -> Auditor:
    return Auditor(session, client_address(request))


def _bad_request(error: Exception) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(error))


def _accounts() -> list[AccountJs]:
    accounts = AuthContext.get().accounts
    return [
        AccountJs(
            id=a,
            enabled=accounts.is_enabled(a),
            internet_ok=accounts.meets_internet_policy(a),
        )
        for a in AccountId
    ]


@router.get("/accounts", operation_id="list_accounts", response_model=list[AccountJs])
def list_accounts() -> list[AccountJs]:
    return _accounts()


@router.put(
    "/accounts/{account_id}/password",
    operation_id="set_account_password",
    response_model=list[AccountJs],
)
def set_account_password(
    account_id: AccountId, body: PasswordJs, audit: Auditor = Depends(auditor)
) -> list[AccountJs]:
    auth = AuthContext.get()
    internet = NetworkManager.get().config.mode is NetworkMode.INTERNET
    try:
        auth.accounts.set_password(
            account_id,
            body.password,
            MIN_INTERNET_PASSWORD_LENGTH if internet else MIN_PASSWORD_LENGTH,
        )
    except PasswordError as ex:
        raise _bad_request(ex)
    # Whoever knew the old password shouldn't stay signed in.
    auth.sessions.revoke_account(account_id)
    audit.record("set password", account_id.value)
    return _accounts()


@router.delete(
    "/accounts/{account_id}/password",
    operation_id="disable_account",
    response_model=list[AccountJs],
)
def disable_account(
    account_id: AccountId, audit: Auditor = Depends(auditor)
) -> list[AccountJs]:
    auth = AuthContext.get()
    auth.accounts.disable(account_id)
    auth.sessions.revoke_account(account_id)
    audit.record("disable account", account_id.value)
    return _accounts()


@router.get("/audit", operation_id="get_audit_log", response_model=list[AuditEntryJs])
def get_audit_log(limit: int = Query(default=100, ge=1, le=500)) -> list[AuditEntryJs]:
    return [AuditEntryJs(**e) for e in AuthContext.get().audit.recent(limit)]


def _network_status() -> NetworkStatusJs:
    network = NetworkManager.get()
    certificates = network.certificates
    info = certificates.store.info()
    certificate = None
    if info is not None:
        certificate = CertificateJs(
            domains=list(info.domains),
            issuer=info.issuer,
            expires=info.not_after,
            expired=info.expired,
            automatic=certificates.automatic,
            staging=certificates.staging,
        )
    return NetworkStatusJs(
        mode=network.config.mode,
        active=network.active,
        changing=network.changing,
        error=network.error,
        urls=network.urls(),
        lan_port=network.config.lan_port,
        internet_port=network.config.internet_port,
        domain=network.config.domain,
        certificate=certificate,
        certificate_requesting=certificates.requesting,
        certificate_error=certificates.error,
    )


@router.get(
    "/network", operation_id="get_network_status", response_model=NetworkStatusJs
)
def get_network_status() -> NetworkStatusJs:
    return _network_status()


@router.put("/network", operation_id="set_network_mode", response_model=NetworkStatusJs)
def set_network_mode(
    body: NetworkConfigJs, audit: Auditor = Depends(auditor)
) -> NetworkStatusJs:
    try:
        NetworkManager.get().configure(
            NetworkConfig(
                body.mode, body.lan_port, body.internet_port, body.domain or None
            )
        )
    except NetworkError as ex:
        raise _bad_request(ex)
    audit.record("web access", body.mode.value)
    return _network_status()


@router.get("/certificate/terms", operation_id="get_acme_terms", response_model=TermsJs)
def get_acme_terms(staging: bool = False) -> TermsJs:
    issuer = NetworkManager.get().certificates.issuer(staging)
    try:
        return TermsJs(url=issuer.terms_of_service())
    except CertificateError as ex:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=str(ex))


@router.post(
    "/certificate/request",
    operation_id="request_certificate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=NetworkStatusJs,
)
def request_certificate(
    body: CertificateRequestJs, audit: Auditor = Depends(auditor)
) -> NetworkStatusJs:
    try:
        NetworkManager.get().certificates.request(
            body.domain, body.staging, body.accept_terms
        )
    except CertificateError as ex:
        raise _bad_request(ex)
    audit.record("request certificate", body.domain)
    return _network_status()


@router.put(
    "/certificate", operation_id="install_certificate", response_model=NetworkStatusJs
)
def install_certificate(
    body: OwnCertificateJs, audit: Auditor = Depends(auditor)
) -> NetworkStatusJs:
    try:
        info = NetworkManager.get().certificates.install_own(
            body.certificate_pem.encode("utf-8"), body.private_key_pem.encode("utf-8")
        )
    except CertificateError as ex:
        raise _bad_request(ex)
    audit.record("install certificate", ", ".join(info.domains))
    return _network_status()
