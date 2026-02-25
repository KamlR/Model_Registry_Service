from sqlalchemy import func
from sqlalchemy.orm import Session

from db.models import Model, ModelVersion, ModelStage, AuditLog, TeamMember


class ModelsRepo:
    def __init__(self, db: Session):
        self.db = db

    def get_team_role(self, team_id, user_id) -> str | None:
        m = (
            self.db.query(TeamMember)
            .filter(TeamMember.team_id == team_id, TeamMember.user_id == user_id)
            .one_or_none()
        )
        return m.role if m else None

    def create_model(self, team_id, name: str, description: str | None) -> Model:
        obj = Model(team_id=team_id, name=name, description=description)
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def get_model(self, model_id) -> Model | None:
        return self.db.query(Model).filter(Model.id == model_id).one_or_none()

    def get_model_by_name(self, team_id, name: str) -> Model | None:
        return (
            self.db.query(Model)
            .filter(Model.team_id == team_id, Model.name == name)
            .one_or_none()
        )

    def list_models(self, team_id) -> list[Model]:
        return (
            self.db.query(Model)
            .filter(Model.team_id == team_id)
            .order_by(Model.created_at.desc())
            .all()
        )

    def next_version_number(self, model_id) -> int:
        # returns next integer version: max(version)+1, starts from 0
        max_v = self.db.query(func.max(ModelVersion.version)).filter(ModelVersion.model_id == model_id).scalar()
        return int(max_v + 1) if max_v is not None else 0

    def create_version(
        self,
        model_id,
        version: int,
        artifact_uri: str,
        artifact_checksum: str | None,
        framework: str | None,
        dataset_name: str | None,
        dataset_version: str | None,
        metrics: dict | None,
        params: dict | None,
        created_by,
    ) -> ModelVersion:
        v = ModelVersion(
            model_id=model_id,
            version=version,
            artifact_uri=artifact_uri,
            artifact_checksum=artifact_checksum,
            framework=framework,
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            metrics=metrics,
            params=params,
            created_by=created_by,
        )
        self.db.add(v)
        self.db.commit()
        self.db.refresh(v)
        return v

    def get_version(self, model_id, version: int) -> ModelVersion | None:
        return (
            self.db.query(ModelVersion)
            .filter(ModelVersion.model_id == model_id, ModelVersion.version == version)
            .one_or_none()
        )

    def list_versions(self, model_id) -> list[ModelVersion]:
        return (
            self.db.query(ModelVersion)
            .filter(ModelVersion.model_id == model_id)
            .order_by(ModelVersion.version.desc())
            .all()
        )

    def get_stage(self, model_id, stage: str) -> ModelStage | None:
        return (
            self.db.query(ModelStage)
            .filter(ModelStage.model_id == model_id, ModelStage.stage == stage)
            .one_or_none()
        )

    def upsert_stage(self, model_id, stage: str, version_id, updated_by) -> ModelStage:
        row = self.get_stage(model_id, stage)
        if row is None:
            row = ModelStage(model_id=model_id, stage=stage, version_id=version_id, updated_by=updated_by)
            self.db.add(row)
        else:
            row.version_id = version_id
            row.updated_by = updated_by
        self.db.commit()
        self.db.refresh(row)
        return row

    def write_audit(self, actor_id, action: str, model_id=None, version_id=None, payload: dict | None = None) -> AuditLog:
        a = AuditLog(actor_id=actor_id, action=action, model_id=model_id, version_id=version_id, payload=payload or {})
        self.db.add(a)
        self.db.commit()
        self.db.refresh(a)
        return a