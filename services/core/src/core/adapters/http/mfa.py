"""`/v1/auth/2fa`: what the Hub's Security page calls (the first device: `enroll-mfa`)."""

from dataclasses import dataclass
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from core.adapters.http.auth import (
    MAX_CODE_LENGTH,
    MAX_PASSWORD_LENGTH,
    NO_STORE,
    client_ip,
    subject_id,
)
from core.adapters.qr import qr_data_uri
from core.application.mfa import ConfirmDevice, IssueRecoveryCodes, Reauthenticate, StartDevice
from core.application.ports import MfaRepository
from hub_common.auth import TokenClaims, current_claims


@dataclass(frozen=True, slots=True, kw_only=True)
class MfaDeps:
    devices: MfaRepository
    reauthenticate: Reauthenticate
    start: StartDevice
    confirm: ConfirmDevice
    recovery: IssueRecoveryCodes
    required: bool


class ProofRequest(BaseModel):
    """Password and current code, asked again before a sensitive change."""

    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    code: str = Field(min_length=1, max_length=MAX_CODE_LENGTH)


class SetupCode(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_CODE_LENGTH)


class MfaStatusResponse(BaseModel):
    enabled: bool
    required: bool
    confirmed_at: datetime | None
    recovery_codes_left: int


class DeviceSetupResponse(BaseModel):
    secret: str
    qr: str


class RecoveryCodesResponse(BaseModel):
    recovery_codes: list[str]


def build_mfa_router(deps: MfaDeps) -> APIRouter:
    router = APIRouter(prefix="/v1/auth/2fa", tags=["2fa"])

    @router.get("")
    async def status(
        response: Response,
        claims: TokenClaims = Depends(current_claims),  # noqa: B008
    ) -> MfaStatusResponse:
        response.headers["Cache-Control"] = NO_STORE
        found = await deps.devices.summary(subject_id(claims))
        return MfaStatusResponse(
            enabled=found is not None,
            required=deps.required,
            confirmed_at=found.confirmed_at if found else None,
            recovery_codes_left=found.recovery_codes_left if found else 0,
        )

    @router.post("/device")
    async def start_device(
        body: ProofRequest,
        request: Request,
        response: Response,
        claims: TokenClaims = Depends(current_claims),  # noqa: B008
    ) -> DeviceSetupResponse:
        # WATCH: ba response dưới đây chứa bí mật hiện đúng một lần: không được cache.
        response.headers["Cache-Control"] = NO_STORE
        ip = client_ip(request)
        proof = await deps.reauthenticate(subject_id(claims), body.password, body.code, ip=ip)
        setup = await deps.start(proof.user, proven_by=proof.device, ip=ip)
        return DeviceSetupResponse(secret=setup.secret, qr=qr_data_uri(setup.uri))

    @router.post("/device/confirm")
    async def confirm_device(
        body: SetupCode,
        request: Request,
        response: Response,
        claims: TokenClaims = Depends(current_claims),  # noqa: B008
    ) -> RecoveryCodesResponse:
        response.headers["Cache-Control"] = NO_STORE
        codes = await deps.confirm(subject_id(claims), body.code, ip=client_ip(request))
        return RecoveryCodesResponse(recovery_codes=codes)

    @router.post("/recovery-codes")
    async def renew_recovery_codes(
        body: ProofRequest,
        request: Request,
        response: Response,
        claims: TokenClaims = Depends(current_claims),  # noqa: B008
    ) -> RecoveryCodesResponse:
        response.headers["Cache-Control"] = NO_STORE
        ip = client_ip(request)
        proof = await deps.reauthenticate(subject_id(claims), body.password, body.code, ip=ip)
        return RecoveryCodesResponse(recovery_codes=await deps.recovery(proof, ip=ip))

    return router
