import os
from datetime import datetime, timedelta
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from jose import jwt, JWTError
from services.s3_service import S3Service
from repositories.models_repo import ModelsRepo

STAGES = {"dev", "staging", "prod"}
WRITE_ROLES = {"admin", "member"}
READ_ROLES = {"admin", "member", "viewer"}

UPLOAD_TOKEN_SECRET = os.getenv("UPLOAD_TOKEN_SECRET")
UPLOAD_TOKEN_ALG = os.getenv("UPLOAD_TOKEN_ALG", "HS256")
UPLOAD_TOKEN_EXPIRE_MIN = int(os.getenv("UPLOAD_TOKEN_EXPIRE_MIN", "30"))

class ModelsService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ModelsRepo(db)

    def _require_role(self, role: str | None, allowed: set[str]) -> None:
        if role is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this team")
        if role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")

    def create_model(self, actor_id, is_superuser: bool, team_id, name: str, description: str | None):
        # Superuser может всё, иначе нужен write role в team
        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, WRITE_ROLES)

        if self.repo.get_model_by_name(team_id, name):
            raise HTTPException(status_code=409, detail="Model with this name already exists in team")

        try:
            m = self.repo.create_model(team_id=team_id, name=name, description=description)
        except IntegrityError:
            self.db.rollback()
            raise HTTPException(status_code=409, detail="Model already exists")
        self.repo.write_audit(actor_id=actor_id, action="CREATE_MODEL", model_id=m.id, payload={"team_id": str(team_id)})
        return m

    def register_version(
        self,
        actor_id,
        is_superuser: bool,
        team_id,
        model_id,
        artifact_uri: str,
        artifact_checksum: str | None,
        framework: str | None,
        dataset_name: str | None,
        dataset_version: str | None,
        metrics: dict | None,
        params: dict | None,
    ):
        model = self.repo.get_model(model_id)
        if not model or model.team_id != team_id:
            raise HTTPException(status_code=404, detail="Model not found in this team")

        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, WRITE_ROLES)

        vnum = self.repo.next_version_number(model_id)
        v = self.repo.create_version(
            model_id=model_id,
            version=vnum,
            artifact_uri=artifact_uri,
            artifact_checksum=artifact_checksum,
            framework=framework,
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            metrics=metrics,
            params=params,
            created_by=actor_id,
        )
        self.repo.write_audit(
            actor_id=actor_id,
            action="REGISTER_VERSION",
            model_id=model_id,
            version_id=v.id,
            payload={"version": vnum, "artifact_uri": artifact_uri},
        )
        return v

    def promote(self, actor_id, is_superuser: bool, team_id, model_id, stage: str, version: int):
        if stage not in STAGES:
            raise HTTPException(status_code=400, detail=f"Invalid stage. Allowed: {sorted(STAGES)}")

        model = self.repo.get_model(model_id)
        if not model or model.team_id != team_id:
            raise HTTPException(status_code=404, detail="Model not found in this team")

        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, {"admin"})

        v = self.repo.get_version(model_id=model_id, version=version)
        if not v or v.is_archived:
            raise HTTPException(status_code=404, detail="Version not found (or archived)")

        row = self.repo.upsert_stage(model_id=model_id, stage=stage, version_id=v.id, updated_by=actor_id)
        self.repo.write_audit(
            actor_id=actor_id,
            action="PROMOTE_STAGE",
            model_id=model_id,
            version_id=v.id,
            payload={"stage": stage, "version": version},
        )
        return row

    def get_stage_version(self, actor_id, is_superuser: bool, team_id, model_id, stage: str):
        if stage not in STAGES:
            raise HTTPException(status_code=400, detail=f"Invalid stage. Allowed: {sorted(STAGES)}")

        model = self.repo.get_model(model_id)
        if not model or model.team_id != team_id:
            raise HTTPException(status_code=404, detail="Model not found in this team")

        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, READ_ROLES)

        s = self.repo.get_stage(model_id=model_id, stage=stage)
        return s

    def list_models(self, actor_id, is_superuser: bool, team_id):
        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, READ_ROLES)
        return self.repo.list_models(team_id)

    def list_versions(self, actor_id, is_superuser: bool, team_id, model_id):
        model = self.repo.get_model(model_id)
        if not model or model.team_id != team_id:
            raise HTTPException(status_code=404, detail="Model not found in this team")

        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, READ_ROLES)

        return self.repo.list_versions(model_id)
    def create_upload_url(
        self,
        actor_id,
        is_superuser: bool,
        team_id,
        model_id,
        filename: str,
        content_type: str,
    ):
        model = self.repo.get_model(model_id)
        if not model or model.team_id != team_id:
            raise HTTPException(status_code=404, detail="Model not found in this team")

        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, WRITE_ROLES)

        # выделяем номер версии заранее
        vnum = self.repo.next_version_number(model_id)

        # формируем безопасный key (контролируемый реестром)
        safe_name = filename.replace("/", "_").replace("..", "_")
        key = f"team/{team_id}/models/{model_id}/versions/{vnum}/{safe_name}"

        s3 = S3Service()
        upload_url = s3.presign_put(key=key, content_type=content_type, expires_in=900)
        artifact_uri = s3.build_artifact_uri(key)

        # upload_token чтобы потом finalize знал "что именно фиксируем"
        now = datetime.utcnow()
        token_payload = {
            "sub": str(actor_id),
            "team_id": str(team_id),
            "model_id": str(model_id),
            "version": vnum,
            "s3_key": key,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=UPLOAD_TOKEN_EXPIRE_MIN)).timestamp()),
        }
        upload_token = jwt.encode(token_payload, UPLOAD_TOKEN_SECRET, algorithm=UPLOAD_TOKEN_ALG)

        return {
            "version": vnum,
            "s3_key": key,
            "artifact_uri": artifact_uri,
            "upload_url": upload_url,
            "upload_token": upload_token,
        }

    def finalize_version(
        self,
        actor_id,
        is_superuser: bool,
        team_id,
        model_id,
        upload_token: str,
        artifact_checksum: str | None,
        framework: str | None,
        dataset_name: str | None,
        dataset_version: str | None,
        metrics: dict | None,
        params: dict | None):
        # 1) validate upload_token
        try:
            payload = jwt.decode(upload_token, UPLOAD_TOKEN_SECRET, algorithms=[UPLOAD_TOKEN_ALG])
        except JWTError:
            raise HTTPException(status_code=401, detail="Invalid upload_token")

        token_team_id = payload.get("team_id")
        token_model_id = payload.get("model_id")
        vnum = payload.get("version")
        s3_key = payload.get("s3_key")

        if not token_team_id or not token_model_id or vnum is None or not s3_key:
            raise HTTPException(status_code=400, detail="Malformed upload_token")

        if str(team_id) != str(token_team_id) or str(model_id) != str(token_model_id):
            raise HTTPException(status_code=403, detail="upload_token does not match team/model")

    
        model = self.repo.get_model(model_id)
        if not model or model.team_id != team_id:
            raise HTTPException(status_code=404, detail="Model not found in this team")

        if not is_superuser:
            role = self.repo.get_team_role(team_id, actor_id)
            self._require_role(role, WRITE_ROLES)

     
        s3 = S3Service()
        if not s3.object_exists(s3_key):
            raise HTTPException(status_code=400, detail="Artifact not found in S3 (upload not completed?)")

        artifact_uri = s3.build_artifact_uri(s3_key)


        v = self.repo.create_version(
            model_id=model_id,
            version=int(vnum),
            artifact_uri=artifact_uri,
            artifact_checksum=artifact_checksum,
            framework=framework,
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            metrics=metrics,
            params=params,
            created_by=actor_id,
        )

        self.repo.write_audit(
            actor_id=actor_id,
            action="FINALIZE_VERSION",
            model_id=model_id,
            version_id=v.id,
            payload={"version": int(vnum), "artifact_uri": artifact_uri},
        )
        return v