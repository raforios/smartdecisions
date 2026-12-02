'''
    Configuring Logger
'''
import os
import logging
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

def local_time_converter() -> object:
    '''
        How each line is stamped: in the service's zone (TARGET_TIMEZONE), as
        the database stores its times, so CloudWatch reads in local hours and
        not in the Lambda's UTC. Read from the process environment, like
        LOG_LEVEL: the environment loader logs through this logger, so it
        cannot be used here. Without the zone, the machine's clock.
    '''
    zone_name = os.environ.get('TARGET_TIMEZONE')
    if not zone_name:
        return time.localtime
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError):
        return time.localtime
    return lambda seconds: datetime.fromtimestamp(seconds, tz = zone).timetuple()

def setup_logger(name):
    ''' 
        Logger Config
    '''
    log_level_str = os.environ.get('LOG_LEVEL', 'INFO').upper()
    level = getattr(logging, log_level_str, logging.INFO)

    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    formatter.converter = local_time_converter()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)

    logger = logging.getLogger(name)
    logger.setLevel(level)

    if not logger.handlers:
        logger.addHandler(stream_handler)
        # error_handler = logging.StreamHandler(sys.stderr)
        # error_handler.setFormatter(formatter)
        # logger.addHandler(error_handler)

    logger.propagate = False

    return logger

custom_logger = setup_logger('smartbear')
