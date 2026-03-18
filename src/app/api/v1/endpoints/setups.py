import logging
from typing import Any, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.db.session import SessionLocal
from app.models.setup import Setup
from app.schemas.setup import Setup as SetupSchema
from app.schemas.setup import SetupCreate, SetupUpdate

logger = logging.getLogger("autotrader.api")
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
    try:
        result = await db.execute(select(Setup).offset(skip).limit(limit))
        setups = result.scalars().all()
        return setups
    except Exception as e:
        logger.error(f"Error reading setups: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error reading setups: {str(e)}")


@router.post("/", response_model=SetupSchema)
async def create_setup(
    *,
    db: AsyncSession = Depends(get_db),
    setup_in: SetupCreate,
) -> Any:
    """
    Create new setup.
    """
    try:
        setup = Setup(
            symbol=setup_in.symbol,
            direction=setup_in.direction,
            entry_type=setup_in.entry_type,
            entry_price=setup_in.entry_price,
            stop_loss_price=setup_in.stop_loss_price,
            take_profit_price=setup_in.take_profit_price,
            position_size_type=setup_in.position_size_type,
            position_size_value=setup_in.position_size_value,
            valid_from=setup_in.valid_from,
            valid_until=setup_in.valid_until,
            confidence=setup_in.confidence,
            status=setup_in.status,
            strategy_version=setup_in.strategy_version,
        )
        db.add(setup)
        await db.commit()
        await db.refresh(setup)
        return setup
    except Exception as e:
        logger.error(f"Error creating setup: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error creating setup: {str(e)}")


@router.get("/{id}", response_model=SetupSchema)
async def read_setup_by_id(
    id: int,
    db: AsyncSession = Depends(get_db),
) -> Any:
    """
    Get setup by ID.
    """
    try:
        result = await db.execute(select(Setup).filter(Setup.id == id))
        setup = result.scalars().first()
        if not setup:
            raise HTTPException(status_code=404, detail="Setup not found")
        return setup
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error reading setup {id}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error reading setup: {str(e)}")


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
    try:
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
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating setup {id}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error updating setup: {str(e)}")


@router.delete("/{id}", response_model=SetupSchema)
async def delete_setup(
    *,
    db: AsyncSession = Depends(get_db),
    id: int,
) -> Any:
    """
    Delete a setup.
    """
    try:
        result = await db.execute(select(Setup).filter(Setup.id == id))
        setup = result.scalars().first()
        if not setup:
            raise HTTPException(status_code=404, detail="Setup not found")

        await db.delete(setup)
        await db.commit()
        return setup
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting setup {id}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error deleting setup: {str(e)}")
