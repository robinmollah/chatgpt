import logging
from typing import Any, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.db.session import SessionLocal
from app.models.alert import Alert
from app.schemas.alert import Alert as AlertSchema
from app.schemas.alert import AlertCreate, AlertUpdate

logger = logging.getLogger("autotrader.api")
router = APIRouter()


async def get_db():
    async with SessionLocal() as session:
        yield session


@router.get("/", response_model=List[AlertSchema])
async def read_alerts(
    db: AsyncSession = Depends(get_db),
    skip: int = 0,
    limit: int = 100,
) -> Any:
    """
    Retrieve alerts.
    """
    try:
        result = await db.execute(select(Alert).offset(skip).limit(limit))
        alerts = result.scalars().all()
        return alerts
    except Exception as e:
        logger.error(f"Error reading alerts: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error reading alerts: {str(e)}")


@router.post("/", response_model=AlertSchema)
async def create_alert(
    *,
    db: AsyncSession = Depends(get_db),
    alert_in: AlertCreate,
) -> Any:
    """
    Create new alert.
    """
    try:
        alert = Alert(
            symbol=alert_in.symbol, condition=alert_in.condition, price=alert_in.price, is_active=alert_in.is_active
        )
        db.add(alert)
        await db.commit()
        await db.refresh(alert)
        return alert
    except Exception as e:
        logger.error(f"Error creating alert: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error creating alert: {str(e)}")


@router.get("/{id}", response_model=AlertSchema)
async def read_alert_by_id(
    id: int,
    db: AsyncSession = Depends(get_db),
) -> Any:
    """
    Get alert by ID.
    """
    try:
        result = await db.execute(select(Alert).filter(Alert.id == id))
        alert = result.scalars().first()
        if not alert:
            raise HTTPException(status_code=404, detail="Alert not found")
        return alert
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error reading alert {id}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error reading alert: {str(e)}")


@router.patch("/{id}", response_model=AlertSchema)
async def update_alert(
    *,
    db: AsyncSession = Depends(get_db),
    id: int,
    alert_in: AlertUpdate,
) -> Any:
    """
    Update an alert.
    """
    try:
        result = await db.execute(select(Alert).filter(Alert.id == id))
        alert = result.scalars().first()
        if not alert:
            raise HTTPException(status_code=404, detail="Alert not found")

        update_data = alert_in.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(alert, field, value)

        db.add(alert)
        await db.commit()
        await db.refresh(alert)
        return alert
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating alert {id}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error updating alert: {str(e)}")


@router.delete("/{id}", response_model=AlertSchema)
async def delete_alert(
    *,
    db: AsyncSession = Depends(get_db),
    id: int,
) -> Any:
    """
    Delete an alert.
    """
    try:
        result = await db.execute(select(Alert).filter(Alert.id == id))
        alert = result.scalars().first()
        if not alert:
            raise HTTPException(status_code=404, detail="Alert not found")

        await db.delete(alert)
        await db.commit()
        return alert
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting alert {id}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error deleting alert: {str(e)}")
