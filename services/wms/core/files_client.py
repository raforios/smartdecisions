'''
    Files through FILES, the only one that touches the bucket: read, store,
    delete and download (the FILES block of the boilerplate).
'''
import mimetypes
from typing import Any

import requests as req

from core.logger_config import custom_logger as logger
from core.exceptions import ServiceUnavailableError
from core.environment import load_and_validate_env_vars
from core.utils import API_URL
from schemas.files import FilesError


# ---------------------------------------------------------------------------
# FILES: the standard addition for a service that loads files
# ---------------------------------------------------------------------------
#
# The boilerplate block for file loads, the one part of INGEST that depended
# on nobody. It talks to FILES and to nothing else: no other service's
# tables, buckets or code. The client uploads the file to S3 through FILES
# first, and the business endpoint receives only its NAME.
#
# The rule it exists to keep (`CLAUDE.md` §9): **FILES is who touches the
# bucket.** A service never holds its own `boto3.client('s3')`.
#
# The caller's token is forwarded on every call so FILES authorizes the real
# user and not the service. What the rows mean —the validator— belongs to the
# service, never to this block.

# A file upload is not a JSON notification, so it gets its own budget — and
# that budget is a decision, not a number the code picks: it lives in the
# `.env` like every other one.
FILES_ENV_VARS = load_and_validate_env_vars(
    env_vars = {
        'FILES_TIMEOUT_SECONDS': int
    },
    optional_env_vars = {
        'BUCKET_NAME': str,
        'BUCKET_PATH': str
    }
)
BUCKET_NAME = FILES_ENV_VARS.get('BUCKET_NAME') or ''
DEFAULT_BUCKET_PATH = (FILES_ENV_VARS.get('BUCKET_PATH') or '').strip('/')
FILES_TIMEOUT_SECONDS = FILES_ENV_VARS['FILES_TIMEOUT_SECONDS']


def _guess_content_type(file_key: str) -> str:
    '''
        The MIME type of an object, from its name.

        Args:
            file_key (str): Object key or filename.

        Returns:
            str: A type FILES accepts, or the generic one.
    '''
    guessed, _ = mimetypes.guess_type(file_key)
    return guessed or 'application/octet-stream'


def _require_files_service() -> None:
    '''
        Refuses early when the service was not configured to reach FILES.

        Raises:
            ServiceUnavailableError: API_URL or BUCKET_NAME missing.
    '''
    if not API_URL or not BUCKET_NAME:
        error_msg = 'API_URL or BUCKET_NAME are not set.'
        logger.error(error_msg)
        raise ServiceUnavailableError(detail = FilesError.NOT_CONFIGURED.value)


def _handle_files_service(
    action: str,
    auth_token: str,
    **kwargs: Any
) -> Any:
    '''
        Every conversation with FILES goes through here.

        Actions and what each one expects:
            - read:   file_key, delimiter   -> the parsed rows
            - create: file_key, data        -> the stored object key; the bytes
                                               go to S3 through a URL FILES signs
            - delete: file_key              -> None
            - download: file_key            -> a short-lived URL of the object

        Args:
            action (str): One of read, create, delete, download.
            auth_token (str): The caller's Authorization header, as received.
            **kwargs (Any): The arguments of the action.

        Returns:
            Any: What the action yields.

        Raises:
            ServiceUnavailableError: FILES unreachable, refusing, or the
                action is unknown.
    '''
    _require_files_service()
    headers = {'Authorization': auth_token}
    file_key = kwargs.get('file_key', '')

    try:
        if action == 'read':
            response = req.get(
                f'{API_URL}/v1/s3/read/{BUCKET_NAME}/{file_key}',
                headers = headers, timeout = FILES_TIMEOUT_SECONDS,
                params = {'delimiter': kwargs.get('delimiter') or ','}
            )
        elif action == 'create':
            # Through a signed URL and not in the request body: a stored sales
            # dataset is larger than the 6 MB a Lambda takes in.
            folder, _, name = file_key.rpartition('/')
            response = req.post(
                f'{API_URL}/v1/s3/upload-presigned',
                headers = headers, timeout = FILES_TIMEOUT_SECONDS,
                json = {'bucket_name': BUCKET_NAME,
                        'file_path': folder or DEFAULT_BUCKET_PATH, 'file_name': name}
            )
        elif action == 'download':
            response = req.get(
                f'{API_URL}/v1/s3/download-url/{BUCKET_NAME}/{file_key}',
                headers = headers, timeout = FILES_TIMEOUT_SECONDS
            )
        elif action == 'delete':
            response = req.delete(
                f'{API_URL}/v1/s3/delete',
                headers = headers, timeout = FILES_TIMEOUT_SECONDS,
                json = {'bucket_name': BUCKET_NAME, 'file_path': '',
                        'file_name': file_key}
            )
        else:
            raise ValueError(f'Unsupported FILES action: {action}')
    except req.exceptions.RequestException as error:
        error_msg = f'Network error calling FILES to {action} {file_key}: {error}'
        logger.error(error_msg, exc_info = True)
        raise ServiceUnavailableError(detail = FilesError.UNREACHABLE.value) from error

    if not response.ok:
        error_msg = (f'FILES refused to {action} {file_key}: '
                     f'status={response.status_code} body={response.text[:300]}')
        logger.error(error_msg)
        raise ServiceUnavailableError(detail = FilesError.REJECTED.value)

    if action == 'read':
        return (response.json() or {}).get('data') or []
    if action == 'create':
        return _put_signed(response.json(), kwargs['data'], file_key)
    if action == 'download':
        return response.json()['url']
    return None


