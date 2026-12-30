
import logging

import pytest

from backend.core.logging_config import (
    APP_LOGGER_NAME,
    configure_logging,
    get_logger,
    shutdown_logging,
)


pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def cleanup_logging():

    shutdown_logging()

    yield

    shutdown_logging()


def test_logger_configuration(tmp_path):

    logger = configure_logging(
        log_level="INFO",
        log_dir=tmp_path,
    )

    assert logger.name == APP_LOGGER_NAME
    assert logger.level == logging.INFO
    assert len(logger.handlers) == 3
    assert logger.propagate is False


def test_application_log_creation(tmp_path):

    configure_logging(
        log_level="INFO",
        log_dir=tmp_path,
    )

    logger = get_logger("test")

    logger.info("Application test message")

    content = (
        tmp_path / "app.log"
    ).read_text(encoding="utf-8")

    assert "Application test message" in content


def test_error_log_creation(tmp_path):

    configure_logging(
        log_level="INFO",
        log_dir=tmp_path,
    )

    logger = get_logger("test")

    logger.error("Application error message")

    content = (
        tmp_path / "error.log"
    ).read_text(encoding="utf-8")

    assert "Application error message" in content


def test_info_not_written_to_error_log(tmp_path):

    configure_logging(
        log_level="INFO",
        log_dir=tmp_path,
    )

    logger = get_logger("test")

    logger.info("Information message")

    logger.error("Error message")

    content = (
        tmp_path / "error.log"
    ).read_text(encoding="utf-8")

    assert "Information message" not in content
    assert "Error message" in content


def test_debug_filtered_at_info_level(tmp_path):

    configure_logging(
        log_level="INFO",
        log_dir=tmp_path,
    )

    logger = get_logger("test")

    logger.debug("Hidden debug message")

    logger.info("Visible info message")

    content = (
        tmp_path / "app.log"
    ).read_text(encoding="utf-8")

    assert "Hidden debug message" not in content
    assert "Visible info message" in content


def test_debug_enabled(tmp_path):

    configure_logging(
        log_level="DEBUG",
        log_dir=tmp_path,
    )

    logger = get_logger("test")

    logger.debug("Visible debug message")

    content = (
        tmp_path / "app.log"
    ).read_text(encoding="utf-8")

    assert "Visible debug message" in content


def test_repeated_configuration_no_duplicates(
    tmp_path,
):

    configure_logging(
        log_dir=tmp_path,
    )

    logger = configure_logging(
        log_dir=tmp_path,
    )

    assert len(logger.handlers) == 3

    logger.info("Unique test message")

    content = (
        tmp_path / "app.log"
    ).read_text(encoding="utf-8")

    assert content.count(
        "Unique test message"
    ) == 1


def test_child_logger_name():

    logger = get_logger(
        "services.project_service"
    )

    assert logger.name == (
        "rfp_portal.services.project_service"
    )


def test_invalid_logging_level(tmp_path):

    with pytest.raises(ValueError):

        configure_logging(
            log_level="INVALID",
            log_dir=tmp_path,
        )


def test_invalid_max_file_size(tmp_path):

    with pytest.raises(ValueError):

        configure_logging(
            log_dir=tmp_path,
            max_bytes=0,
        )


def test_invalid_backup_count(tmp_path):

    with pytest.raises(ValueError):

        configure_logging(
            log_dir=tmp_path,
            backup_count=0,
        )


def test_empty_logger_name():

    with pytest.raises(ValueError):

        get_logger("   ")


def test_log_rotation(tmp_path):

    configure_logging(
        log_level="INFO",
        log_dir=tmp_path,
        max_bytes=200,
        backup_count=2,
    )

    logger = get_logger("rotation")

    for index in range(20):

        logger.info(
            "Rotation test %s %s",
            index,
            "X" * 100,
        )

    assert (tmp_path / "app.log").exists()

    assert (tmp_path / "app.log.1").exists()

    assert len(
        list(tmp_path.glob("app.log.*"))
    ) <= 2


def test_logging_shutdown(tmp_path):

    logger = configure_logging(
        log_dir=tmp_path,
    )

    shutdown_logging()

    assert logger.handlers == []


def test_error_log_at_critical_level(tmp_path):

    configure_logging(
        log_level="CRITICAL",
        log_dir=tmp_path,
    )

    logger = get_logger("test")

    logger.error("Dedicated error message")

    content = (
        tmp_path / "error.log"
    ).read_text(encoding="utf-8")

    assert "Dedicated error message" in content

    assert not (
        tmp_path / "app.log"
    ).exists()
