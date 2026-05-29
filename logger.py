import logging
import os
from logging.handlers import TimedRotatingFileHandler

LOG_DIR = os.path.join(os.path.dirname(__file__), "app-log")
_loggers: dict[str, logging.Logger] = {}


def get_logger(name: str, log_dir: str = LOG_DIR) -> logging.Logger:
    """
    공통 로거 팩토리.
    - StreamHandler: 터미널 출력
    - TimedRotatingFileHandler: app-log/{name}.log, 자정 기준 일별 rotate, 30일 보관
    - 같은 name으로 두 번 호출해도 핸들러 중복 없음
    """
    if name in _loggers:
        return _loggers[name]

    os.makedirs(log_dir, exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    if logger.handlers:
        _loggers[name] = logger
        return logger

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 터미널
    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.INFO)
    stream_handler.setFormatter(fmt)

    # 파일 (모듈명 기준)
    log_file = os.path.join(log_dir, f"{name.split('.')[-1]}.log")
    file_handler = TimedRotatingFileHandler(
        log_file, when="midnight", interval=1, backupCount=30, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)

    logger.addHandler(stream_handler)
    logger.addHandler(file_handler)
    logger.propagate = False

    _loggers[name] = logger
    return logger