def _put_signed(
    signed: dict[str, Any],
    data: bytes,
    file_key: str
) -> str:
    '''
        Sends the bytes to the URL FILES signed, with the MIME type FILES
        signs for the extension.

        Args:
            signed (dict[str, Any]): FILES' answer: `presigned_url`, `file_key`.
            data (bytes): Content to store.
            file_key (str): The key, for its extension and the log.

        Returns:
            str: The stored object key, as FILES reports it.

        Raises:
            ServiceUnavailableError: The bucket did not take the bytes.
    '''
    try:
        req.put(signed['presigned_url'], data = data, timeout = FILES_TIMEOUT_SECONDS,
                headers = {'Content-Type': _guess_content_type(file_key)}).raise_for_status()
    except req.exceptions.RequestException as error:
        error_msg = f'Could not upload {file_key} through its signed URL: {error}'
        logger.error(error_msg)
        raise ServiceUnavailableError(detail = FilesError.UNREACHABLE.value) from error
    return signed.get('file_key') or file_key


def read_file_rows(
    file_key: str,
    auth_token: str,
    delimiter: str = ','
) -> list:
    '''
        The rows of a stored file, read through FILES.

        One file holds one contract, so what comes back is one flat table —
        which is exactly what FILES answers with.

        Args:
            file_key (str): Object key inside the bucket.
            auth_token (str): The caller's Authorization header.
            delimiter (str): Field separator, for a CSV.

        Returns:
            list: One dictionary per row.
    '''
    rows = _handle_files_service(
        'read', auth_token, file_key = file_key, delimiter = delimiter
    )
    message = f'Read {len(rows)} row(s) from {file_key} through FILES.'
    logger.info(message)
    return rows


def store_file(
    file_key: str,
    data: bytes,
    auth_token: str
) -> str:
    '''
        Stores bytes in the bucket through FILES; FILES decides the MIME
        type from the extension.

        Args:
            file_key (str): Destination object key.
            data (bytes): Content to store.
            auth_token (str): The caller's Authorization header.

        Returns:
            str: The stored object key, as FILES reports it.
    '''
    stored = _handle_files_service('create', auth_token, file_key = file_key, data = data)
    message = f'Stored {stored} through FILES.'
    logger.info(message)
    return stored


def delete_stored_file(
    file_key: str,
    auth_token: str
) -> None:
    '''
        Removes a consumed object from the bucket, through FILES.

        A staged upload is temporary: once its rows are in, leaving it behind
        turns the bucket into a graveyard nobody dares clean.

        Args:
            file_key (str): Object key to remove.
            auth_token (str): The caller's Authorization header.
    '''
    _handle_files_service('delete', auth_token, file_key = file_key)
    message = f'Deleted {file_key} through FILES.'
    logger.info(message)



def download_file_bytes(
    file_key: str,
    auth_token: str
) -> bytes:
    '''
        A stored file as it is, fetched through a short-lived URL FILES signs.

        For what cannot come back as rows: a file too large for the 6 MB a
        Lambda can answer, or one that must stay a file (a template). FILES
        still decides who may fetch what; the bytes go from the bucket to this
        service without crossing FILES.

        Args:
            file_key (str): Object key inside the bucket.
            auth_token (str): The caller's Authorization header.

        Returns:
            bytes: The object.

        Raises:
            ServiceUnavailableError: FILES refused, or the bucket did not answer.
    '''
    url = _handle_files_service('download', auth_token, file_key = file_key)
    try:
        response = req.get(url, timeout = FILES_TIMEOUT_SECONDS)
        response.raise_for_status()
    except req.exceptions.RequestException as error:
        error_msg = f'Could not fetch {file_key} through its download URL: {error}'
        logger.error(error_msg)
        raise ServiceUnavailableError(detail = FilesError.UNREACHABLE.value) from error
    message = f'Fetched {file_key} ({len(response.content)} bytes) through FILES.'
    logger.info(message)
    return response.content
