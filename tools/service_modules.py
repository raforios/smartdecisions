'''
    The modules of a microservice, for the tools that read its contract or run
    its code instead of repeating it.

    A service imports its own packages from its folder (`from core.utils import
    ...`), so its folder goes first on the path and its modules are loaded at
    run time, once the folder is there. A tool whose service validates its
    environment on import loads the service's `.env` before the first module.
'''
import importlib
import sys
from pathlib import Path
from types import ModuleType

SERVICES_PATH = Path(__file__).resolve().parents[1] / 'services'


def service_path(service: str) -> Path:
    '''
        The service's folder, placed first on the path.

        Args:
            service (str): The service's folder name under `services/`.

        Returns:
            Path: The service's folder.
    '''
    folder = SERVICES_PATH / service
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    return folder


def service_module(
    service: str,
    name: str
) -> ModuleType:
    '''
        A module of the service, imported from its folder.

        Args:
            service (str): The service's folder name under `services/`.
            name (str): The module, as the service imports it (`schemas.finance`).

        Returns:
            ModuleType: The loaded module.
    '''
    service_path(service)
    return importlib.import_module(name)
