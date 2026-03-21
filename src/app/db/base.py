# Import all the models, so that Base has them before being
# imported by Alembic
from app.db.base_class import Base  # noqa
from app.models.alert import Alert  # noqa
from app.models.daily_pnl_history import DailyPnlHistory  # noqa
from app.models.setup import Setup  # noqa
from app.models.telegram_report import TelegramReport  # noqa
