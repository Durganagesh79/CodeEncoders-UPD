from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import create_engine, desc, text
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings
from .models import AnalysisRecord, Base
from .schemas import (
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
    BriefSection,
    ClarificationQuestion,
    DeliverableItem,
    HistorySummary,
    ProjectBrief,
    RequirementStatus,
)


def create_db_engine(database_url: str):
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


_settings = get_settings()
engine = create_db_engine(_settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class AnalysisRepository:
    """Persistence abstraction supporting SQLite locally and PostgreSQL in production."""

    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _counts(analysis: AnalysisResult) -> tuple[int, int, int]:
        confirmed = sum(1 for r in analysis.requirements if r.status == RequirementStatus.CONFIRMED)
        unclear = sum(1 for r in analysis.requirements if r.status == RequirementStatus.UNCLEAR)
        missing_reqs = [r for r in analysis.requirements if r.status == RequirementStatus.MISSING]
        missing_req_names = {r.item.lower().strip() for r in missing_reqs}
        extra_missing = sum(
            1
            for m in analysis.missing_information
            if m.item.lower().strip() not in missing_req_names
        )
        missing = len(missing_req_names) + extra_missing
        return confirmed, unclear, missing

    def save(self, analysis: AnalysisResult) -> AnalysisResult:
        confirmed, unclear, missing = self._counts(analysis)
        payload = analysis.model_dump_json()
        existing = (
            self.db.query(AnalysisRecord)
            .filter(AnalysisRecord.analysis_id == analysis.analysis_id)
            .first()
        )
        now = datetime.now(timezone.utc)
        if existing:
            existing.project_title = analysis.project_title
            existing.status = analysis.status.value
            existing.confirmed_count = confirmed
            existing.unclear_count = unclear
            existing.missing_count = missing
            existing.completeness_score = analysis.completeness.score
            existing.payload_json = payload
            existing.updated_at = now
        else:
            record = AnalysisRecord(
                analysis_id=analysis.analysis_id,
                brief_id=analysis.brief.brief_id,
                project_title=analysis.project_title,
                analysis_mode=analysis.analysis_mode.value,
                status=analysis.status.value,
                confirmed_count=confirmed,
                unclear_count=unclear,
                missing_count=missing,
                completeness_score=analysis.completeness.score,
                payload_json=payload,
                created_at=now,
                updated_at=now,
            )
            self.db.add(record)
        self.db.commit()
        return analysis

    def list_history(self) -> List[HistorySummary]:
        records = (
            self.db.query(AnalysisRecord)
            .order_by(desc(AnalysisRecord.created_at))
            .limit(100)
            .all()
        )
        results: List[HistorySummary] = []
        for rec in records:
            results.append(
                HistorySummary(
                    analysis_id=rec.analysis_id,
                    project_title=rec.project_title,
                    created_at=rec.created_at.isoformat(),
                    confirmed_count=rec.confirmed_count,
                    unclear_count=rec.unclear_count,
                    missing_count=rec.missing_count,
                    completeness_score=rec.completeness_score,
                    analysis_mode=AnalysisMode(rec.analysis_mode),
                    status=AnalysisStatus(rec.status),
                )
            )
        return results

    def get(self, analysis_id: str) -> Optional[AnalysisResult]:
        rec = (
            self.db.query(AnalysisRecord)
            .filter(AnalysisRecord.analysis_id == analysis_id)
            .first()
        )
        if not rec:
            return None
        try:
            data = json.loads(rec.payload_json)
            return AnalysisResult.model_validate(data)
        except Exception:
            return None

    def rename(self, analysis_id: str, project_title: str) -> Optional[AnalysisResult]:
        analysis = self.get(analysis_id)
        if not analysis:
            return None
        analysis.project_title = project_title
        analysis.project_info.project_title = project_title
        analysis.brief.project_title = project_title
        return self.save(analysis)

    def update_brief(
        self, brief_id: str, project_title: str, sections: List[BriefSection]
    ) -> Optional[ProjectBrief]:
        rec = (
            self.db.query(AnalysisRecord)
            .filter(AnalysisRecord.brief_id == brief_id)
            .first()
        )
        if not rec:
            return None
        try:
            analysis = AnalysisResult.model_validate(json.loads(rec.payload_json))
        except Exception:
            return None
        analysis.project_title = project_title
        analysis.project_info.project_title = project_title
        analysis.brief.project_title = project_title
        analysis.brief.sections = sections
        analysis.brief.updated_at = datetime.now(timezone.utc).isoformat()
        analysis.status = AnalysisStatus.IN_REVIEW
        self.save(analysis)
        return analysis.brief

    def update_deliverables(
        self, analysis_id: str, deliverables: List[DeliverableItem]
    ) -> Optional[AnalysisResult]:
        analysis = self.get(analysis_id)
        if not analysis:
            return None
        analysis.deliverables = deliverables
        return self.save(analysis)

    def update_questions(
        self, analysis_id: str, questions: List[ClarificationQuestion]
    ) -> Optional[AnalysisResult]:
        analysis = self.get(analysis_id)
        if not analysis:
            return None
        analysis.clarification_questions = questions
        return self.save(analysis)

    def delete(self, analysis_id: str) -> bool:
        rec = (
            self.db.query(AnalysisRecord)
            .filter(AnalysisRecord.analysis_id == analysis_id)
            .first()
        )
        if not rec:
            return False
        self.db.delete(rec)
        self.db.commit()
        return True

    def health_check(self) -> str:
        try:
            self.db.execute(text("SELECT 1"))
            return "ok"
        except Exception:
            return "error"

