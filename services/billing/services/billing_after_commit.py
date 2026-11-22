'''
    Pharmacy billing: what leaves the service once an operation is saved.

    A message to SmartDecisions or FINANCE, a mail to the buyer: they go only
    for what was committed, never for an operation rolled back.
'''
from collections.abc import Callable

from sqlalchemy import event
from sqlalchemy.orm import Session

from core.logger_config import custom_logger as logger

# Where a session keeps what waits for its commit.
AFTER_COMMIT_KEY = 'billing_after_commit'


def after_commit(
    db: Session,
    action: Callable[[], None]
) -> None:
    '''
        Runs an action once the operation is committed; a rollback drops it.
        What leaves the service —a message to SmartDecisions, a mail to the
        buyer— goes only for what was saved.

        Args:
            db (Session): The session of the operation.
            action (Callable[[], None]): What to do after the commit; it gets
                no session, the operation's is finished by then.
    '''
    if AFTER_COMMIT_KEY not in db.info:
        db.info[AFTER_COMMIT_KEY] = []
        event.listen(db, 'after_commit', _run_after_commit)
        event.listen(db, 'after_rollback', _drop_after_commit)
    db.info[AFTER_COMMIT_KEY].append(action)


def _run_after_commit(db: Session) -> None:
    '''
        Runs what the session held, now that it is committed.

        Args:
            db (Session): The session just committed.
    '''
    actions, db.info[AFTER_COMMIT_KEY] = db.info.get(AFTER_COMMIT_KEY, []), []
    for action in actions:
        action()


def _drop_after_commit(db: Session) -> None:
    '''
        Forgets what the session held: the operation was rolled back.

        Args:
            db (Session): The session just rolled back.
    '''
    dropped = db.info.get(AFTER_COMMIT_KEY, [])
    if dropped:
        message = f'{len(dropped)} action(s) dropped with the rollback.'
        logger.info(message)
    db.info[AFTER_COMMIT_KEY] = []
