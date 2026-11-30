"""First-party password and refresh-token authentication primitives."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, time, uuid
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import get_db, set_rls_context
from app.models.core import StaffUser, AuthRefreshToken, AuthRateLimitBucket, AuditEvent, MFARecoveryCode, Tenant, Branch, utcnow

router=APIRouter(prefix='/api/v1/auth',tags=['authentication'])
ROLES={'ADMIN','MANAGER','CASHIER','INVENTORY','KITCHEN','ACCOUNTANT'}

def _secret():
    value=os.getenv('AUTH_SECRET','')
    if len(value)<32: raise HTTPException(503,'AUTH_SECRET must be configured with at least 32 characters')
    return value.encode()
def _password_hash(password:str)->str:
    salt=secrets.token_bytes(16); rounds=310000
    dk=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,rounds)
    return f'pbkdf2_sha256${rounds}${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(dk).decode()}'
def _verify(password:str,stored:str)->bool:
    try:
        algo,rounds,salt,expected=stored.split('$'); actual=hashlib.pbkdf2_hmac('sha256',password.encode(),base64.urlsafe_b64decode(salt),int(rounds))
        return algo=='pbkdf2_sha256' and hmac.compare_digest(actual,base64.urlsafe_b64decode(expected))
    except Exception: return False
def _access(user:StaffUser)->str:
    now=int(time.time()); header={'alg':'HS256','typ':'JWT'}; claims={'iss':'restaurant-os','aud':'restaurant-os-api','sub':str(user.id),'tenant_id':user.tenant_id,'branch_id':user.branch_id,'role':user.role,'iat':now,'exp':now+900}
    enc=lambda x:base64.urlsafe_b64encode(json.dumps(x,separators=(',',':')).encode()).rstrip(b'=').decode()
    body=enc(header)+'.'+enc(claims); sig=base64.urlsafe_b64encode(hmac.new(_secret(),body.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
    return body+'.'+sig
def _refresh_identity(token: str) -> tuple[int, int]:
    parts = token.split('.', 2)
    if len(parts) != 3 or not parts[2]:
        raise ValueError('invalid refresh token format')
    tenant_id, user_id = int(parts[0]), int(parts[1])
    if tenant_id <= 0 or user_id <= 0:
        raise ValueError('invalid refresh token identity')
    return tenant_id, user_id

def _new_refresh(db:Session,user:StaffUser,request:Request|None=None,session_id:str|None=None)->str:
    token=f'{user.tenant_id}.{user.id}.'+secrets.token_urlsafe(48); now=utcnow(); ua=request.headers.get('user-agent','')[:300] if request else None
    db.add(AuthRefreshToken(user_id=user.id,token_hash=hashlib.sha256(token.encode()).hexdigest(),session_id=session_id or uuid.uuid4().hex,device_name=(ua[:120] if ua else 'Unknown device'),ip_address=(request.client.host if request and request.client else None),user_agent=ua,last_seen_at=now,expires_at=now+timedelta(days=14))); return token
def _fernet():
    try:
        from cryptography.fernet import Fernet
        key=base64.urlsafe_b64encode(hashlib.sha256(_secret()+b'|restaurant-os-mfa-v1').digest())
        return Fernet(key)
    except ImportError: raise HTTPException(503,'cryptography dependency is required for MFA')
def _encrypt_mfa(secret:str)->str: return _fernet().encrypt(secret.encode()).decode()
def _decrypt_mfa(value:str)->str: return _fernet().decrypt(value.encode()).decode()
def _totp_counter(secret:str,at:int|None=None)->int: return int((at if at is not None else int(time.time()))//30)
def _totp(secret:str,counter:int)->str:
    key=base64.b32decode(secret.upper()+('='*((8-len(secret)%8)%8)))
    digest=hmac.new(key,counter.to_bytes(8,'big'),hashlib.sha1).digest(); offset=digest[-1]&15
    number=(int.from_bytes(digest[offset:offset+4],'big')&0x7fffffff)%1000000
    return f'{number:06d}'
def _verify_totp(secret:str,code:str,now:int|None=None,last_counter:int=-1):
    if not code or not code.isdigit() or len(code)!=6: return None
    center=_totp_counter(secret,now)
    for counter in (center-1,center,center+1):
        if counter>last_counter and hmac.compare_digest(_totp(secret,counter),code): return counter
    return None
def _recovery_hash(code:str)->str: return hashlib.sha256(code.replace('-','').strip().upper().encode()).hexdigest()
def _user(u): return {'id':u.id,'tenant_id':u.tenant_id,'branch_id':u.branch_id,'email':u.email,'full_name':u.full_name,'role':u.role,'active':u.active}

def decode_access_token(token:str)->dict:
    try:
        head,body,sig=token.split('.')
        header=json.loads(base64.urlsafe_b64decode(head+'='*((4-len(head)%4)%4)))
        if header.get('alg')!='HS256' or header.get('typ')!='JWT': raise ValueError('algorithm')
        expected=base64.urlsafe_b64encode(hmac.new(_secret(),f'{head}.{body}'.encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
        if not hmac.compare_digest(expected,sig): raise ValueError('signature')
        claims=json.loads(base64.urlsafe_b64decode(body+'='*((4-len(body)%4)%4)))
        now=int(time.time())
        if not isinstance(claims.get('exp'),int) or claims['exp']<=now: raise ValueError('expired')
        if not isinstance(claims.get('iat'),int) or claims['iat']>now+60: raise ValueError('issued-at')
        if claims.get('iss')!='restaurant-os' or claims.get('aud')!='restaurant-os-api': raise ValueError('issuer')
        if not str(claims.get('sub','')).isdigit() or int(claims['sub'])<=0: raise ValueError('subject')
        if not isinstance(claims.get('tenant_id'),int) or claims['tenant_id']<=0: raise ValueError('tenant')
        branch=claims.get('branch_id')
        if branch is not None and (not isinstance(branch,int) or branch<=0): raise ValueError('branch')
        if claims.get('role') not in ROLES: raise ValueError('role')
        return claims
    except HTTPException: raise
    except Exception: raise HTTPException(401,'Access token is invalid or expired')
class BootstrapIn(BaseModel):
    @field_validator('email')
    @classmethod
    def valid_email(cls,v):
        if '@' not in v or len(v)>254: raise ValueError('Valid email required')
        return v
    tenant_id:int; branch_id:int|None=None; email:str; full_name:str=Field(min_length=2,max_length=160); password:str=Field(min_length=12,max_length=128)
class LoginIn(BaseModel): tenant_id:int; email:str; password:str; mfa_code:str|None=Field(default=None,min_length=6,max_length=32)
class RefreshIn(BaseModel): refresh_token:str=Field(min_length=30,max_length=256)

@router.post('/bootstrap',status_code=201)
def bootstrap(payload:BootstrapIn, request:Request, x_bootstrap_secret:str|None=Header(default=None), db:Session=Depends(get_db)):
    expected=os.getenv('BOOTSTRAP_SECRET','')
    if len(expected)<24 or not x_bootstrap_secret or not hmac.compare_digest(expected,x_bootstrap_secret): raise HTTPException(403,'Invalid bootstrap credential')
    set_rls_context(db, tenant_id=payload.tenant_id, login_email=payload.email, is_admin=True)
    if not db.get(Tenant,payload.tenant_id): raise HTTPException(404,'Tenant not found')
    if payload.branch_id and not db.scalar(select(Branch).where(Branch.id==payload.branch_id,Branch.tenant_id==payload.tenant_id)): raise HTTPException(404,'Branch not found in tenant')
    if db.scalar(select(StaffUser).where(StaffUser.tenant_id==payload.tenant_id,StaffUser.role=='ADMIN')): raise HTTPException(409,'Initial administrator has already been provisioned for this tenant')
    if db.scalar(select(StaffUser).where(StaffUser.tenant_id==payload.tenant_id,StaffUser.email==payload.email.lower())): raise HTTPException(409,'User already exists')
    u=StaffUser(tenant_id=payload.tenant_id,branch_id=payload.branch_id,email=payload.email.lower(),full_name=payload.full_name,password_hash=_password_hash(payload.password),role='ADMIN');db.add(u);db.commit();db.refresh(u)
    return {'user':_user(u),'message':'Initial administrator created'}

LOGIN_WINDOW_SECONDS=900
LOGIN_MAX_ATTEMPTS=5
LOGIN_BLOCK_SECONDS=900

def _audit_auth(db:Session,request:Request,tenant_id:int,email:str,outcome:str,status_code:int,user:StaffUser|None=None):
    db.add(AuditEvent(tenant_id=tenant_id,branch_id=user.branch_id if user else None,actor_user_id=user.id if user else None,actor_email=(user.email if user else email[:254]),actor_role=(user.role if user else 'UNKNOWN'),action='LOGIN',resource='/api/v1/auth/login',outcome=outcome,status_code=status_code,ip_address=request.client.host if request.client else None,user_agent=request.headers.get('user-agent','')[:300],request_id=request.headers.get('x-request-id') or secrets.token_hex(16)))

def _login_bucket_key(request:Request,tenant_id:int,email:str)->str:
    ip=request.client.host if request.client else 'unknown'
    material=f"{ip}|{tenant_id}|{email.strip().lower()}".encode()
    return hashlib.sha256(material).hexdigest()

def _check_login_limit(db:Session,key_hash:str,now:datetime):
    bucket=db.scalar(select(AuthRateLimitBucket).where(AuthRateLimitBucket.key_hash==key_hash).with_for_update())
    if not bucket: return None
    blocked=bucket.blocked_until
    if blocked and blocked.tzinfo is None: blocked=blocked.replace(tzinfo=timezone.utc)
    if blocked and blocked>now: return max(1,int((blocked-now).total_seconds()))
    started=bucket.window_started_at
    if started.tzinfo is None: started=started.replace(tzinfo=timezone.utc)
    if (now-started).total_seconds()>=LOGIN_WINDOW_SECONDS:
        bucket.window_started_at=now;bucket.attempts=0;bucket.blocked_until=None
    return None

def _record_login_failure(db:Session,key_hash:str,now:datetime):
    bucket=db.scalar(select(AuthRateLimitBucket).where(AuthRateLimitBucket.key_hash==key_hash).with_for_update())
    if not bucket:
        bucket=AuthRateLimitBucket(key_hash=key_hash,window_started_at=now,attempts=0);db.add(bucket)
    started=bucket.window_started_at
    if started.tzinfo is None: started=started.replace(tzinfo=timezone.utc)
    if (now-started).total_seconds()>=LOGIN_WINDOW_SECONDS:
        bucket.window_started_at=now;bucket.attempts=0;bucket.blocked_until=None
    bucket.attempts+=1;bucket.updated_at=now
    if bucket.attempts>=LOGIN_MAX_ATTEMPTS: bucket.blocked_until=now+timedelta(seconds=LOGIN_BLOCK_SECONDS)

@router.post('/login')
def login(payload:LoginIn,request:Request,response:Response,db:Session=Depends(get_db)):
    email=payload.email.strip().lower(); set_rls_context(db, tenant_id=payload.tenant_id, login_email=email); now=utcnow(); key_hash=_login_bucket_key(request,payload.tenant_id,email)
    retry=_check_login_limit(db,key_hash,now)
    if retry:
        response.headers['Retry-After']=str(retry)
        tenant=db.get(Tenant,payload.tenant_id)
        if tenant: _audit_auth(db,request,payload.tenant_id,email,'RATE_LIMITED',429)
        db.commit()
        raise HTTPException(429,'Too many login attempts. Try again later.',headers={'Retry-After':str(retry)})
    u=db.scalar(select(StaffUser).where(StaffUser.tenant_id==payload.tenant_id,StaffUser.email==email))
    if not u or not _verify(payload.password,u.password_hash) or not u.active:
        _record_login_failure(db,key_hash,now)
        if db.get(Tenant,payload.tenant_id): _audit_auth(db,request,payload.tenant_id,email,'FAILURE',401)
        db.commit()
        raise HTTPException(401,'Invalid email or password')
    bucket=db.scalar(select(AuthRateLimitBucket).where(AuthRateLimitBucket.key_hash==key_hash).with_for_update())
    if bucket:
        bucket.attempts=0;bucket.blocked_until=None;bucket.window_started_at=now;bucket.updated_at=now
    if u.mfa_enabled:
        supplied=(payload.mfa_code or '').strip()
        counter=None
        if u.mfa_secret_enc and len(supplied)==6:
            counter=_verify_totp(_decrypt_mfa(u.mfa_secret_enc),supplied,last_counter=u.mfa_last_counter or -1)
        if counter is not None:
            u.mfa_last_counter=counter
        else:
            recovery=db.scalar(select(MFARecoveryCode).where(MFARecoveryCode.user_id==u.id,MFARecoveryCode.code_hash==_recovery_hash(supplied),MFARecoveryCode.used_at.is_(None))) if supplied else None
            if not recovery:
                _record_login_failure(db,key_hash,now)
                _audit_auth(db,request,payload.tenant_id,email,'MFA_FAILURE',401,u);db.commit()
                raise HTTPException(401,'Valid authenticator or unused recovery code required')
            recovery.used_at=now
        db.add(AuditEvent(tenant_id=u.tenant_id,branch_id=u.branch_id,actor_user_id=u.id,actor_email=u.email,actor_role=u.role,action='MFA',resource='/api/v1/auth/login',outcome='SUCCESS',status_code=200,ip_address=request.client.host if request.client else None,user_agent=request.headers.get('user-agent','')[:300],request_id=secrets.token_hex(16)))
    refresh=_new_refresh(db,u,request);_audit_auth(db,request,payload.tenant_id,email,'SUCCESS',200,u);db.commit()
    return {'access_token':_access(u),'token_type':'bearer','expires_in':900,'refresh_token':refresh,'user':_user(u)}

@router.post('/refresh')
def refresh_session(payload:RefreshIn,request:Request,db:Session=Depends(get_db)):
    try:
        token_tenant, token_user = _refresh_identity(payload.refresh_token)
    except (ValueError, IndexError):
        raise HTTPException(401, 'Refresh token is invalid or expired')
    set_rls_context(db, tenant_id=token_tenant, user_id=token_user)
    digest=hashlib.sha256(payload.refresh_token.encode()).hexdigest(); record=db.scalar(select(AuthRefreshToken).where(AuthRefreshToken.token_hash==digest).with_for_update())
    now=utcnow()
    expires=record.expires_at if record else now
    if expires.tzinfo is None: expires=expires.replace(tzinfo=timezone.utc)
    if not record or record.revoked_at or expires<=now: raise HTTPException(401,'Refresh token is invalid or expired')
    u=db.get(StaffUser,record.user_id)
    if not u or not u.active: raise HTTPException(401,'User is inactive')
    record.revoked_at=now; record.last_seen_at=now; new_refresh=_new_refresh(db,u,request,record.session_id);db.commit()
    return {'access_token':_access(u),'token_type':'bearer','expires_in':900,'refresh_token':new_refresh,'user':_user(u)}

@router.post('/logout',status_code=204)
def logout(payload:RefreshIn,db:Session=Depends(get_db)):
    try:
        token_tenant, token_user = _refresh_identity(payload.refresh_token)
    except (ValueError, IndexError):
        return None
    set_rls_context(db, tenant_id=token_tenant, user_id=token_user)
    digest=hashlib.sha256(payload.refresh_token.encode()).hexdigest(); record=db.scalar(select(AuthRefreshToken).where(AuthRefreshToken.token_hash==digest))
    if record and not record.revoked_at: record.revoked_at=utcnow();db.commit()
    return None

def _session_claims(authorization:str|None):
    if not authorization or not authorization.lower().startswith('bearer '): raise HTTPException(401,'Bearer token required')
    return decode_access_token(authorization.split(' ',1)[1])

@router.get('/sessions')
def list_sessions(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=_session_claims(authorization); user_id=int(claims['sub']); now=utcnow()
    rows=db.scalars(select(AuthRefreshToken).where(AuthRefreshToken.user_id==user_id).order_by(AuthRefreshToken.created_at.desc())).all()
    grouped={}
    for row in rows:
        item=grouped.get(row.session_id)
        if item is None:
            exp=row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
            item={'session_id':row.session_id,'device':row.device_name or 'Unknown device','ip_address':row.ip_address,'user_agent':row.user_agent,'created_at':row.created_at.isoformat(),'last_seen_at':row.last_seen_at.isoformat() if row.last_seen_at else None,'active':False}
            grouped[row.session_id]=item
        revoked=row.revoked_at is not None; exp=row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
        if not revoked and exp>now: item['active']=True
    return list(grouped.values())

@router.delete('/sessions/{session_id}',status_code=204)
def revoke_session(session_id:str,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=_session_claims(authorization); rows=db.scalars(select(AuthRefreshToken).where(AuthRefreshToken.user_id==int(claims['sub']),AuthRefreshToken.session_id==session_id,AuthRefreshToken.revoked_at.is_(None))).all()
    if not rows: raise HTTPException(404,'Active session not found')
    now=utcnow()
    for row in rows: row.revoked_at=now
    db.add(AuditEvent(tenant_id=int(claims['tenant_id']),branch_id=claims.get('branch_id'),actor_user_id=int(claims['sub']),actor_email='',actor_role=claims.get('role','UNKNOWN'),action='REVOKE',resource='/api/v1/auth/sessions',outcome='SUCCESS',status_code=204,ip_address=None,user_agent=None,request_id=uuid.uuid4().hex))
    db.commit();return None

@router.delete('/sessions',status_code=204)
def revoke_all_sessions(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=_session_claims(authorization); rows=db.scalars(select(AuthRefreshToken).where(AuthRefreshToken.user_id==int(claims['sub']),AuthRefreshToken.revoked_at.is_(None))).all(); now=utcnow()
    for row in rows: row.revoked_at=now
    db.add(AuditEvent(tenant_id=int(claims['tenant_id']),branch_id=claims.get('branch_id'),actor_user_id=int(claims['sub']),actor_email='',actor_role=claims.get('role','UNKNOWN'),action='REVOKE',resource='/api/v1/auth/sessions',outcome='SUCCESS',status_code=204,ip_address=None,user_agent=None,request_id=uuid.uuid4().hex))
    db.commit();return None

class MFACodeIn(BaseModel): code:str=Field(min_length=6,max_length=32)

@router.post('/mfa/setup')
def mfa_setup(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=_session_claims(authorization); user=db.get(StaffUser,int(claims['sub']))
    if not user or not user.active: raise HTTPException(401,'User is inactive')
    if user.mfa_enabled: raise HTTPException(409,'MFA is already enabled')
    secret=base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')
    user.mfa_secret_enc=_encrypt_mfa(secret); db.commit()
    label=f'{user.email} (Restaurant OS)'
    uri=f'otpauth://totp/{__import__("urllib.parse",fromlist=["quote"]).quote(label)}?secret={secret}&issuer=Restaurant%20OS&algorithm=SHA1&digits=6&period=30'
    return {'secret':secret,'otpauth_uri':uri,'message':'Add this account to an authenticator app, then confirm with its current 6-digit code.'}

@router.post('/mfa/confirm')
def mfa_confirm(payload:MFACodeIn,authorization:str|None=Header(default=None),request:Request=None,db:Session=Depends(get_db)):
    claims=_session_claims(authorization); user=db.get(StaffUser,int(claims['sub']))
    if not user or not user.mfa_secret_enc: raise HTTPException(409,'Start MFA setup first')
    if user.mfa_enabled: raise HTTPException(409,'MFA is already enabled')
    counter=_verify_totp(_decrypt_mfa(user.mfa_secret_enc),payload.code)
    if counter is None: raise HTTPException(400,'Invalid or expired authenticator code')
    user.mfa_enabled=True; user.mfa_last_counter=counter
    codes=[]
    for _ in range(10):
        raw=secrets.token_hex(5).upper(); pretty=f'{raw[:5]}-{raw[5:]}'
        codes.append(pretty); db.add(MFARecoveryCode(user_id=user.id,code_hash=_recovery_hash(pretty)))
    db.add(AuditEvent(tenant_id=user.tenant_id,branch_id=user.branch_id,actor_user_id=user.id,actor_email=user.email,actor_role=user.role,action='MFA',resource='/api/v1/auth/mfa/confirm',outcome='SUCCESS',status_code=200,ip_address=request.client.host if request and request.client else None,user_agent=request.headers.get('user-agent','')[:300] if request else None,request_id=secrets.token_hex(16)))
    db.commit()
    return {'enabled':True,'recovery_codes':codes,'warning':'Save these codes now. They are shown only once.'}

@router.get('/mfa/status')
def mfa_status(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=_session_claims(authorization); user=db.get(StaffUser,int(claims['sub']))
    if not user: raise HTTPException(401,'User not found')
    remaining=db.scalar(select(__import__('sqlalchemy').func.count(MFARecoveryCode.id)).where(MFARecoveryCode.user_id==user.id,MFARecoveryCode.used_at.is_(None))) or 0
    return {'enabled':bool(user.mfa_enabled),'unused_recovery_codes':remaining}

@router.post('/mfa/disable')
def mfa_disable(payload:MFACodeIn,authorization:str|None=Header(default=None),request:Request=None,db:Session=Depends(get_db)):
    claims=_session_claims(authorization); user=db.get(StaffUser,int(claims['sub']))
    if not user or not user.mfa_enabled or not user.mfa_secret_enc: raise HTTPException(409,'MFA is not enabled')
    counter=_verify_totp(_decrypt_mfa(user.mfa_secret_enc),payload.code,last_counter=user.mfa_last_counter or -1)
    if counter is None: raise HTTPException(401,'Fresh authenticator code required')
    user.mfa_enabled=False;user.mfa_secret_enc=None;user.mfa_last_counter=-1
    db.query(MFARecoveryCode).filter(MFARecoveryCode.user_id==user.id).delete(synchronize_session=False)
    db.add(AuditEvent(tenant_id=user.tenant_id,branch_id=user.branch_id,actor_user_id=user.id,actor_email=user.email,actor_role=user.role,action='MFA',resource='/api/v1/auth/mfa/disable',outcome='SUCCESS',status_code=200,request_id=secrets.token_hex(16)))
    db.commit();return {'enabled':False}

@router.get('/verify')
def verify_access(authorization:str|None=Header(default=None)):
    if not authorization or not authorization.lower().startswith('bearer '): raise HTTPException(401,'Bearer token required')
    return {'valid':True,'claims':decode_access_token(authorization.split(' ',1)[1])}

@router.get('/me')
def me(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    if not authorization or not authorization.lower().startswith('bearer '): raise HTTPException(401,'Bearer token required')
    claims=decode_access_token(authorization.split(' ',1)[1])
    user=db.get(StaffUser,int(claims['sub']))
    if not user or not user.active or user.tenant_id!=claims['tenant_id']:
        raise HTTPException(401,'User session is no longer valid')
    return {'user':_user(user),'permissions':ROLE_PERMISSIONS.get(user.role,[])}

ROLE_PERMISSIONS={
 'ADMIN':['*'],
 'MANAGER':['pos:read','pos:write','cash:read','cash:write','inventory:read','inventory:write','purchasing:read','purchasing:write','reports:read','staff:read'],
 'CASHIER':['pos:read','pos:write','cash:read','cash:write'],
 'INVENTORY':['inventory:read','inventory:write','purchasing:read','purchasing:write'],
 'KITCHEN':['pos:read','kitchen:read','kitchen:write'],
 'ACCOUNTANT':['cash:read','reports:read','purchasing:read','audit:read'],
}

class StaffCreateIn(BaseModel):
    branch_id:int|None=None
    email:str
    full_name:str=Field(min_length=2,max_length=160)
    password:str=Field(min_length=12,max_length=128)
    role:str

@router.get('/staff')
def list_staff(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=decode_access_token(authorization.split(' ',1)[1])
    q=select(StaffUser).where(StaffUser.tenant_id==claims['tenant_id']).order_by(StaffUser.id)
    if claims.get('branch_id') is not None and claims.get('role')!='ADMIN': q=q.where(StaffUser.branch_id==claims['branch_id'])
    return [_user(u) for u in db.scalars(q).all()]

@router.post('/staff',status_code=201)
def create_staff(payload:StaffCreateIn,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=decode_access_token(authorization.split(' ',1)[1])
    if payload.role not in ROLES or payload.role=='ADMIN': raise HTTPException(400,'Role is not assignable through staff management')
    if payload.branch_id is not None and not db.scalar(select(Branch).where(Branch.id==payload.branch_id,Branch.tenant_id==claims['tenant_id'])): raise HTTPException(404,'Branch not found in tenant')
    if claims.get('branch_id') is not None and payload.branch_id!=claims['branch_id']: raise HTTPException(403,'Cannot create staff outside your branch')
    email=payload.email.strip().lower()
    if db.scalar(select(StaffUser).where(StaffUser.tenant_id==claims['tenant_id'],StaffUser.email==email)): raise HTTPException(409,'User already exists')
    user=StaffUser(tenant_id=claims['tenant_id'],branch_id=payload.branch_id,email=email,full_name=payload.full_name,password_hash=_password_hash(payload.password),role=payload.role)
    db.add(user);db.commit();db.refresh(user);return _user(user)

@router.patch('/staff/{user_id}')
def update_staff(user_id:int,active:bool|None=None,role:str|None=None,branch_id:int|None=None,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    claims=decode_access_token(authorization.split(' ',1)[1])
    user=db.scalar(select(StaffUser).where(StaffUser.id==user_id,StaffUser.tenant_id==claims['tenant_id']))
    if not user: raise HTTPException(404,'Staff user not found')
    if claims.get('branch_id') is not None and user.branch_id!=claims['branch_id']: raise HTTPException(403,'Cannot manage staff outside your branch')
    if role is not None:
        if role not in ROLES or role=='ADMIN': raise HTTPException(400,'Role is not assignable through staff management')
        user.role=role
    if branch_id is not None:
        if not db.scalar(select(Branch).where(Branch.id==branch_id,Branch.tenant_id==claims['tenant_id'])): raise HTTPException(404,'Branch not found in tenant')
        if claims.get('branch_id') is not None and branch_id!=claims['branch_id']: raise HTTPException(403,'Cannot move staff outside your branch')
        user.branch_id=branch_id
    if active is not None: user.active=active
    db.commit();db.refresh(user);return _user(user)
