import logging
import os

import pytest

import logger as logger_module


@pytest.fixture(autouse=True)
def clean_loggers():
    """각 테스트 전 logger 캐시 초기화."""
    logger_module._loggers.clear()
    yield
    logger_module._loggers.clear()


def test_get_logger_creates_handlers(tmp_path):
    log = logger_module.get_logger("test_mod", log_dir=str(tmp_path))
    handler_types = [type(h) for h in log.handlers]
    assert logging.StreamHandler in handler_types


def test_log_file_created(tmp_path):
    logger_module.get_logger("mymod", log_dir=str(tmp_path))
    log_files = list(tmp_path.glob("*.log"))
    assert len(log_files) == 1
    assert "mymod" in log_files[0].name


def test_get_logger_no_duplicate_handlers(tmp_path):
    logger_module.get_logger("dup", log_dir=str(tmp_path))
    logger_module._loggers.pop("dup")  # 캐시만 제거 (핸들러는 유지)
    log = logger_module.get_logger("dup", log_dir=str(tmp_path))
    # 이미 핸들러가 붙어있으면 추가하지 않음
    assert len(log.handlers) <= 2


def test_app_log_dir_autocreated(tmp_path):
    nested = tmp_path / "new_logs"
    logger_module.get_logger("dirtest", log_dir=str(nested))
    assert nested.exists()
