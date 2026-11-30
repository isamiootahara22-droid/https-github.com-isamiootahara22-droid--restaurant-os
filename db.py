from __future__ import annotations
import os
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from fastapi import Request

DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///./restaurant_os_dev.db')
connect_args = {'check_same_thread': False} if DATABASE_URL.startswith('sqlite') else {}
engine = create_engine(DATABASE_URL, future=True, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass


def _context_values(*, tenant_id=None, branch_id=None, user_id=None, is_admin=False,
                    login_email=None, auth_token_lookup=False):
    return {
        'app.tenant_id': '' if tenant_id is None else str(tenant_id),
        'app.branch_id': '' if branch_id is None else str(branch_id),
        'app.user_id': '' if user_id is None else str(user_id),
        'app.is_admin': 'true' if is_admin else 'false',
        'app.login_email': '' if login_email is None else login_email.strip().lower(),
        'app.auth_token_lookup': 'true' if auth_token_lookup else 'false',
    }


def _apply_context(connection, values):
    for key, value in values.items():
        connection.execute(text('SELECT set_config(:key, :value, true)'), {'key': key, 'value': value})


@event.listens_for(Session, 'after_begin')
def _restore_transaction_local_rls_context(session, transaction, connection):
    """Reapply identity after every commit/rollback starts a fresh transaction."""
    values = session.info.get('rls_context')
    if values and connection.dialect.name == 'postgresql':
        _apply_context(connection, values)


def set_rls_context(db, *, tenant_id=None, branch_id=None, user_id=None, is_admin=False,
                    login_email=None, auth_token_lookup=False):
    """Set transaction-local PostgreSQL identity and restore it on later transactions."""
    if db.get_bind().dialect.name != 'postgresql':
        return
    values = _context_values(tenant_id=tenant_id, branch_id=branch_id, user_id=user_id,
                             is_admin=is_admin, login_email=login_email,
                             auth_token_lookup=auth_token_lookup)
    db.info['rls_context'] = values
    if db.in_transaction():
        _apply_context(db.connection(), values)
    else:
        # Opening the transaction fires after_begin, which applies this context.
        db.connection()


def get_db(request: Request = None):
    db = SessionLocal()
    try:
        context = getattr(getattr(request, 'state', None), 'rls_context', None) if request is not None else None
        if context:
            set_rls_context(db, **context)
        yield db
    finally:
        db.close()
