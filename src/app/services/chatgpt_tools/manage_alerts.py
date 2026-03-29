from typing import Any, Dict

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.alert import Alert

ALERT_CONDITIONS = {">", "<", ">=", "<="}
PNL_ALERT_SYMBOLS = {"PNL", "TOTAL_PNL", "PNL_TOTAL"}


def _normalize_alert_symbol(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if normalized in PNL_ALERT_SYMBOLS:
        return "PNL"
    return normalized

MANAGE_ALERTS_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "manage_alerts",
    "description": "Create, list, enable, disable, or delete alerts. Use symbol=PNL for total unrealized PNL alerts.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["list", "add", "edit", "enable", "disable", "delete"],
                "description": "Alert action to perform.",
            },
            "id": {
                "type": ["integer", "null"],
                "description": "Alert ID for enable, disable, and delete actions.",
            },
            "symbol": {
                "type": ["string", "null"],
                "description": "Trading symbol for a new alert (e.g. BTC/USDT) or PNL for total unrealized PNL.",
            },
            "condition": {
                "type": ["string", "null"],
                "enum": [">", "<", ">=", "<=", None],
                "description": "Comparison operator for a new alert.",
            },
            "price": {
                "type": ["number", "null"],
                "description": "Target price for a new alert.",
            },
            "description": {
                "type": ["string", "null"],
                "description": "Optional note for a new alert.",
            },
            "updates": {
                "type": ["object", "null"],
                "description": "Optional fields to change when editing an alert.",
                "properties": {
                    "symbol": {"type": ["string", "null"]},
                    "condition": {
                        "type": ["string", "null"],
                        "enum": [">", "<", ">=", "<="],
                    },
                    "price": {"type": ["number", "null"]},
                    "description": {"type": ["string", "null"]},
                    "is_active": {"type": ["boolean", "null"]},
                },
                "required": ["symbol", "condition", "price", "description", "is_active"],
                "additionalProperties": False,
            },
            "limit": {
                "type": ["integer", "null"],
                "description": "Maximum number of alerts to list.",
            },
        },
        "required": ["action", "id", "symbol", "condition", "price", "description", "updates", "limit"],
        "additionalProperties": False,
    },
    "strict": True,
}


def _serialize_alert(alert: Alert) -> Dict[str, Any]:
    return {
        "id": alert.id,
        "symbol": alert.symbol,
        "condition": alert.condition,
        "price": alert.price,
        "description": alert.description,
        "is_active": alert.is_active,
        "is_triggered": alert.is_triggered,
        "triggered_at": alert.triggered_at.isoformat() if alert.triggered_at else None,
        "created_at": alert.created_at.isoformat() if alert.created_at else None,
    }


def _alert_display(alert: Any) -> str:
    is_active = alert.is_active if hasattr(alert, "is_active") else alert.get("is_active")
    is_triggered = alert.is_triggered if hasattr(alert, "is_triggered") else alert.get("is_triggered")
    alert_id = alert.id if hasattr(alert, "id") else alert.get("id")
    symbol = alert.symbol if hasattr(alert, "symbol") else alert.get("symbol")
    condition = alert.condition if hasattr(alert, "condition") else alert.get("condition")
    price = alert.price if hasattr(alert, "price") else alert.get("price")

    status = "active" if is_active and not is_triggered else "paused"
    if is_triggered:
        status = "triggered"
    return f"#{alert_id} {symbol} {condition} {price} [{status}]"


def _alert_summary(action: str, result: Dict[str, Any]) -> str:
    if action == "list":
        count = result.get("count", 0)
        if count == 0:
            return "No alerts found."
        alerts = result.get("alerts", [])
        return f"Found {count} alert(s): " + "; ".join(_alert_display(alert) for alert in alerts)

    if action == "add":
        return f"Created alert {_alert_display(result.get('alert', {}))}."
    if action == "edit":
        return f"Updated alert {_alert_display(result.get('alert', {}))}."
    if action == "enable":
        return f"Enabled alert {_alert_display(result.get('alert', {}))}."
    if action == "disable":
        return f"Disabled alert {_alert_display(result.get('alert', {}))}."
    if action == "delete":
        return f"Deleted alert #{result.get('id')}."

    return "Alert action completed."


