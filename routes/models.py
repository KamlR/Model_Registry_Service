import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from jose import jwt, JWTError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db.database import db_session
from services.models_service import ModelsService, STAGES
from repositories.models_repo import ModelsRepo
from db.models import ModelVersion

router = APIRouter()

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALG = os.getenv("JWT_ALG", "HS256")


class Actor(BaseModel):
    user_id: UUID
    is_superuser: bool


def get_actor(
    authorization: Annotated[str | None, Header()] = None,
) -> Actor:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing Bearer token")

    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
        user_id = payload.get("sub")
        is_superuser = bool(payload.get("is_superuser", False))
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        return Actor(user_id=UUID(user_id), is_superuser=is_superuser)
    except (JWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")


class CreateModelRequest(BaseModel):
    team_id: UUID
    name: str
    description: str | None = None


class ModelResponse(BaseModel):
    id: UUID
    team_id: UUID
    name: str
    description: str | None = None


class RegisterVersionRequest(BaseModel):
    team_id: UUID
    artifact_uri: str  # пока просто строка s3://... или file://...
    artifact_checksum: str | None = None

    framework: str | None = None
    dataset_name: str | None = None
    dataset_version: str | None = None

    metrics: dict | None = None
    params: dict | None = None


class VersionResponse(BaseModel):
    id: UUID
    model_id: UUID
    version: int
    artifact_uri: str
    artifact_checksum: str | None = None
    framework: str | None = None
    dataset_name: str | None = None
    dataset_version: str | None = None
    metrics: dict | None = None
    params: dict | None = None


class PromoteRequest(BaseModel):
    team_id: UUID
    version: int


class StageResponse(BaseModel):
    model_id: UUID
    stage: str
    version: int | None = None
    artifact_uri: str | None = None


class UploadUrlRequest(BaseModel):
    team_id: UUID
    filename: str
    content_type: str = "application/octet-stream"


class UploadUrlResponse(BaseModel):
    version: int
    artifact_uri: str
    upload_url: str
    upload_token: str


class FinalizeVersionRequest(BaseModel):
    team_id: UUID
    upload_token: str

    artifact_checksum: str | None = None
    framework: str | None = None
    dataset_name: str | None = None
    dataset_version: str | None = None
    metrics: dict | None = None
    params: dict | None = None

@router.post("/models", response_model=ModelResponse)
def create_model(
    payload: CreateModelRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    m = svc.create_model(
        actor_id=actor.user_id,
        is_superuser=actor.is_superuser,
        team_id=payload.team_id,
        name=payload.name,
        description=payload.description,
    )
    return ModelResponse(id=m.id, team_id=m.team_id, name=m.name, description=m.description)


@router.get("/teams/{team_id}/models", response_model=list[ModelResponse])
def list_models(
    team_id: UUID,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    models = svc.list_models(actor_id=actor.user_id, is_superuser=actor.is_superuser, team_id=team_id)
    return [ModelResponse(id=m.id, team_id=m.team_id, name=m.name, description=m.description) for m in models]


@router.post("/models/{model_id}/versions", response_model=VersionResponse)
def register_version(
    model_id: UUID,
    payload: RegisterVersionRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    v = svc.register_version(
        actor_id=actor.user_id,
        is_superuser=actor.is_superuser,
        team_id=payload.team_id,
        model_id=model_id,
        artifact_uri=payload.artifact_uri,
        artifact_checksum=payload.artifact_checksum,
        framework=payload.framework,
        dataset_name=payload.dataset_name,
        dataset_version=payload.dataset_version,
        metrics=payload.metrics,
        params=payload.params,
    )
    return VersionResponse(
        id=v.id,
        model_id=v.model_id,
        version=v.version,
        artifact_uri=v.artifact_uri,
        artifact_checksum=v.artifact_checksum,
        framework=v.framework,
        dataset_name=v.dataset_name,
        dataset_version=v.dataset_version,
        metrics=v.metrics,
        params=v.params,
    )


@router.get("/models/{model_id}/versions", response_model=list[VersionResponse])
def list_versions(
    model_id: UUID,
    team_id: UUID, 
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    versions = svc.list_versions(actor_id=actor.user_id, is_superuser=actor.is_superuser, team_id=team_id, model_id=model_id)
    return [
        VersionResponse(
            id=v.id,
            model_id=v.model_id,
            version=v.version,
            artifact_uri=v.artifact_uri,
            artifact_checksum=v.artifact_checksum,
            framework=v.framework,
            dataset_name=v.dataset_name,
            dataset_version=v.dataset_version,
            metrics=v.metrics,
            params=v.params,
        )
        for v in versions
    ]


@router.post("/models/{model_id}/stages/{stage}", response_model=StageResponse)
def promote_stage(
    model_id: UUID,
    stage: str,
    payload: PromoteRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    svc.promote(
        actor_id=actor.user_id,
        is_superuser=actor.is_superuser,
        team_id=payload.team_id,
        model_id=model_id,
        stage=stage,
        version=payload.version,
    )

    # вернём текущее состояние stage
    repo = ModelsRepo(db)
    s = repo.get_stage(model_id=model_id, stage=stage)
    if not s or not s.version_id:
        return StageResponse(model_id=model_id, stage=stage, version=None, artifact_uri=None)

    # достанем версию, чтобы вернуть artifact_uri
    # (в MVP можно сделать отдельный repo method, но ок)
    v: ModelVersion | None = db.query(ModelVersion).filter(ModelVersion.id == s.version_id).one_or_none()
    return StageResponse(model_id=model_id, stage=stage, version=v.version if v else None, artifact_uri=v.artifact_uri if v else None)


@router.get("/models/{model_id}/stages/{stage}", response_model=StageResponse)
def get_stage(
    model_id: UUID,
    stage: str,
    team_id: UUID,  
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    s = svc.get_stage_version(actor_id=actor.user_id, is_superuser=actor.is_superuser, team_id=team_id, model_id=model_id, stage=stage)

    if not s or not s.version_id:
        return StageResponse(model_id=model_id, stage=stage, version=None, artifact_uri=None)

    v: ModelVersion | None = db.query(ModelVersion).filter(ModelVersion.id == s.version_id).one_or_none()
    return StageResponse(model_id=model_id, stage=stage, version=v.version if v else None, artifact_uri=v.artifact_uri if v else None)


@router.post("/models/{model_id}/versions/upload-url", response_model=UploadUrlResponse)
def get_upload_url(
    model_id: UUID,
    payload: UploadUrlRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    data = svc.create_upload_url(
        actor_id=actor.user_id,
        is_superuser=actor.is_superuser,
        team_id=payload.team_id,
        model_id=model_id,
        filename=payload.filename,
        content_type=payload.content_type,
    )
    return UploadUrlResponse(
        version=data["version"],
        artifact_uri=data["artifact_uri"],
        upload_url=data["upload_url"],
        upload_token=data["upload_token"],
    )


@router.post("/models/{model_id}/versions/finalize", response_model=VersionResponse)
def finalize_version(
    model_id: UUID,
    payload: FinalizeVersionRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = ModelsService(db)
    v = svc.finalize_version(
        actor_id=actor.user_id,
        is_superuser=actor.is_superuser,
        team_id=payload.team_id,
        model_id=model_id,
        upload_token=payload.upload_token,
        artifact_checksum=payload.artifact_checksum,
        framework=payload.framework,
        dataset_name=payload.dataset_name,
        dataset_version=payload.dataset_version,
        metrics=payload.metrics,
        params=payload.params,
    )
    return VersionResponse(
        id=v.id,
        model_id=v.model_id,
        version=v.version,
        artifact_uri=v.artifact_uri,
        artifact_checksum=v.artifact_checksum,
        framework=v.framework,
        dataset_name=v.dataset_name,
        dataset_version=v.dataset_version,
        metrics=v.metrics,
        params=v.params,
    )