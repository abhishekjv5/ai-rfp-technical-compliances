
import logging

from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import RLock

from backend.core.config import BASE_DIR, settings


APP_LOGGER_NAME = "rfp_portal"

VALID_LOG_LEVELS = {
    "DEBUG",
    "INFO",
    "WARNING",
    "ERROR",
    "CRITICAL",
}

LOG_FORMAT = (
    "%(asctime)s | "
    "%(levelname)-8s | "
    "%(name)s | "
    "%(message)s"
)

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_config_lock = RLock()


def configure_logging(
    log_level: str | None = None,
    log_dir: str | Path | None = None,
    max_bytes: int | None = None,
    backup_count: int | None = None,
) -> logging.Logger:
    """Configure centralized application logging."""

    level_name = (
        settings.LOG_LEVEL
        if log_level is None
        else log_level
    ).strip().upper()

    if level_name not in VALID_LOG_LEVELS:

        raise ValueError(
            f"Invalid logging level: {level_name}"
        )

    resolved_log_dir = Path(
        settings.LOG_DIR
        if log_dir is None
        else log_dir
    )

    if not resolved_log_dir.is_absolute():

        resolved_log_dir = (
            BASE_DIR / resolved_log_dir
        )

    resolved_log_dir = resolved_log_dir.resolve()

    resolved_max_bytes = (
        settings.LOG_MAX_BYTES
        if max_bytes is None
        else max_bytes
    )

    resolved_backup_count = (
        settings.LOG_BACKUP_COUNT
        if backup_count is None
        else backup_count
    )

    if resolved_max_bytes <= 0:

        raise ValueError(
            "Maximum log file size must be positive."
        )

    if resolved_backup_count < 1:

        raise ValueError(
            "Log backup count must be at least one."
        )

    level = getattr(logging, level_name)

    with _config_lock:

        resolved_log_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        logger = logging.getLogger(
            APP_LOGGER_NAME
        )

        formatter = logging.Formatter(
            fmt=LOG_FORMAT,
            datefmt=DATE_FORMAT,
        )

        new_handlers = []

        try:

            # Console logging

            console_handler = logging.StreamHandler()

            new_handlers.append(console_handler)

            console_handler.setLevel(level)

            console_handler.setFormatter(formatter)

            # General application log

            app_handler = RotatingFileHandler(
                filename=resolved_log_dir / "app.log",
                maxBytes=resolved_max_bytes,
                backupCount=resolved_backup_count,
                encoding="utf-8",
                delay=True,
            )

            new_handlers.append(app_handler)

            app_handler.setLevel(level)

            app_handler.setFormatter(formatter)

            # Dedicated error log

            error_handler = RotatingFileHandler(
                filename=resolved_log_dir / "error.log",
                maxBytes=resolved_max_bytes,
                backupCount=resolved_backup_count,
                encoding="utf-8",
                delay=True,
            )

            new_handlers.append(error_handler)

            error_handler.setLevel(logging.ERROR)

            error_handler.setFormatter(formatter)

        except Exception:

            for handler in new_handlers:

                handler.close()

            raise

        # Prevent duplicate handlers during
        # repeated application initialization.

        for handler in list(logger.handlers):

            logger.removeHandler(handler)

            handler.close()

        # Preserve ERROR messages even when the
        # application threshold is CRITICAL.

        logger.setLevel(
            min(level, logging.ERROR)
        )

        # Prevent duplicate messages from the
        # Python root logger.

        logger.propagate = False

        logger.disabled = False

        for handler in new_handlers:

            logger.addHandler(handler)

        return logger


def get_logger(
    name: str | None = None,
) -> logging.Logger:
    """Return the application logger or a child logger."""

    if name is None:

        return logging.getLogger(
            APP_LOGGER_NAME
        )

    name = name.strip()

    if not name:

        raise ValueError(
            "Logger name cannot be empty."
        )

    return logging.getLogger(
        f"{APP_LOGGER_NAME}.{name}"
    )


def shutdown_logging() -> None:
    """Release application logging resources."""

    with _config_lock:

        logger = logging.getLogger(
            APP_LOGGER_NAME
        )

        for handler in list(logger.handlers):

            logger.removeHandler(handler)

            handler.close()