async def manage_alerts(args: Dict[str, Any]) -> Dict[str, Any]:
    action = str(args.get("action", "")).lower().strip()
    if action not in {"list", "add", "edit", "enable", "disable", "delete"}:
        raise ValueError("Invalid alert action.")

    async with SessionLocal() as db:
        if action == "list":
            limit_raw = args.get("limit", 10)
            if limit_raw in (None, ""):
                limit_raw = 10
            try:
                limit = max(1, min(50, int(limit_raw)))
            except (TypeError, ValueError):
                raise ValueError("Alert list limit must be a number.")

            result = await db.execute(select(Alert).order_by(Alert.id.desc()).limit(limit))
            alerts = result.scalars().all()
            alerts_payload = [_serialize_alert(alert) for alert in alerts]
            return {
                "status": "ok",
                "action": "list",
                "count": len(alerts),
                "alerts": alerts_payload,
                "summary": _alert_summary("list", {"count": len(alerts), "alerts": alerts_payload}),
            }

        if action == "add":
            symbol_raw = args.get("symbol")
            symbol = _normalize_alert_symbol(str(symbol_raw)) if symbol_raw is not None else ""

            condition_raw = args.get("condition")
            condition = str(condition_raw).strip() if condition_raw is not None else ""
            price = args.get("price")
            description = args.get("description")

            if not symbol:
                raise ValueError("Alert symbol is required.")
            if condition not in ALERT_CONDITIONS:
                raise ValueError("Alert condition must be one of: >, <, >=, <=.")
            try:
                price_value = float(price)
            except (TypeError, ValueError):
                raise ValueError("Alert price must be a number.")

            alert = Alert(
                symbol=symbol,
                condition=condition,
                price=price_value,
                description=description,
                is_active=True,
                is_triggered=False,
            )
            db.add(alert)
            await db.commit()
            await db.refresh(alert)
            alert_payload = _serialize_alert(alert)
            return {
                "status": "created",
                "action": "add",
                "alert": alert_payload,
                "summary": _alert_summary("add", {"alert": alert_payload}),
            }

        alert_id = args.get("id")
        try:
            alert_id_int = int(alert_id)
        except (TypeError, ValueError):
            raise ValueError("Alert ID must be provided for this action.")

        result = await db.execute(select(Alert).where(Alert.id == alert_id_int))
        alert = result.scalars().first()
        if not alert:
            raise ValueError("Alert not found.")

        if action == "edit":
            updates = args.get("updates") or {}
            if not isinstance(updates, dict):
                raise ValueError("Alert updates must be an object.")

            if "symbol" in updates and updates["symbol"] is not None:
                alert.symbol = _normalize_alert_symbol(str(updates["symbol"]))
            if "condition" in updates and updates["condition"] is not None:
                condition = str(updates["condition"]).strip()
                if condition not in ALERT_CONDITIONS:
                    raise ValueError("Alert condition must be one of: >, <, >=, <=.")
                alert.condition = condition
            if "price" in updates and updates["price"] is not None:
                try:
                    alert.price = float(updates["price"])
                except (TypeError, ValueError):
                    raise ValueError("Alert price must be a number.")
            if "description" in updates:
                desc = updates["description"]
                alert.description = None if desc in ("", None) else str(desc)
            if "is_active" in updates and updates["is_active"] is not None:
                alert.is_active = bool(updates["is_active"])

            db.add(alert)
            await db.commit()
            await db.refresh(alert)
            alert_payload = _serialize_alert(alert)
            return {
                "status": "updated",
                "action": action,
                "alert": alert_payload,
                "summary": _alert_summary("edit", {"alert": alert_payload}),
            }

        if action == "enable":
            alert.is_active = True
            alert.is_triggered = False
            alert.triggered_at = None
        elif action == "disable":
            alert.is_active = False
        elif action == "delete":
            await db.delete(alert)
            await db.commit()
            return {
                "status": "deleted",
                "action": action,
                "id": alert_id_int,
                "summary": _alert_summary("delete", {"id": alert_id_int}),
            }

        db.add(alert)
        await db.commit()
        await db.refresh(alert)
        alert_payload = _serialize_alert(alert)
        return {
            "status": "updated",
            "action": action,
            "alert": alert_payload,
            "summary": _alert_summary(action, {"alert": alert_payload}),
        }
