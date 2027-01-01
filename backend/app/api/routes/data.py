from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_session, get_storage
from app.services.data_deletion import (
    DataDeletionService,
    DataSummary,
    DeletionSummary,
)
from app.services.file_storage import LocalFileStorage

router = APIRouter(prefix="/data", tags=["data"])

SessionDep = Annotated[Session, Depends(get_session)]
StorageDep = Annotated[LocalFileStorage, Depends(get_storage)]


@router.get("", response_model=DataSummary)
def get_data_summary(session: SessionDep, storage: StorageDep) -> DataSummary:
    return DataDeletionService(session, storage).summary()


@router.delete("", response_model=DeletionSummary)
def delete_all_candidate_data(
    session: SessionDep, storage: StorageDep
) -> DeletionSummary:
    return DataDeletionService(session, storage).delete_all()
