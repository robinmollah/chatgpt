from typing import Any, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.db.session import SessionLocal
from app.models.setup import Setup
from app.schemas.setup import Setup as SetupSchema
from app.schemas.setup import SetupCreate, SetupUpdate

router = APIRouter()


async def get_db():
    async with SessionLocal() as session:
        yield session


@router.get("/", response_model=List[SetupSchema])
async def read_setups(
    db: AsyncSession = Depends(get_db),
    skip: int = 0,
    limit: int = 100,
) -> Any:
    """
    Retrieve setups.
    """
    result = await db.execute(select(Setup).offset(skip).limit(limit))
    setups = result.scalars().all()
    return setups


@router.post("/", response_model=SetupSchema)
async def create_setup(
    *,
    db: AsyncSession = Depends(get_db),
    setup_in: SetupCreate,
) -> Any:
    """
    Create new setup.
    """
    setup = Setup(
        title=setup_in.title,
        bias=setup_in.bias,
        entry_trigger=setup_in.entry_trigger,
        entry_zone=setup_in.entry_zone,
        stop_loss=setup_in.stop_loss,
        take_profit=setup_in.take_profit,
        invalidation=setup_in.invalidation,
        confluence=setup_in.confluence,
        risk=setup_in.risk,
    )
    db.add(setup)
    await db.commit()
    await db.refresh(setup)
    return setup


@router.get("/{id}", response_model=SetupSchema)
async def read_setup_by_id(
    id: int,
    db: AsyncSession = Depends(get_db),
) -> Any:
    """
    Get setup by ID.
    """
    result = await db.execute(select(Setup).filter(Setup.id == id))
    setup = result.scalars().first()
    if not setup:
        raise HTTPException(status_code=404, detail="Setup not found")
    return setup


@router.patch("/{id}", response_model=SetupSchema)
async def update_setup(
    *,
    db: AsyncSession = Depends(get_db),
    id: int,
    setup_in: SetupUpdate,
) -> Any:
    """
    Update a setup.
    """
    result = await db.execute(select(Setup).filter(Setup.id == id))
    setup = result.scalars().first()
    if not setup:
        raise HTTPException(status_code=404, detail="Setup not found")

    update_data = setup_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(setup, field, value)

    db.add(setup)
    await db.commit()
    await db.refresh(setup)
    return setup


@router.delete("/{id}", response_model=SetupSchema)
async def delete_setup(
    *,
    db: AsyncSession = Depends(get_db),
    id: int,
) -> Any:
    """
    Delete a setup.
    """
    result = await db.execute(select(Setup).filter(Setup.id == id))
    setup = result.scalars().first()
    if not setup:
        raise HTTPException(status_code=404, detail="Setup not found")

    await db.delete(setup)
    await db.commit()
    return setup
