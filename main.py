from decimal import Decimal, InvalidOperation
from datetime import date, datetime, timezone
import hashlib, json
from fastapi import FastAPI, Depends, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
import os
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from starlette.responses import JSONResponse
from app.db import SessionLocal, set_rls_context
from app.models.core import StaffUser, Order, CashierShift, PurchaseOrder, AuditEvent
from app.db import get_db
from app.models.core import Tenant, Branch, Category, Product, Order, OrderItem, Payment, Warehouse, Ingredient, Recipe, RecipeIngredient, RecipeVersion, RecipeVersionIngredient, UnitConversion, StockBalance, StockLedger, Supplier, PurchaseOrder, PurchaseOrderLine, GoodsReceipt, GoodsReceiptLine, IdempotencyRecord, CashierShift, CashMovement, PaymentReversal, SupplierReturn, SupplierReturnLine, SupplierCreditNote, SupplierPayableEntry, SupplierInvoice, SupplierPayment, SupplierAPAllocation, SupplierStatement, SupplierStatementLine, FinancialAuditEvent, SupplierDataSubmission, SupplierContact, SupplierDocument, InventoryOperation, InterBranchTransfer, KitchenTicket, KitchenTicketItem, StaffUser, utcnow
from app.schemas import TenantIn, BranchIn, CategoryIn, ProductIn, OrderIn, PaymentIn, WarehouseIn, IngredientIn, RecipeIn, OpeningStockIn, SupplierIn, PurchaseOrderIn, GoodsReceiptIn, SupplierReturnIn, ShiftOpenIn, CashMovementIn, ShiftCloseIn, RecipeVersionIn, RecipePublishIn, UnitConversionIn
from app.auth import router as auth_router, decode_access_token, ROLE_PERMISSIONS
app=FastAPI(title='Restaurant OS API',version='5.5.2-dev',description='Modular monolith foundation for restaurant operations')

app.include_router(auth_router)
_allowed_origins=[x.strip() for x in os.getenv('CORS_ORIGINS','http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:5173,http://localhost:5173').split(',') if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=_allowed_origins,allow_credentials=False,allow_methods=['GET','POST','PATCH','PUT','DELETE','OPTIONS'],allow_headers=['Authorization','Content-Type','X-Bootstrap-Secret','X-Provisioning-Secret','Idempotency-Key'])

# Fail-closed API authorization. Set AUTH_ENFORCE=false only for isolated local legacy tests.
_PUBLIC_PATHS={'/health','/api/v1/auth/bootstrap','/api/v1/auth/login','/api/v1/auth/refresh','/api/v1/auth/logout','/api/v1/auth/verify'}
_PATH_PERMISSION=[
 ('/api/v1/orders','pos'),('/api/v1/kitchen','pos'),('/api/v1/transactions','pos'),('/api/v1/cash','cash'),('/api/v1/categories','pos'),('/api/v1/products','pos'),
 ('/api/v1/warehouses','inventory'),('/api/v1/ingredients','inventory'),('/api/v1/recipes','inventory'),('/api/v1/unit-conversions','inventory'),
 ('/api/v1/inventory','inventory'),('/api/v1/suppliers','purchasing'),('/api/v1/supplier-data-submissions','purchasing'),('/api/v1/supplier-documents','purchasing'),('/api/v1/supplier-completion-queue','purchasing'),('/api/v1/purchase-orders','purchasing'),
 ('/api/v1/goods-receipts','purchasing'),('/api/v1/supplier-credit-notes','purchasing'),('/api/v1/supplier-payables','purchasing'),('/api/v1/supplier-invoices','purchasing'),('/api/v1/supplier-payments','purchasing'),('/api/v1/supplier-ap','purchasing'),('/api/v1/supplier-statements','purchasing'),('/api/v1/reports','reports'),('/api/v1/audit-events','audit'),('/api/v1/financial-audit-events','audit'),('/api/v1/auth/staff','staff')
]
@app.middleware('http')
async def enforce_auth_and_tenant_scope(request:Request,call_next):
    if os.getenv('AUTH_ENFORCE','true').lower() not in {'1','true','yes'} or request.method=='OPTIONS':
        return await call_next(request)
    if request.url.path=='/api/v1/tenants' and request.method=='POST':
        provision=os.getenv('TENANT_PROVISIONING_SECRET','')
        supplied=request.headers.get('x-provisioning-secret','')
        if len(provision)<32 or not supplied or not __import__('hmac').compare_digest(provision,supplied):
            return JSONResponse({'detail':'Valid tenant provisioning credential required'},status_code=403)
        return await call_next(request)
    if request.url.path in _PUBLIC_PATHS:
        return await call_next(request)
    if not request.url.path.startswith('/api/v1/'):
        return await call_next(request)
    header=request.headers.get('authorization','')
    if not header.lower().startswith('bearer '): return JSONResponse({'detail':'Bearer token required'},status_code=401)
    try:
        claims=decode_access_token(header.split(' ',1)[1])
        user_id=int(claims['sub']); tenant_id=int(claims['tenant_id'])
        with SessionLocal() as auth_db:
            # Identity comes from a signed token; RLS narrows the self lookup to that tenant/user.
            set_rls_context(auth_db, tenant_id=tenant_id, user_id=user_id)
            user=auth_db.get(StaffUser,user_id)
            if not user or not user.active or user.tenant_id!=tenant_id:
                return JSONResponse({'detail':'User session is no longer valid'},status_code=401)
            # Role permissions are checked server-side; client-side navigation is never trusted.
            permission=None
            for prefix,area in _PATH_PERMISSION:
                if request.url.path.startswith(prefix): permission=area; break
            if user.role!='ADMIN' and permission is None and request.url.path!='/api/v1/auth/me' and not (request.url.path.startswith('/api/v1/auth/sessions') or request.url.path.startswith('/api/v1/auth/mfa')):
                return JSONResponse({'detail':'No role policy is defined for this endpoint'},status_code=403)
            if permission:
                action='read' if request.method=='GET' else 'write'
                if user.role!='ADMIN' and f'{permission}:{action}' not in ROLE_PERMISSIONS.get(user.role,[]):
                    return JSONResponse({'detail':'Insufficient role permission'},status_code=403)
            raw=await request.body()
            request._receive=lambda: _receive_body(raw)
            data={}
            if raw:
                try: data=json.loads(raw)
                except Exception: data={}
            requested_tenant=request.query_params.get('tenant_id',data.get('tenant_id') if isinstance(data,dict) else None)
            requested_branch=request.query_params.get('branch_id',data.get('branch_id') if isinstance(data,dict) else None)
            if requested_tenant is not None and int(requested_tenant)!=tenant_id:
                return JSONResponse({'detail':'Tenant scope violation'},status_code=403)
            if user.branch_id is not None and requested_branch is not None and int(requested_branch)!=user.branch_id:
                return JSONResponse({'detail':'Branch scope violation'},status_code=403)
            if (request.url.path.startswith('/api/v1/audit-events') or request.url.path.startswith('/api/v1/financial-audit-events')) and user.branch_id is not None and requested_branch is None:
                return JSONResponse({'detail':'Branch-scoped users must filter audit events to their assigned branch'},status_code=403)
            # Validate path-addressed resources too; a valid token must not turn an IDOR into access.
            parts=[part for part in request.url.path.split('/') if part]
            target=None; model=None
            if len(parts)>=4 and parts[2]=='orders' and parts[3].isdigit(): model=Order; target=int(parts[3])
            elif len(parts)>=5 and parts[2]=='cash' and parts[3]=='shifts' and parts[4].isdigit(): model=CashierShift; target=int(parts[4])
            elif len(parts)>=4 and parts[2]=='purchase-orders' and parts[3].isdigit(): model=PurchaseOrder; target=int(parts[3])
            elif len(parts)>=5 and parts[2]=='inventory' and parts[3]=='operations' and parts[4].isdigit(): model=InventoryOperation; target=int(parts[4])
            elif len(parts)>=5 and parts[2]=='inventory' and parts[3]=='inter-branch-transfers' and parts[4].isdigit(): model=InterBranchTransfer; target=int(parts[4])
            if model is not None and target is not None:
                resource=auth_db.get(model,target)
                if not resource or resource.tenant_id!=tenant_id:
                    return JSONResponse({'detail':'Resource not found in tenant scope'},status_code=404)
                if user.branch_id is not None:
                    if isinstance(resource,InterBranchTransfer):
                        if user.branch_id not in (resource.source_branch_id,resource.destination_branch_id): return JSONResponse({'detail':'Transfer is outside your branch'},status_code=403)
                    elif resource.branch_id!=user.branch_id:
                        return JSONResponse({'detail':'Resource is outside your branch'},status_code=403)
            request.state.rls_context={'tenant_id':tenant_id,'branch_id':user.branch_id,'user_id':user.id,'is_admin':user.role=='ADMIN','login_email':None}
            request.state.audit_actor={'user_id':user.id,'tenant_id':tenant_id,'branch_id':user.branch_id,'email':user.email,'role':user.role}
            if user.branch_id is not None and request.url.path.startswith('/api/v1/auth/staff/'):
                # Target-user branch ownership is rechecked by the staff handler.
                pass
    except HTTPException as exc:
        return JSONResponse({'detail':exc.detail},status_code=exc.status_code)
    except (KeyError,ValueError,TypeError):
        return JSONResponse({'detail':'Invalid access token claims'},status_code=401)
    response=await call_next(request)
    actor=getattr(request.state,'audit_actor',None)
    if actor and request.method in {'POST','PUT','PATCH','DELETE'} and not request.url.path.startswith('/api/v1/auth/'):
        try:
            with SessionLocal() as audit_db:
                # Audit writes are protected by RLS too: establish the verified
                # request identity in this independent session before INSERT.
                set_rls_context(
                    audit_db,
                    tenant_id=actor['tenant_id'],
                    branch_id=actor['branch_id'],
                    user_id=actor['user_id'],
                    is_admin=actor['role'] == 'ADMIN',
                )
                audit_db.add(AuditEvent(tenant_id=actor['tenant_id'],branch_id=actor['branch_id'],actor_user_id=actor['user_id'],actor_email=actor['email'],actor_role=actor['role'],action=request.method,resource=request.url.path[:120],outcome='SUCCESS' if response.status_code<400 else 'FAILURE',status_code=response.status_code,ip_address=request.client.host if request.client else None,user_agent=request.headers.get('user-agent','')[:300],request_id=request.headers.get('x-request-id') or __import__('uuid').uuid4().hex))
                audit_db.commit()
        except Exception:
            # Audit persistence failures are surfaced in logs; business response is not rewritten.
            import logging; logging.getLogger('restaurant_os.audit').exception('Failed to persist audit event')
    return response

async def _receive_body(body:bytes):
    return {'type':'http.request','body':body,'more_body':False}

def _canonical_hash(payload) -> str:
    raw=json.dumps(payload.model_dump(mode='json'),sort_keys=True,separators=(',',':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()
def _idempotency_lookup(db:Session,tenant_id:int,operation:str,key:str,request_hash:str):
    record=db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.tenant_id==tenant_id,IdempotencyRecord.operation==operation,IdempotencyRecord.key==key))
    if record:
        if record.request_hash!=request_hash: raise HTTPException(409,'Idempotency key was already used with a different request payload')
        return record.response_json
    return None
def _idempotency_save(db:Session,tenant_id:int,operation:str,key:str,request_hash:str,response:dict):
    db.add(IdempotencyRecord(tenant_id=tenant_id,operation=operation,key=key,request_hash=request_hash,response_json=response))
@app.get('/health')
def health(): return {'status':'ok','service':'restaurant-os-api','version':app.version}
@app.post('/api/v1/tenants',status_code=201)
def create_tenant(payload:TenantIn,db:Session=Depends(get_db)):
    if db.scalar(select(Tenant).where(Tenant.slug==payload.slug)): raise HTTPException(409,'Tenant slug already exists')
    obj=Tenant(name=payload.name,slug=payload.slug);db.add(obj);db.commit();db.refresh(obj);return {'id':obj.id,'name':obj.name,'slug':obj.slug}
@app.post('/api/v1/branches',status_code=201)
def create_branch(payload:BranchIn,db:Session=Depends(get_db)):
    if not db.get(Tenant,payload.tenant_id): raise HTTPException(404,'Tenant not found')
    if db.scalar(select(Branch).where(Branch.tenant_id==payload.tenant_id,Branch.code==payload.code)): raise HTTPException(409,'Branch code exists')
    obj=Branch(**payload.model_dump());db.add(obj);db.commit();db.refresh(obj);return {'id':obj.id,'tenant_id':obj.tenant_id,'name':obj.name,'code':obj.code}
@app.post('/api/v1/categories',status_code=201)
def create_category(payload:CategoryIn,db:Session=Depends(get_db)):
    if not db.get(Tenant,payload.tenant_id): raise HTTPException(404,'Tenant not found')
    obj=Category(**payload.model_dump());db.add(obj);db.commit();db.refresh(obj);return {'id':obj.id,'tenant_id':obj.tenant_id,'name':obj.name}
@app.get('/api/v1/categories')
def list_categories(tenant_id:int,db:Session=Depends(get_db)):
    return [{'id':c.id,'name':c.name} for c in db.scalars(select(Category).where(Category.tenant_id==tenant_id,Category.active==True))]
@app.post('/api/v1/products',status_code=201)
def create_product(payload:ProductIn,db:Session=Depends(get_db)):
    if not db.get(Tenant,payload.tenant_id): raise HTTPException(404,'Tenant not found')
    if db.scalar(select(Product).where(Product.tenant_id==payload.tenant_id,Product.sku==payload.sku)): raise HTTPException(409,'SKU exists')
    if payload.category_id and not db.scalar(select(Category).where(Category.id==payload.category_id,Category.tenant_id==payload.tenant_id)): raise HTTPException(400,'Category tenant mismatch')
    obj=Product(**payload.model_dump());db.add(obj);db.commit();db.refresh(obj);return product_dict(obj)
def product_dict(p): return {'id':p.id,'tenant_id':p.tenant_id,'category_id':p.category_id,'name':p.name,'sku':p.sku,'price':str(p.price),'active':p.active}
@app.get('/api/v1/products')
def list_products(tenant_id:int,db:Session=Depends(get_db)):
    return [product_dict(p) for p in db.scalars(select(Product).where(Product.tenant_id==tenant_id,Product.active==True))]
@app.post('/api/v1/warehouses',status_code=201)
def create_warehouse(payload:WarehouseIn,db:Session=Depends(get_db)):
    branch=db.scalar(select(Branch).where(Branch.id==payload.branch_id,Branch.tenant_id==payload.tenant_id))
    if not branch: raise HTTPException(404,'Branch not found in tenant')
    if db.scalar(select(Warehouse).where(Warehouse.branch_id==payload.branch_id,Warehouse.code==payload.code)): raise HTTPException(409,'Warehouse code exists')
    obj=Warehouse(**payload.model_dump());db.add(obj);db.commit();db.refresh(obj)
    return {'id':obj.id,'tenant_id':obj.tenant_id,'branch_id':obj.branch_id,'name':obj.name,'code':obj.code}
@app.post('/api/v1/ingredients',status_code=201)
def create_ingredient(payload:IngredientIn,db:Session=Depends(get_db)):
    if not db.get(Tenant,payload.tenant_id): raise HTTPException(404,'Tenant not found')
    if db.scalar(select(Ingredient).where(Ingredient.tenant_id==payload.tenant_id,Ingredient.sku==payload.sku)): raise HTTPException(409,'Ingredient SKU exists')
    obj=Ingredient(**payload.model_dump());db.add(obj);db.commit();db.refresh(obj)
    return {'id':obj.id,'tenant_id':obj.tenant_id,'name':obj.name,'sku':obj.sku,'base_unit':obj.base_unit}
@app.get('/api/v1/ingredients')
def list_ingredients(tenant_id:int,db:Session=Depends(get_db)):
    return [{'id':x.id,'name':x.name,'sku':x.sku,'base_unit':x.base_unit} for x in db.scalars(select(Ingredient).where(Ingredient.tenant_id==tenant_id,Ingredient.active==True).order_by(Ingredient.name)).all()]
@app.get('/api/v1/recipes')
def list_recipes(tenant_id:int,request:Request,branch_id:int|None=None,db:Session=Depends(get_db)):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor.get('tenant_id') is not None and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Recipe not found in tenant')
    if actor.get('branch_id') is not None:
        if branch_id is not None and branch_id!=actor['branch_id']: raise HTTPException(403,'Recipe list is outside your branch')
        branch_id=actor['branch_id']
    q=select(Recipe).where(Recipe.tenant_id==tenant_id,Recipe.active==True)
    if branch_id is not None:q=q.where(Recipe.branch_id==branch_id)
    return [{'id':x.id,'branch_id':x.branch_id,'product_id':x.product_id,'name':x.name,'active':x.active} for x in db.scalars(q.order_by(Recipe.name)).all()]
@app.post('/api/v1/recipes',status_code=201)
def create_recipe(payload:RecipeIn,request:Request,db:Session=Depends(get_db)):
    _ap_actor(request)
    branch=db.scalar(select(Branch).where(Branch.id==payload.branch_id,Branch.tenant_id==payload.tenant_id))
    product=db.scalar(select(Product).where(Product.id==payload.product_id,Product.tenant_id==payload.tenant_id,Product.active==True))
    if not branch or not product: raise HTTPException(404,'Branch or product not found in tenant')
    _ap_scope(request,payload.tenant_id,payload.branch_id)
    if db.scalar(select(Recipe).where(Recipe.branch_id==payload.branch_id,Recipe.product_id==payload.product_id)): raise HTTPException(409,'Recipe already exists for product in branch')
    ingredient_ids=[x.ingredient_id for x in payload.ingredients]
    if len(ingredient_ids)!=len(set(ingredient_ids)): raise HTTPException(400,'Duplicate ingredient in recipe')
    valid=db.scalars(select(Ingredient).where(Ingredient.tenant_id==payload.tenant_id,Ingredient.active==True,Ingredient.id.in_(ingredient_ids))).all()
    if len(valid)!=len(set(ingredient_ids)): raise HTTPException(400,'Ingredient tenant mismatch or duplicate ingredient')
    by_id={x.id:x for x in valid}
    recipe=Recipe(tenant_id=payload.tenant_id,branch_id=payload.branch_id,product_id=payload.product_id,name=payload.name,ingredients=[RecipeIngredient(ingredient_id=x.ingredient_id,quantity=x.quantity) for x in payload.ingredients])
    db.add(recipe);db.flush()
    version=RecipeVersion(tenant_id=payload.tenant_id,branch_id=payload.branch_id,recipe_id=recipe.id,version_number=1,status='PUBLISHED',effective_from=utcnow(),published_at=utcnow())
    version.ingredients=[RecipeVersionIngredient(ingredient_id=x.ingredient_id,quantity=x.quantity,unit=by_id[x.ingredient_id].base_unit,quantity_base=x.quantity,base_unit=by_id[x.ingredient_id].base_unit) for x in payload.ingredients]
    db.add(version);db.commit();db.refresh(recipe)
    return {'id':recipe.id,'product_id':recipe.product_id,'branch_id':recipe.branch_id,'name':recipe.name,'active':recipe.active,'current_version':1,'ingredients':[{'ingredient_id':i.ingredient_id,'quantity':str(i.quantity)} for i in recipe.ingredients]}

def _recipe_version_dict(version:RecipeVersion):
    return {'id':version.id,'recipe_id':version.recipe_id,'version_number':version.version_number,'status':version.status,'effective_from':version.effective_from.isoformat(),'published_at':version.published_at.isoformat() if version.published_at else None,'ingredients':[{'ingredient_id':x.ingredient_id,'quantity':str(x.quantity),'unit':x.unit,'quantity_base':str(x.quantity_base),'base_unit':x.base_unit} for x in version.ingredients]}

def _to_ingredient_base(db:Session,tenant_id:int,ingredient:Ingredient,quantity:Decimal,unit:str)->Decimal:
    if unit==ingredient.base_unit: return quantity
    direct=db.scalar(select(UnitConversion).where(UnitConversion.tenant_id==tenant_id,UnitConversion.ingredient_id==ingredient.id,UnitConversion.from_unit==unit,UnitConversion.to_unit==ingredient.base_unit))
    if direct: return quantity*Decimal(direct.factor)
    reverse=db.scalar(select(UnitConversion).where(UnitConversion.tenant_id==tenant_id,UnitConversion.ingredient_id==ingredient.id,UnitConversion.from_unit==ingredient.base_unit,UnitConversion.to_unit==unit))
    if reverse: return quantity/Decimal(reverse.factor)
    raise HTTPException(400,f'No verified conversion for ingredient {ingredient.id}: {unit} to {ingredient.base_unit}')

@app.post('/api/v1/unit-conversions',status_code=201)
def create_unit_conversion(payload:UnitConversionIn,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request)
    ingredient=db.scalar(select(Ingredient).where(Ingredient.id==payload.ingredient_id,Ingredient.tenant_id==payload.tenant_id,Ingredient.active==True))
    if not ingredient: raise HTTPException(404,'Ingredient not found in tenant')
    if payload.from_unit==payload.to_unit: raise HTTPException(400,'Source and target units must differ')
    _ap_scope(request,payload.tenant_id,actor.get('branch_id') or 0) if actor.get('branch_id') is not None else None
    existing=db.scalar(select(UnitConversion).where(UnitConversion.tenant_id==payload.tenant_id,UnitConversion.ingredient_id==payload.ingredient_id,UnitConversion.from_unit==payload.from_unit,UnitConversion.to_unit==payload.to_unit))
    if existing: raise HTTPException(409,'This ingredient unit conversion already exists; conversions are immutable')
    obj=UnitConversion(**payload.model_dump());db.add(obj);db.commit();db.refresh(obj)
    return {'id':obj.id,'ingredient_id':obj.ingredient_id,'from_unit':obj.from_unit,'to_unit':obj.to_unit,'factor':str(obj.factor)}

@app.get('/api/v1/unit-conversions')
def list_unit_conversions(tenant_id:int,ingredient_id:int|None=None,db:Session=Depends(get_db)):
    q=select(UnitConversion).where(UnitConversion.tenant_id==tenant_id)
    if ingredient_id is not None:q=q.where(UnitConversion.ingredient_id==ingredient_id)
    return [{'id':x.id,'ingredient_id':x.ingredient_id,'from_unit':x.from_unit,'to_unit':x.to_unit,'factor':str(x.factor)} for x in db.scalars(q.order_by(UnitConversion.id)).all()]

@app.post('/api/v1/recipes/{recipe_id}/versions',status_code=201)
def create_recipe_version(recipe_id:int,payload:RecipeVersionIn,request:Request,db:Session=Depends(get_db)):
    recipe=db.scalar(select(Recipe).where(Recipe.id==recipe_id,Recipe.tenant_id==payload.tenant_id,Recipe.active==True))
    if not recipe: raise HTTPException(404,'Recipe not found in tenant')
    _ap_scope(request,recipe.tenant_id,recipe.branch_id)
    ids=[x.ingredient_id for x in payload.ingredients]
    if len(ids)!=len(set(ids)): raise HTTPException(400,'Duplicate ingredient in recipe version')
    ingredients=db.scalars(select(Ingredient).where(Ingredient.tenant_id==recipe.tenant_id,Ingredient.active==True,Ingredient.id.in_(ids))).all()
    if len(ingredients)!=len(set(ids)): raise HTTPException(400,'Ingredient tenant mismatch or duplicate ingredient')
    by_id={x.id:x for x in ingredients}
    current=int(db.scalar(select(func.max(RecipeVersion.version_number)).where(RecipeVersion.recipe_id==recipe.id)) or 0)
    version=RecipeVersion(tenant_id=recipe.tenant_id,branch_id=recipe.branch_id,recipe_id=recipe.id,version_number=current+1,status='DRAFT',effective_from=utcnow())
    lines=[]
    for line in payload.ingredients:
        ingredient=by_id[line.ingredient_id]
        base=_to_ingredient_base(db,recipe.tenant_id,ingredient,line.quantity,line.unit)
        lines.append(RecipeVersionIngredient(ingredient_id=ingredient.id,quantity=line.quantity,unit=line.unit,quantity_base=base,base_unit=ingredient.base_unit))
    version.ingredients=lines;db.add(version);db.commit();db.refresh(version)
    return _recipe_version_dict(version)

@app.get('/api/v1/recipes/{recipe_id}/versions')
def list_recipe_versions(recipe_id:int,tenant_id:int,request:Request,db:Session=Depends(get_db)):
    recipe=db.scalar(select(Recipe).where(Recipe.id==recipe_id,Recipe.tenant_id==tenant_id))
    if not recipe: raise HTTPException(404,'Recipe not found in tenant')
    _ap_scope(request,recipe.tenant_id,recipe.branch_id)
    rows=db.scalars(select(RecipeVersion).where(RecipeVersion.recipe_id==recipe_id).order_by(RecipeVersion.version_number.desc())).all()
    return [_recipe_version_dict(x) for x in rows]

@app.post('/api/v1/recipes/{recipe_id}/versions/{version_id}/publish')
def publish_recipe_version(recipe_id:int,version_id:int,payload:RecipePublishIn,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request)
    recipe=db.scalar(select(Recipe).where(Recipe.id==recipe_id))
    version=db.scalar(select(RecipeVersion).where(RecipeVersion.id==version_id,RecipeVersion.recipe_id==recipe_id))
    if not recipe or not version: raise HTTPException(404,'Recipe version not found')
    _ap_scope(request,recipe.tenant_id,recipe.branch_id);_ap_actor(request)
    if version.status!='DRAFT': raise HTTPException(409,'Only a draft recipe version can be published')
    if not version.ingredients: raise HTTPException(400,'A recipe version must contain ingredients')
    now=utcnow()
    effective=payload.effective_from or now
    if effective.tzinfo is None: effective=effective.replace(tzinfo=timezone.utc)
    if payload.effective_from is not None and effective<now: raise HTTPException(400,'Recipe versions cannot be published retroactively')
    collision=db.scalar(select(RecipeVersion).where(RecipeVersion.recipe_id==recipe_id,RecipeVersion.status=='PUBLISHED',RecipeVersion.effective_from==effective))
    if collision: raise HTTPException(409,'Another published version has the same effective time')
    version.effective_from=effective;version.status='PUBLISHED';version.published_at=now;version.published_by_user_id=actor.get('user_id')
    db.commit();db.refresh(version)
    return _recipe_version_dict(version)

@app.post('/api/v1/inventory/opening-stock',status_code=201)
def opening_stock(payload:OpeningStockIn,db:Session=Depends(get_db)):
    warehouse=db.scalar(select(Warehouse).where(Warehouse.id==payload.warehouse_id,Warehouse.tenant_id==payload.tenant_id,Warehouse.branch_id==payload.branch_id,Warehouse.active==True))
    ingredient=db.scalar(select(Ingredient).where(Ingredient.id==payload.ingredient_id,Ingredient.tenant_id==payload.tenant_id,Ingredient.active==True))
    if not warehouse or not ingredient: raise HTTPException(404,'Warehouse or ingredient not found in tenant/branch')
    balance=db.scalar(select(StockBalance).where(StockBalance.warehouse_id==warehouse.id,StockBalance.ingredient_id==ingredient.id))
    if balance and balance.quantity!=0: raise HTTPException(409,'Opening stock can only be posted to an empty balance')
    if not balance:
        balance=StockBalance(tenant_id=payload.tenant_id,branch_id=payload.branch_id,warehouse_id=warehouse.id,ingredient_id=ingredient.id,quantity=0,average_cost=0);db.add(balance);db.flush()
    balance.quantity=payload.quantity;balance.average_cost=payload.unit_cost
    entry=StockLedger(tenant_id=payload.tenant_id,branch_id=payload.branch_id,warehouse_id=warehouse.id,ingredient_id=ingredient.id,movement_type='OPENING',quantity=payload.quantity,unit=ingredient.base_unit,unit_cost=payload.unit_cost,source_type='OPENING',source_id=f'opening-{balance.id}',source_line_id=str(ingredient.id))
    db.add(entry);db.commit();return {'ingredient_id':ingredient.id,'warehouse_id':warehouse.id,'quantity':str(balance.quantity),'average_cost':str(balance.average_cost),'ledger_id':entry.id}
@app.get('/api/v1/inventory/balances')
def inventory_balances(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    rows=db.scalars(select(StockBalance).where(StockBalance.tenant_id==tenant_id,StockBalance.branch_id==branch_id).order_by(StockBalance.id)).all()
    return [{'warehouse_id':r.warehouse_id,'ingredient_id':r.ingredient_id,'quantity':str(r.quantity),'average_cost':str(r.average_cost)} for r in rows]

@app.post('/api/v1/orders',status_code=201)
def create_order(payload:OrderIn,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not idempotency_key or len(idempotency_key)>128: raise HTTPException(400,'Idempotency-Key header is required (1-128 characters)')
    request_hash=_canonical_hash(payload)
    replay=_idempotency_lookup(db,payload.tenant_id,'CREATE_ORDER',idempotency_key,request_hash)
    if replay is not None: return replay
    branch=db.scalar(select(Branch).where(Branch.id==payload.branch_id,Branch.tenant_id==payload.tenant_id,Branch.active==True))
    if not branch: raise HTTPException(404,'Branch not found in tenant')
    if payload.discount>Decimal('0'): pass
    items=[]; subtotal=Decimal('0')
    for line in payload.items:
        product=db.scalar(select(Product).where(Product.id==line.product_id,Product.tenant_id==payload.tenant_id,Product.active==True))
        if not product: raise HTTPException(400,f'Invalid product {line.product_id}')
        amount=Decimal(product.price)*line.quantity;subtotal+=amount
        items.append(OrderItem(product_id=product.id,product_name_snapshot=product.name,quantity=line.quantity,unit_price=product.price,line_total=amount))
    if payload.discount>subtotal: raise HTTPException(400,'Discount exceeds subtotal')
    order=Order(tenant_id=payload.tenant_id,branch_id=payload.branch_id,order_number='TEMP',order_type=payload.order_type,subtotal=subtotal,discount=payload.discount,total=subtotal-payload.discount,items=items)
    db.add(order);db.flush()
    # Resolve immutable published recipe versions at order time and snapshot each line.
    required={}; item_snapshots=[]; selected_versions=[]
    order_time=utcnow()
    for line,item in zip(payload.items,items):
        recipe=db.scalar(select(Recipe).where(Recipe.tenant_id==payload.tenant_id,Recipe.branch_id==payload.branch_id,Recipe.product_id==line.product_id,Recipe.active==True))
        if not recipe:
            item_snapshots.append(None);selected_versions.append(None);continue
        version=db.scalar(select(RecipeVersion).where(RecipeVersion.recipe_id==recipe.id,RecipeVersion.status=='PUBLISHED',RecipeVersion.effective_from<=order_time).order_by(RecipeVersion.effective_from.desc(),RecipeVersion.version_number.desc()).limit(1))
        if version:
            components=[{'ingredient_id':ri.ingredient_id,'quantity_base':Decimal(ri.quantity_base),'base_unit':ri.base_unit} for ri in version.ingredients]
            snap_lines=[{'ingredient_id':ri.ingredient_id,'quantity_per_item':str(ri.quantity_base),'unit':ri.base_unit} for ri in version.ingredients]
            item.recipe_version_id=version.id
            item.recipe_snapshot={'recipe_id':recipe.id,'recipe_name':recipe.name,'version_number':version.version_number,'effective_from':version.effective_from.isoformat(),'ingredients':snap_lines}
            selected_versions.append(version.id)
        else:
            # Legacy fallback for a recipe predating version data; migration normally backfills these.
            components=[{'ingredient_id':ri.ingredient_id,'quantity_base':Decimal(ri.quantity),'base_unit':db.get(Ingredient,ri.ingredient_id).base_unit} for ri in recipe.ingredients]
            item.recipe_snapshot={'recipe_id':recipe.id,'recipe_name':recipe.name,'version_number':None,'legacy_fallback':True,'ingredients':[{'ingredient_id':x['ingredient_id'],'quantity_per_item':str(x['quantity_base']),'unit':x['base_unit']} for x in components]}
            selected_versions.append(None)
        for component in components:
            required[component['ingredient_id']]=required.get(component['ingredient_id'],Decimal('0'))+component['quantity_base']*line.quantity
        item_snapshots.append(components)
    if required:
        warehouse=db.scalar(select(Warehouse).where(Warehouse.tenant_id==payload.tenant_id,Warehouse.branch_id==payload.branch_id,Warehouse.active==True).order_by(Warehouse.id).limit(1))
        if not warehouse: raise HTTPException(409,'Recipe products require an active warehouse in this branch')
        locked=[]; unit_costs={}
        for ingredient_id,qty in sorted(required.items()):
            balance=db.scalar(select(StockBalance).where(StockBalance.tenant_id==payload.tenant_id,StockBalance.branch_id==payload.branch_id,StockBalance.warehouse_id==warehouse.id,StockBalance.ingredient_id==ingredient_id).with_for_update())
            if not balance or balance.quantity<qty: raise HTTPException(409,f'Insufficient stock for ingredient {ingredient_id}; required {qty}, available {balance.quantity if balance else 0}')
            locked.append((balance,qty));unit_costs[ingredient_id]=Decimal(balance.average_cost)
        # Cost snapshot is stored per order line, independent of future recipe or cost changes.
        for item,components in zip(items,item_snapshots):
            if components is not None and item.recipe_snapshot:
                item.recipe_snapshot['ingredients']=[{**entry,'unit_cost_snapshot':str(unit_costs.get(entry['ingredient_id'],Decimal('0')))} for entry in item.recipe_snapshot['ingredients']]
                item.recipe_snapshot['extended_cost_snapshot']=str(sum((c['quantity_base']*Decimal(item.quantity)*unit_costs.get(c['ingredient_id'],Decimal('0')) for c in components),Decimal('0')))
        for balance,qty in locked:
            balance.quantity-=qty
            db.add(StockLedger(tenant_id=payload.tenant_id,branch_id=payload.branch_id,warehouse_id=warehouse.id,ingredient_id=balance.ingredient_id,movement_type='SALE_RECIPE',quantity=-qty,unit=db.get(Ingredient,balance.ingredient_id).base_unit,unit_cost=balance.average_cost,source_type='POS_ORDER',source_id=str(order.id),source_line_id=str(balance.ingredient_id)))
    order.order_number=f'R-{order.branch_id:03d}-{order.id:08d}';db.flush()
    # POS order creation automatically creates one immutable kitchen ticket, preventing lost tickets on retries.
    ticket=KitchenTicket(tenant_id=order.tenant_id,branch_id=order.branch_id,order_id=order.id,order_number=order.order_number,order_type=order.order_type,status='NEW')
    for line in order.items:
        product=db.get(Product,line.product_id); category=db.get(Category,product.category_id) if product and product.category_id else None
        station=(category.name.upper() if category else 'GENERAL')[:80]
        ticket.items.append(KitchenTicketItem(order_item_id=line.id,product_name=line.product_name_snapshot,quantity=line.quantity,station=station,status='NEW'))
    db.add(ticket);db.flush();response=order_dict_full(order);_idempotency_save(db,payload.tenant_id,'CREATE_ORDER',idempotency_key,request_hash,response);db.commit();db.refresh(order)
    return response

def _kitchen_item_dict(x):
    return {'id':x.id,'order_item_id':x.order_item_id,'product_name':x.product_name,'quantity':x.quantity,'station':x.station,'status':x.status,'note':x.note,'created_at':x.created_at.isoformat(),'started_at':x.started_at.isoformat() if x.started_at else None,'ready_at':x.ready_at.isoformat() if x.ready_at else None}
def _kitchen_ticket_dict(x):
    return {'id':x.id,'order_id':x.order_id,'order_number':x.order_number,'order_type':x.order_type,'status':x.status,'created_at':x.created_at.isoformat(),'started_at':x.started_at.isoformat() if x.started_at else None,'ready_at':x.ready_at.isoformat() if x.ready_at else None,'served_at':x.served_at.isoformat() if x.served_at else None,'items':[_kitchen_item_dict(i) for i in x.items]}
@app.get('/api/v1/kitchen/tickets')
def list_kitchen_tickets(tenant_id:int,branch_id:int,station:str|None=None,db:Session=Depends(get_db)):
    q=select(KitchenTicket).where(KitchenTicket.tenant_id==tenant_id,KitchenTicket.branch_id==branch_id,KitchenTicket.status!='SERVED').order_by(KitchenTicket.created_at.asc())
    tickets=db.scalars(q).all()
    result=[]
    for ticket in tickets:
        data=_kitchen_ticket_dict(ticket)
        if station: data['items']=[i for i in data['items'] if i['station']==station.upper()]
        if data['items']: result.append(data)
    return result
@app.post('/api/v1/kitchen/tickets/{ticket_id}/items/{item_id}/status')
async def update_kitchen_item_status(ticket_id:int,item_id:int,request:Request,db:Session=Depends(get_db)):
    try: payload=await request.json()
    except Exception: raise HTTPException(400,'Invalid payload')
    status=str(payload.get('status','')).upper()
    if status not in {'PREPARING','READY','SERVED'}: raise HTTPException(400,'Unsupported kitchen item status')
    ticket=db.scalar(select(KitchenTicket).where(KitchenTicket.id==ticket_id).with_for_update())
    if not ticket: raise HTTPException(404,'Kitchen ticket not found')
    _ap_scope(request,ticket.tenant_id,ticket.branch_id)
    item=db.scalar(select(KitchenTicketItem).where(KitchenTicketItem.id==item_id,KitchenTicketItem.ticket_id==ticket.id).with_for_update())
    if not item: raise HTTPException(404,'Kitchen ticket item not found')
    allowed={'NEW':'PREPARING','PREPARING':'READY','READY':'SERVED'}
    if allowed.get(item.status)!=status: raise HTTPException(409,f'Invalid transition {item.status} → {status}')
    now=utcnow();item.status=status
    if status=='PREPARING': item.started_at=now; ticket.started_at=ticket.started_at or now
    if status=='READY': item.ready_at=now
    if status=='SERVED': ticket.served_at=now if all(i.status=='SERVED' for i in ticket.items) else ticket.served_at
    statuses=[i.status for i in ticket.items]
    ticket.status='SERVED' if all(s=='SERVED' for s in statuses) else 'READY' if all(s in {'READY','SERVED'} for s in statuses) else 'PREPARING' if any(s!='NEW' for s in statuses) else 'NEW'
    if ticket.status=='READY': ticket.ready_at=ticket.ready_at or now
    db.commit();db.refresh(ticket);return _kitchen_ticket_dict(ticket)

def order_dict_full(o): return {'id':o.id,'order_number':o.order_number,'tenant_id':o.tenant_id,'branch_id':o.branch_id,'type':o.order_type,'status':o.status,'subtotal':str(o.subtotal),'discount':str(o.discount),'total':str(o.total),'items':[{'product_id':i.product_id,'name':i.product_name_snapshot,'quantity':i.quantity,'unit_price':str(i.unit_price),'line_total':str(i.line_total),'recipe_version_id':i.recipe_version_id,'recipe_snapshot':i.recipe_snapshot} for i in o.items]}
@app.get('/api/v1/orders')
def list_orders(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    return [order_dict_full(o) for o in db.scalars(select(Order).where(Order.tenant_id==tenant_id,Order.branch_id==branch_id).order_by(Order.id.desc()).limit(100))]
@app.post('/api/v1/orders/{order_id}/payments',status_code=201)
def add_payment(order_id:int,payload:PaymentIn,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not idempotency_key or len(idempotency_key)>128: raise HTTPException(400,'Idempotency-Key header is required (1-128 characters)')
    order=db.get(Order,order_id)
    if not order: raise HTTPException(404,'Order not found')
    request_hash=_canonical_hash(payload)
    replay=_idempotency_lookup(db,order.tenant_id,f'PAYMENT_ORDER_{order_id}',idempotency_key,request_hash)
    if replay is not None: return replay
    paid=sum((p.amount for p in db.scalars(select(Payment).where(Payment.order_id==order_id,Payment.status=='CAPTURED'))),Decimal('0'))
    if paid+payload.amount>order.total: raise HTTPException(400,'Payment exceeds outstanding balance')
    shift=None
    if payload.method.upper()=='CASH':
        shift=db.scalar(select(CashierShift).where(CashierShift.tenant_id==order.tenant_id,CashierShift.branch_id==order.branch_id,CashierShift.status=='OPEN').order_by(CashierShift.id.desc()).with_for_update())
        if not shift: raise HTTPException(409,'Cash payment requires an open cashier shift for this branch')
    p=Payment(order_id=order_id,method=payload.method.upper(),amount=payload.amount,status='CAPTURED',shift_id=shift.id if shift else None);db.add(p);db.flush()
    if paid+payload.amount==order.total: order.status='PAID'
    response={'payment_id':p.id,'order_id':order_id,'paid_total':str(paid+payload.amount),'order_status':order.status};_idempotency_save(db,order.tenant_id,f'PAYMENT_ORDER_{order_id}',idempotency_key,request_hash,response);db.commit();return response


@app.get('/api/v1/transactions/reversals')
def list_transaction_reversals(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    rows=db.scalars(select(PaymentReversal).where(PaymentReversal.tenant_id==tenant_id,PaymentReversal.branch_id==branch_id).order_by(PaymentReversal.id.desc()).limit(200)).all()
    return [{'id':r.id,'order_id':r.order_id,'payment_id':r.payment_id,'operation':r.operation,'amount':str(r.amount),'reason':r.reason,'actor_role':r.actor_role,'created_at':r.created_at.isoformat()} for r in rows]

@app.post('/api/v1/orders/{order_id}/refunds',status_code=201)
def refund_order(order_id:int,payload:dict,request:Request,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    actor=getattr(request.state,'audit_actor',None)
    if actor and actor.get('role') not in {'ADMIN','MANAGER'}: raise HTTPException(403,'Manager or Admin approval is required for refunds')
    if not idempotency_key or len(idempotency_key)>128: raise HTTPException(400,'Idempotency-Key header is required')
    try: amount=Decimal(str(payload.get('amount','0')))
    except Exception: raise HTTPException(400,'Invalid refund amount')
    reason=str(payload.get('reason','')).strip()
    if amount<=0 or not reason or len(reason)>500: raise HTTPException(400,'A positive amount and reason (1-500 characters) are required')
    order=db.scalar(select(Order).where(Order.id==order_id).with_for_update())
    if not order: raise HTTPException(404,'Order not found')
    request_hash=_canonical_hash(type('RefundPayload',(),{'model_dump':lambda self,mode=None:{'amount':str(amount),'reason':reason}})())
    replay=_idempotency_lookup(db,order.tenant_id,f'REFUND_ORDER_{order_id}',idempotency_key,request_hash)
    if replay is not None:return replay
    if order.status not in {'PAID','PARTIALLY_REFUNDED'}: raise HTTPException(409,'Only paid orders can be refunded')
    payments=db.scalars(select(Payment).where(Payment.order_id==order_id,Payment.status=='CAPTURED').with_for_update()).all()
    prior=sum((r.amount for r in db.scalars(select(PaymentReversal).where(PaymentReversal.order_id==order_id,PaymentReversal.operation=='REFUND'))),Decimal('0'))
    captured=sum((p.amount for p in payments),Decimal('0'))
    if amount>captured-prior: raise HTTPException(409,'Refund exceeds the remaining captured amount')
    remaining=amount; payment_id=None
    for payment in payments:
        refunded=sum((r.amount for r in db.scalars(select(PaymentReversal).where(PaymentReversal.payment_id==payment.id,PaymentReversal.operation=='REFUND'))),Decimal('0'))
        available=payment.amount-refunded
        if available>0:
            take=min(available,remaining);payment_id=payment.id
            db.add(PaymentReversal(tenant_id=order.tenant_id,branch_id=order.branch_id,order_id=order.id,payment_id=payment.id,operation='REFUND',amount=take,reason=reason,idempotency_key=f'{idempotency_key}-{payment.id}',actor_user_id=actor.get('user_id') if actor else None,actor_role=actor.get('role','TEST') if actor else 'TEST'))
            remaining-=take
            if remaining==0:break
    new_total=prior+amount
    order.status='REFUNDED' if new_total>=order.total else 'PARTIALLY_REFUNDED'
    response={'order_id':order.id,'refund_amount':str(amount),'refunded_total':str(new_total),'order_status':order.status}
    _idempotency_save(db,order.tenant_id,f'REFUND_ORDER_{order_id}',idempotency_key,request_hash,response);db.commit();return response

@app.post('/api/v1/orders/{order_id}/void',status_code=200)
def void_order(order_id:int,payload:dict,request:Request,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    actor=getattr(request.state,'audit_actor',None)
    if actor and actor.get('role') not in {'ADMIN','MANAGER'}: raise HTTPException(403,'Manager or Admin approval is required to void orders')
    if not idempotency_key or len(idempotency_key)>128: raise HTTPException(400,'Idempotency-Key header is required')
    reason=str(payload.get('reason','')).strip()
    if not reason or len(reason)>500: raise HTTPException(400,'A reason (1-500 characters) is required')
    order=db.scalar(select(Order).where(Order.id==order_id).with_for_update())
    if not order: raise HTTPException(404,'Order not found')
    request_hash=hashlib.sha256(json.dumps({'reason':reason},sort_keys=True).encode()).hexdigest()
    replay=_idempotency_lookup(db,order.tenant_id,f'VOID_ORDER_{order_id}',idempotency_key,request_hash)
    if replay is not None:return replay
    if order.status!='OPEN' or db.scalar(select(Payment.id).where(Payment.order_id==order_id,Payment.status=='CAPTURED')): raise HTTPException(409,'Only unpaid open orders can be voided')
    # A voided unpaid ticket has not been fulfilled: reverse its recipe deductions.
    sale_entries=db.scalars(select(StockLedger).where(StockLedger.source_type=='POS_ORDER',StockLedger.source_id==str(order.id),StockLedger.movement_type=='SALE_RECIPE')).all()
    for sale in sale_entries:
        already_reversed=db.scalar(select(StockLedger.id).where(StockLedger.source_type=='ORDER_VOID',StockLedger.source_id==str(order.id),StockLedger.source_line_id==str(sale.id)))
        if already_reversed: continue
        balance=db.scalar(select(StockBalance).where(StockBalance.tenant_id==order.tenant_id,StockBalance.branch_id==order.branch_id,StockBalance.warehouse_id==sale.warehouse_id,StockBalance.ingredient_id==sale.ingredient_id).with_for_update())
        if balance:
            balance.quantity+=abs(sale.quantity)
            db.add(StockLedger(tenant_id=order.tenant_id,branch_id=order.branch_id,warehouse_id=sale.warehouse_id,ingredient_id=sale.ingredient_id,movement_type='ORDER_VOID_RESTORE',quantity=abs(sale.quantity),unit=sale.unit,unit_cost=sale.unit_cost,source_type='ORDER_VOID',source_id=str(order.id),source_line_id=str(sale.id)))
    db.add(PaymentReversal(tenant_id=order.tenant_id,branch_id=order.branch_id,order_id=order.id,operation='VOID',amount=0,reason=reason,idempotency_key=idempotency_key,actor_user_id=actor.get('user_id') if actor else None,actor_role=actor.get('role','TEST') if actor else 'TEST'))
    order.status='VOIDED';response={'order_id':order.id,'order_status':order.status,'reason':reason}
    _idempotency_save(db,order.tenant_id,f'VOID_ORDER_{order_id}',idempotency_key,request_hash,response);db.commit();return response

def _supplier_bank_cipher():
    from cryptography.fernet import Fernet, InvalidToken
    configured=os.getenv('SUPPLIER_BANK_ENCRYPTION_KEY','').strip()
    if configured:
        try: return Fernet(configured.encode())
        except Exception: raise HTTPException(503,'SUPPLIER_BANK_ENCRYPTION_KEY must be a valid Fernet key')
    secret=os.getenv('AUTH_SECRET','')
    if len(secret)<32: raise HTTPException(503,'Configure SUPPLIER_BANK_ENCRYPTION_KEY or a stable AUTH_SECRET (32+ characters) to protect supplier bank instructions')
    key=__import__('base64').urlsafe_b64encode(hashlib.sha256(secret.encode()+b'|restaurant-os-supplier-bank-v1').digest())
    return Fernet(key)

def _supplier_bank_encrypt(details):
    if details is None: return None
    if not isinstance(details,dict): raise HTTPException(422,'bank_details must be an object')
    allowed=('bank_name','account_name','account_number','iban','swift_bic')
    clean={k:str(details.get(k,'')).strip() for k in allowed if details.get(k) not in (None,'')}
    if not clean: return None
    if not clean.get('bank_name') or not (clean.get('account_number') or clean.get('iban')):
        raise HTTPException(422,'Bank name and either account number or IBAN are required')
    if any(len(v)>160 for v in clean.values()): raise HTTPException(422,'Bank instruction field is too long')
    raw=json.dumps(clean,separators=(',',':')).encode()
    return _supplier_bank_cipher().encrypt(raw).decode()

def _supplier_bank_masked(row):
    if not row.bank_details_encrypted: return {'configured':False,'bank_name':None,'account_last4':None,'iban_last4':None}
    try:
        d=json.loads(_supplier_bank_cipher().decrypt(row.bank_details_encrypted.encode()).decode())
        return {'configured':True,'bank_name':d.get('bank_name'),'account_last4':d.get('account_number','')[-4:] or None,'iban_last4':d.get('iban','')[-4:] or None}
    except Exception:
        return {'configured':True,'bank_name':'Encrypted details unavailable','account_last4':None,'iban_last4':None}

def _supplier_dict(row):
    return {'id':row.id,'tenant_id':row.tenant_id,'name':row.name,'code':row.code,'active':row.active,'contact_name':row.contact_name,'email':row.email,'phone':row.phone,'website':row.website,'billing_address':row.billing_address,'shipping_address':row.shipping_address,'tax_country_code':row.tax_country_code,'tax_registration_number':row.tax_registration_number,'commercial_registration_number':row.commercial_registration_number,'payment_terms_days':row.payment_terms_days,'payment_terms_confirmed':row.payment_terms_confirmed,'default_currency':row.default_currency,'preferred_payment_method':row.preferred_payment_method,'credit_limit':str(row.credit_limit),'lead_time_days':row.lead_time_days,'lead_time_confirmed':row.lead_time_confirmed,'notes':row.notes,'bank_details':_supplier_bank_masked(row),'bank_details_verified':bool(row.bank_details_verified_at),'bank_details_verified_at':row.bank_details_verified_at.isoformat() if row.bank_details_verified_at else None,'bank_details_verified_by_user_id':row.bank_details_verified_by_user_id}

@app.post('/api/v1/suppliers',status_code=201)
def create_supplier(payload:SupplierIn,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request)
    if actor and actor.get('tenant_id')!=payload.tenant_id: raise HTTPException(404,'Tenant not found')
    if not db.get(Tenant,payload.tenant_id): raise HTTPException(404,'Tenant not found')
    if db.scalar(select(Supplier).where(Supplier.tenant_id==payload.tenant_id,Supplier.code==payload.code)): raise HTTPException(409,'Supplier code exists')
    currency=payload.default_currency.upper()
    if not currency.isalpha(): raise HTTPException(422,'Default currency must be a 3-letter code')
    if payload.tax_country_code and not payload.tax_country_code.isalpha(): raise HTTPException(422,'Tax country code must be 2 letters')
    if payload.preferred_payment_method.upper() not in ('BANK_TRANSFER','CASH','CHEQUE','CARD','OTHER'): raise HTTPException(422,'Preferred payment method is invalid')
    if payload.email and ('@' not in payload.email or payload.email.startswith('@') or payload.email.endswith('@')): raise HTTPException(422,'Supplier email is invalid')
    if payload.website and not payload.website.lower().startswith(('https://','http://')): raise HTTPException(422,'Supplier website must start with http:// or https://')
    if payload.tax_registration_number and db.scalar(select(Supplier).where(Supplier.tenant_id==payload.tenant_id,Supplier.tax_registration_number==payload.tax_registration_number.strip())): raise HTTPException(409,'Tax registration number already exists for this tenant')
    values=payload.model_dump(exclude={'tenant_id','bank_details'}); values['default_currency']=currency; values['tax_country_code']=payload.tax_country_code.upper(); values['preferred_payment_method']=payload.preferred_payment_method.upper(); values['tax_registration_number']=payload.tax_registration_number.strip() if payload.tax_registration_number else None
    obj=Supplier(tenant_id=payload.tenant_id,**values,bank_details_encrypted=_supplier_bank_encrypt(payload.bank_details)); obj.payment_terms_confirmed='payment_terms_days' in payload.model_fields_set; obj.lead_time_confirmed='lead_time_days' in payload.model_fields_set; db.add(obj);db.commit();db.refresh(obj)
    return _supplier_dict(obj)

@app.post('/api/v1/purchase-orders',status_code=201)
def create_purchase_order(payload:PurchaseOrderIn,db:Session=Depends(get_db)):
    branch=db.scalar(select(Branch).where(Branch.id==payload.branch_id,Branch.tenant_id==payload.tenant_id,Branch.active==True))
    warehouse=db.scalar(select(Warehouse).where(Warehouse.id==payload.warehouse_id,Warehouse.tenant_id==payload.tenant_id,Warehouse.branch_id==payload.branch_id,Warehouse.active==True))
    supplier=db.scalar(select(Supplier).where(Supplier.id==payload.supplier_id,Supplier.tenant_id==payload.tenant_id,Supplier.active==True))
    if not branch or not warehouse or not supplier: raise HTTPException(404,'Branch, warehouse or supplier not found in tenant scope')
    ids=[line.ingredient_id for line in payload.lines]
    if len(ids)!=len(set(ids)): raise HTTPException(400,'Duplicate ingredient lines are not allowed')
    valid=db.scalars(select(Ingredient.id).where(Ingredient.tenant_id==payload.tenant_id,Ingredient.active==True,Ingredient.id.in_(ids))).all()
    if set(valid)!=set(ids): raise HTTPException(400,'Ingredient not found in tenant')
    po=PurchaseOrder(tenant_id=payload.tenant_id,branch_id=payload.branch_id,warehouse_id=payload.warehouse_id,supplier_id=payload.supplier_id,status='OPEN',lines=[PurchaseOrderLine(ingredient_id=x.ingredient_id,quantity_ordered=x.quantity,quantity_received=0,unit_cost=x.unit_cost) for x in payload.lines])
    db.add(po);db.commit();db.refresh(po)
    return {'id':po.id,'status':po.status,'lines':[{'id':line.id,'ingredient_id':line.ingredient_id,'quantity_ordered':str(line.quantity_ordered),'quantity_received':str(line.quantity_received),'unit_cost':str(line.unit_cost)} for line in po.lines]}

@app.post('/api/v1/purchase-orders/{purchase_order_id}/receipts',status_code=201)
def receive_purchase_order(purchase_order_id:int,payload:GoodsReceiptIn,db:Session=Depends(get_db)):
    po=db.scalar(select(PurchaseOrder).where(PurchaseOrder.id==purchase_order_id,PurchaseOrder.tenant_id==payload.tenant_id,PurchaseOrder.branch_id==payload.branch_id).with_for_update())
    if not po: raise HTTPException(404,'Purchase order not found in tenant/branch')
    if po.status in ('RECEIVED','CANCELLED'): raise HTTPException(409,f'Purchase order is {po.status.lower()}')
    if len({x.purchase_order_line_id for x in payload.lines})!=len(payload.lines): raise HTTPException(400,'Duplicate receipt lines')
    receipt=GoodsReceipt(tenant_id=po.tenant_id,branch_id=po.branch_id,warehouse_id=po.warehouse_id,purchase_order_id=po.id)
    db.add(receipt);db.flush()
    received_any=False
    for line_in in payload.lines:
        line=db.scalar(select(PurchaseOrderLine).where(PurchaseOrderLine.id==line_in.purchase_order_line_id,PurchaseOrderLine.purchase_order_id==po.id).with_for_update())
        if not line: raise HTTPException(400,'Purchase order line does not belong to this order')
        remaining=line.quantity_ordered-line.quantity_received
        if line_in.quantity>remaining: raise HTTPException(409,f'Receipt exceeds outstanding quantity for PO line {line.id}')
        ingredient=db.get(Ingredient,line.ingredient_id)
        balance=db.scalar(select(StockBalance).where(StockBalance.warehouse_id==po.warehouse_id,StockBalance.ingredient_id==line.ingredient_id).with_for_update())
        if not balance:
            balance=StockBalance(tenant_id=po.tenant_id,branch_id=po.branch_id,warehouse_id=po.warehouse_id,ingredient_id=line.ingredient_id,quantity=0,average_cost=0);db.add(balance);db.flush()
        old_qty=balance.quantity; old_cost=balance.average_cost; add_qty=line_in.quantity; new_qty=old_qty+add_qty
        balance.average_cost=((old_qty*old_cost)+(add_qty*line.unit_cost))/new_qty if new_qty else 0
        balance.quantity=new_qty;line.quantity_received+=add_qty;received_any=True
        receipt.lines.append(GoodsReceiptLine(purchase_order_line_id=line.id,ingredient_id=line.ingredient_id,quantity_received=add_qty,unit_cost=line.unit_cost))
        db.add(StockLedger(tenant_id=po.tenant_id,branch_id=po.branch_id,warehouse_id=po.warehouse_id,ingredient_id=line.ingredient_id,movement_type='PURCHASE_RECEIPT',quantity=add_qty,unit=ingredient.base_unit,unit_cost=line.unit_cost,source_type='GOODS_RECEIPT',source_id=str(receipt.id),source_line_id=str(line.id)))
    if not received_any: raise HTTPException(400,'Receipt must include at least one line')
    po.status='RECEIVED' if all(x.quantity_received>=x.quantity_ordered for x in po.lines) else 'PARTIALLY_RECEIVED'
    db.commit();db.refresh(receipt)
    return {'receipt_id':receipt.id,'purchase_order_id':po.id,'purchase_order_status':po.status,'lines':[{'purchase_order_line_id':x.purchase_order_line_id,'ingredient_id':x.ingredient_id,'quantity_received':str(x.quantity_received),'unit_cost':str(x.unit_cost)} for x in receipt.lines]}

@app.post('/api/v1/goods-receipts/{receipt_id}/returns',status_code=201)
def create_supplier_return(receipt_id:int,payload:SupplierReturnIn,request:Request,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not idempotency_key or not idempotency_key.strip() or len(idempotency_key)>128:
        raise HTTPException(400,'Idempotency-Key header is required (1-128 characters)')
    actor=getattr(request.state,'audit_actor',None) or {}
    actor_user_id=actor.get('user_id')
    if actor and actor.get('role') not in ('ADMIN','MANAGER','INVENTORY'):
        raise HTTPException(403,'Manager, admin or inventory role required')
    receipt=db.scalar(select(GoodsReceipt).where(GoodsReceipt.id==receipt_id,GoodsReceipt.tenant_id==payload.tenant_id,GoodsReceipt.branch_id==payload.branch_id).with_for_update())
    if not receipt: raise HTTPException(404,'Goods receipt not found in tenant/branch')
    existing=db.scalar(select(SupplierReturn).where(SupplierReturn.tenant_id==payload.tenant_id,SupplierReturn.idempotency_key==idempotency_key))
    if existing:
        requested=sorted((x.goods_receipt_line_id,Decimal(x.quantity)) for x in payload.lines)
        prior=sorted((x.goods_receipt_line_id,Decimal(x.quantity)) for x in existing.lines)
        if existing.goods_receipt_id!=receipt_id or existing.reason!=payload.reason or requested!=prior:
            raise HTTPException(409,'Idempotency-Key was already used for a different return')
        return supplier_return_dict(existing)
    ids=[x.goods_receipt_line_id for x in payload.lines]
    if len(ids)!=len(set(ids)): raise HTTPException(400,'Duplicate goods receipt lines are not allowed')
    po=db.get(PurchaseOrder,receipt.purchase_order_id)
    if not po or po.tenant_id!=payload.tenant_id or po.branch_id!=payload.branch_id:
        raise HTTPException(404,'Purchase order not found in receipt scope')
    ret=SupplierReturn(tenant_id=receipt.tenant_id,branch_id=receipt.branch_id,warehouse_id=receipt.warehouse_id,goods_receipt_id=receipt.id,supplier_id=po.supplier_id,reason=payload.reason.strip(),idempotency_key=idempotency_key,actor_user_id=actor_user_id)
    db.add(ret); db.flush(); result_lines=[]; credit_total=Decimal('0')
    for item in payload.lines:
        rline=db.scalar(select(GoodsReceiptLine).where(GoodsReceiptLine.id==item.goods_receipt_line_id,GoodsReceiptLine.goods_receipt_id==receipt.id).with_for_update())
        if not rline: raise HTTPException(400,'Return line does not belong to this goods receipt')
        prior_qty=db.scalar(select(__import__('sqlalchemy').func.coalesce(__import__('sqlalchemy').func.sum(SupplierReturnLine.quantity),0)).where(SupplierReturnLine.goods_receipt_line_id==rline.id)) or Decimal('0')
        available=Decimal(rline.quantity_received)-Decimal(prior_qty)
        qty=Decimal(item.quantity)
        if qty>available: raise HTTPException(409,f'Return exceeds remaining received quantity for receipt line {rline.id} (available {available})')
        ingredient=db.get(Ingredient,rline.ingredient_id)
        balance=db.scalar(select(StockBalance).where(StockBalance.tenant_id==receipt.tenant_id,StockBalance.branch_id==receipt.branch_id,StockBalance.warehouse_id==receipt.warehouse_id,StockBalance.ingredient_id==rline.ingredient_id).with_for_update())
        if not balance or Decimal(balance.quantity)<qty:
            raise HTTPException(409,f'Insufficient on-hand stock to return ingredient {rline.ingredient_id}')
        old_qty=Decimal(balance.quantity); old_avg=Decimal(balance.average_cost); new_qty=old_qty-qty
        # Preserve weighted average while stock remains; zero it only when the balance is exhausted.
        balance.quantity=new_qty
        if new_qty==0: balance.average_cost=Decimal('0')
        db.add(SupplierReturnLine(supplier_return_id=ret.id,goods_receipt_line_id=rline.id,ingredient_id=rline.ingredient_id,quantity=qty,unit=ingredient.base_unit,unit_cost=rline.unit_cost))
        credit_total += qty * Decimal(rline.unit_cost)
        db.add(StockLedger(tenant_id=receipt.tenant_id,branch_id=receipt.branch_id,warehouse_id=receipt.warehouse_id,ingredient_id=rline.ingredient_id,movement_type='SUPPLIER_RETURN',quantity=-qty,unit=ingredient.base_unit,unit_cost=old_avg,source_type='SUPPLIER_RETURN',source_id=str(ret.id),source_line_id=str(rline.id)))
        result_lines.append({'goods_receipt_line_id':rline.id,'ingredient_id':rline.ingredient_id,'returned_quantity':str(qty),'remaining_returnable':str(available-qty),'stock_balance':str(new_qty)})
    credit_total=credit_total.quantize(Decimal('0.01'))
    credit=SupplierCreditNote(tenant_id=ret.tenant_id,branch_id=ret.branch_id,supplier_id=ret.supplier_id,supplier_return_id=ret.id,credit_note_number=f'SCN-{ret.tenant_id}-{ret.id:08d}',currency='EGP',amount=credit_total,status='PENDING',description=f'Pending supplier credit for return #{ret.id}: {ret.reason}')
    db.add(credit)
    db.commit(); db.refresh(ret)
    return supplier_return_dict(ret)

def supplier_return_dict(ret:SupplierReturn):
    return {'id':ret.id,'goods_receipt_id':ret.goods_receipt_id,'supplier_id':ret.supplier_id,'branch_id':ret.branch_id,'reason':ret.reason,'idempotency_key':ret.idempotency_key,'created_at':ret.created_at.isoformat(),'lines':[{'goods_receipt_line_id':x.goods_receipt_line_id,'ingredient_id':x.ingredient_id,'quantity':str(x.quantity),'unit':x.unit,'unit_cost':str(x.unit_cost)} for x in ret.lines]}

def supplier_credit_note_dict(note:SupplierCreditNote):
    return {'id':note.id,'credit_note_number':note.credit_note_number,'supplier_id':note.supplier_id,'supplier_return_id':note.supplier_return_id,'branch_id':note.branch_id,'currency':note.currency,'amount':str(note.amount),'status':note.status,'description':note.description,'created_at':note.created_at.isoformat(),'approved_at':note.approved_at.isoformat() if note.approved_at else None,'approved_by_user_id':note.approved_by_user_id}

@app.get('/api/v1/supplier-credit-notes')
def list_supplier_credit_notes(tenant_id:int,branch_id:int,status:str|None=None,db:Session=Depends(get_db)):
    query=select(SupplierCreditNote).where(SupplierCreditNote.tenant_id==tenant_id,SupplierCreditNote.branch_id==branch_id)
    if status: query=query.where(SupplierCreditNote.status==status.upper())
    rows=db.scalars(query.order_by(SupplierCreditNote.id.desc()).limit(200)).all()
    return [supplier_credit_note_dict(x) for x in rows]

@app.post('/api/v1/supplier-credit-notes/{credit_note_id}/approve')
def approve_supplier_credit_note(credit_note_id:int,request:Request,db:Session=Depends(get_db)):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('role') not in ('ADMIN','MANAGER'):
        raise HTTPException(403,'Manager or admin approval required')
    note=db.scalar(select(SupplierCreditNote).where(SupplierCreditNote.id==credit_note_id).with_for_update())
    if not note: raise HTTPException(404,'Supplier credit note not found')
    if actor and actor.get('tenant_id')!=note.tenant_id: raise HTTPException(404,'Supplier credit note not found')
    if actor and actor.get('branch_id') is not None and actor.get('branch_id')!=note.branch_id: raise HTTPException(403,'Supplier credit note is outside your branch')
    if note.status=='REJECTED': raise HTTPException(409,'Rejected credit note cannot be approved')
    if note.status=='APPROVED': return supplier_credit_note_dict(note)
    note.status='APPROVED'; note.approved_at=utcnow(); note.approved_by_user_id=actor.get('user_id')
    db.add(SupplierPayableEntry(tenant_id=note.tenant_id,branch_id=note.branch_id,supplier_id=note.supplier_id,entry_type='CREDIT_NOTE',amount=-Decimal(note.amount),currency=note.currency,source_type='SUPPLIER_CREDIT_NOTE',source_id=str(note.id),description=f'Approved supplier credit {note.credit_note_number}',actor_user_id=actor.get('user_id')))
    db.commit(); db.refresh(note)
    return supplier_credit_note_dict(note)

@app.get('/api/v1/supplier-payables')
def list_supplier_payables(tenant_id:int,branch_id:int,supplier_id:int|None=None,db:Session=Depends(get_db)):
    query=select(SupplierPayableEntry).where(SupplierPayableEntry.tenant_id==tenant_id,SupplierPayableEntry.branch_id==branch_id)
    if supplier_id is not None: query=query.where(SupplierPayableEntry.supplier_id==supplier_id)
    rows=db.scalars(query.order_by(SupplierPayableEntry.id.desc()).limit(500)).all()
    totals={}
    for row in rows: totals[row.supplier_id]=totals.get(row.supplier_id,Decimal('0'))+Decimal(row.amount)
    return {'entries':[{'id':x.id,'supplier_id':x.supplier_id,'entry_type':x.entry_type,'amount':str(x.amount),'currency':x.currency,'source_type':x.source_type,'source_id':x.source_id,'description':x.description,'created_at':x.created_at.isoformat(),'preferred_payment_method':(db.get(Supplier,x.supplier_id).preferred_payment_method if db.get(Supplier,x.supplier_id) else 'BANK_TRANSFER')} for x in rows],'net_credit_adjustments':{str(k):str(v) for k,v in totals.items()},'note':'This is the supplier credit-adjustment subledger. Supplier invoices, payments and opening AP balances are not yet integrated.'}

@app.get('/api/v1/goods-receipts')
def list_goods_receipts(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    receipts=db.scalars(select(GoodsReceipt).where(GoodsReceipt.tenant_id==tenant_id,GoodsReceipt.branch_id==branch_id).order_by(GoodsReceipt.id.desc()).limit(100)).all()
    result=[]
    from sqlalchemy import func
    for receipt in receipts:
        po=db.get(PurchaseOrder,receipt.purchase_order_id); supplier=db.get(Supplier,po.supplier_id) if po else None
        lines=[]
        for line in receipt.lines:
            returned=db.scalar(select(func.coalesce(func.sum(SupplierReturnLine.quantity),0)).where(SupplierReturnLine.goods_receipt_line_id==line.id)) or Decimal('0')
            ingredient=db.get(Ingredient,line.ingredient_id)
            lines.append({'id':line.id,'ingredient_id':line.ingredient_id,'ingredient_name':ingredient.name if ingredient else str(line.ingredient_id),'unit':ingredient.base_unit if ingredient else '', 'quantity_received':str(line.quantity_received),'quantity_returned':str(returned),'quantity_returnable':str(Decimal(line.quantity_received)-Decimal(returned)),'unit_cost':str(line.unit_cost)})
        result.append({'id':receipt.id,'purchase_order_id':receipt.purchase_order_id,'supplier_id':po.supplier_id if po else None,'supplier_name':supplier.name if supplier else 'Unknown supplier','created_at':receipt.created_at.isoformat(),'lines':lines})
    return result

@app.get('/api/v1/supplier-returns')
def list_supplier_returns(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    rows=db.scalars(select(SupplierReturn).where(SupplierReturn.tenant_id==tenant_id,SupplierReturn.branch_id==branch_id).order_by(SupplierReturn.id.desc()).limit(100)).all()
    return [supplier_return_dict(x) for x in rows]

@app.get('/api/v1/purchase-orders')
def list_purchase_orders(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    rows=db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id==tenant_id,PurchaseOrder.branch_id==branch_id).order_by(PurchaseOrder.id.desc()).limit(100)).all()
    return [{'id':p.id,'status':p.status,'supplier_id':p.supplier_id,'warehouse_id':p.warehouse_id,'lines':[{'id':x.id,'ingredient_id':x.ingredient_id,'quantity_ordered':str(x.quantity_ordered),'quantity_received':str(x.quantity_received),'unit_cost':str(x.unit_cost)} for x in p.lines]} for p in rows]

def shift_expected_cash(db:Session,shift:CashierShift)->Decimal:
    cash_payments=sum((p.amount for p in db.scalars(select(Payment).where(Payment.shift_id==shift.id,Payment.method=='CASH',Payment.status=='CAPTURED'))),Decimal('0'))
    movements=list(db.scalars(select(CashMovement).where(CashMovement.shift_id==shift.id)))
    cash_in=sum((m.amount for m in movements if m.movement_type=='CASH_IN'),Decimal('0'))
    cash_out=sum((m.amount for m in movements if m.movement_type=='CASH_OUT'),Decimal('0'))
    return shift.opening_cash+cash_payments+cash_in-cash_out

def shift_dict(shift:CashierShift,db:Session):
    expected=shift_expected_cash(db,shift) if shift.status=='OPEN' else shift.expected_cash
    return {'id':shift.id,'tenant_id':shift.tenant_id,'branch_id':shift.branch_id,'cashier_ref':shift.cashier_ref,'cashier_name':shift.cashier_name,'status':shift.status,'opening_cash':format(shift.opening_cash,'.2f'),'expected_cash':format(expected,'.2f') if expected is not None else None,'counted_cash':format(shift.counted_cash,'.2f') if shift.counted_cash is not None else None,'variance':format(shift.variance,'.2f') if shift.variance is not None else None,'opened_at':shift.opened_at.isoformat(),'closed_at':shift.closed_at.isoformat() if shift.closed_at else None}

@app.post('/api/v1/cash/shifts',status_code=201)
def open_shift(payload:ShiftOpenIn,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not idempotency_key or len(idempotency_key)>128: raise HTTPException(400,'Idempotency-Key header is required (1-128 characters)')
    branch=db.scalar(select(Branch).where(Branch.id==payload.branch_id,Branch.tenant_id==payload.tenant_id,Branch.active==True))
    if not branch: raise HTTPException(404,'Branch not found in tenant')
    request_hash=_canonical_hash(payload); replay=_idempotency_lookup(db,payload.tenant_id,'OPEN_CASH_SHIFT',idempotency_key,request_hash)
    if replay is not None: return replay
    active=db.scalar(select(CashierShift).where(CashierShift.tenant_id==payload.tenant_id,CashierShift.branch_id==payload.branch_id,CashierShift.cashier_ref==payload.cashier_ref,CashierShift.status=='OPEN'))
    if active: raise HTTPException(409,'Cashier already has an open shift in this branch')
    shift=CashierShift(tenant_id=payload.tenant_id,branch_id=payload.branch_id,cashier_ref=payload.cashier_ref,cashier_name=payload.cashier_name,status='OPEN',opening_cash=payload.opening_cash)
    db.add(shift);db.flush()
    response=shift_dict(shift,db);_idempotency_save(db,payload.tenant_id,'OPEN_CASH_SHIFT',idempotency_key,request_hash,response);db.commit();return response

@app.post('/api/v1/cash/shifts/{shift_id}/movements',status_code=201)
def cash_movement(shift_id:int,payload:CashMovementIn,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not idempotency_key or len(idempotency_key)>128: raise HTTPException(400,'Idempotency-Key header is required (1-128 characters)')
    typ=payload.movement_type.upper()
    if typ not in ('CASH_IN','CASH_OUT'): raise HTTPException(400,'movement_type must be CASH_IN or CASH_OUT')
    shift=db.scalar(select(CashierShift).where(CashierShift.id==shift_id,CashierShift.tenant_id==payload.tenant_id,CashierShift.branch_id==payload.branch_id).with_for_update())
    if not shift: raise HTTPException(404,'Shift not found')
    request_hash=_canonical_hash(payload);operation=f'CASH_MOVEMENT_SHIFT_{shift_id}'
    replay=_idempotency_lookup(db,payload.tenant_id,operation,idempotency_key,request_hash)
    if replay is not None: return replay
    if shift.status!='OPEN': raise HTTPException(409,'Shift is closed')
    movement=CashMovement(tenant_id=shift.tenant_id,branch_id=shift.branch_id,shift_id=shift.id,movement_type=typ,amount=payload.amount,reason=payload.reason,idempotency_key=idempotency_key)
    db.add(movement);db.flush()
    response={'id':movement.id,'shift_id':shift.id,'movement_type':typ,'amount':format(movement.amount,'.2f'),'reason':movement.reason,'expected_cash':format(shift_expected_cash(db,shift),'.2f')}
    _idempotency_save(db,payload.tenant_id,operation,idempotency_key,request_hash,response);db.commit();return response

@app.post('/api/v1/cash/shifts/{shift_id}/close')
def close_shift(shift_id:int,payload:ShiftCloseIn,db:Session=Depends(get_db),idempotency_key:str|None=Header(default=None,alias='Idempotency-Key')):
    if not idempotency_key or len(idempotency_key)>128: raise HTTPException(400,'Idempotency-Key header is required (1-128 characters)')
    shift=db.scalar(select(CashierShift).where(CashierShift.id==shift_id,CashierShift.tenant_id==payload.tenant_id,CashierShift.branch_id==payload.branch_id).with_for_update())
    if not shift: raise HTTPException(404,'Shift not found')
    request_hash=_canonical_hash(payload);operation=f'CLOSE_CASH_SHIFT_{shift_id}'
    replay=_idempotency_lookup(db,payload.tenant_id,operation,idempotency_key,request_hash)
    if replay is not None: return replay
    if shift.status!='OPEN': raise HTTPException(409,'Shift is already closed')
    expected=shift_expected_cash(db,shift);shift.expected_cash=expected;shift.counted_cash=payload.counted_cash;shift.variance=payload.counted_cash-expected;shift.status='CLOSED';shift.closed_at=utcnow()
    response=shift_dict(shift,db);_idempotency_save(db,payload.tenant_id,operation,idempotency_key,request_hash,response);db.commit();return response

@app.get('/api/v1/cash/shifts')
def list_shifts(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    rows=db.scalars(select(CashierShift).where(CashierShift.tenant_id==tenant_id,CashierShift.branch_id==branch_id).order_by(CashierShift.id.desc()))
    return [shift_dict(s,db) for s in rows]

@app.get('/api/v1/cash/shifts/{shift_id}/movements')
def list_cash_movements(shift_id:int,tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    shift=db.scalar(select(CashierShift).where(CashierShift.id==shift_id,CashierShift.tenant_id==tenant_id,CashierShift.branch_id==branch_id))
    if not shift: raise HTTPException(404,'Shift not found')
    return [{'id':m.id,'movement_type':m.movement_type,'amount':str(m.amount),'reason':m.reason,'created_at':m.created_at.isoformat()} for m in db.scalars(select(CashMovement).where(CashMovement.shift_id==shift_id).order_by(CashMovement.id))]


@app.get('/api/v1/audit-events')
def list_audit_events(tenant_id:int,branch_id:int|None=None,limit:int=100,db:Session=Depends(get_db)):
    if limit<1 or limit>500: raise HTTPException(400,'limit must be between 1 and 500')
    q=select(AuditEvent).where(AuditEvent.tenant_id==tenant_id).order_by(AuditEvent.created_at.desc(),AuditEvent.id.desc())
    if branch_id is not None: q=q.where(AuditEvent.branch_id==branch_id)
    rows=db.scalars(q.limit(limit)).all()
    return [{'id':e.id,'tenant_id':e.tenant_id,'branch_id':e.branch_id,'actor_user_id':e.actor_user_id,'actor_email':e.actor_email,'actor_role':e.actor_role,'action':e.action,'resource':e.resource,'outcome':e.outcome,'status_code':e.status_code,'ip_address':e.ip_address,'request_id':e.request_id,'created_at':e.created_at.isoformat()} for e in rows]


# Append-only financial audit chain. Events are committed with their business transaction.
def _financial_audit_append(db:Session, *, tenant_id:int, branch_id:int|None, actor:dict, event_type:str, entity_type:str, entity_id:str, payload:dict):
    # Serialize writers per tenant on PostgreSQL to avoid concurrent hash-chain forks.
    db.scalar(select(Tenant).where(Tenant.id==tenant_id).with_for_update())
    previous=db.scalar(select(FinancialAuditEvent).where(FinancialAuditEvent.tenant_id==tenant_id).order_by(FinancialAuditEvent.id.desc()).limit(1))
    previous_hash=previous.event_hash if previous else ('0'*64)
    created=utcnow()
    canonical={'tenant_id':tenant_id,'branch_id':branch_id,'actor_user_id':actor.get('user_id'),'actor_email':actor.get('email','system'),'actor_role':actor.get('role','SYSTEM'),'event_type':event_type,'entity_type':entity_type,'entity_id':str(entity_id),'payload':payload,'previous_hash':previous_hash,'created_at':created.isoformat()}
    digest=hashlib.sha256(json.dumps(canonical,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
    db.add(FinancialAuditEvent(tenant_id=tenant_id,branch_id=branch_id,actor_user_id=actor.get('user_id'),actor_email=actor.get('email','system'),actor_role=actor.get('role','SYSTEM'),event_type=event_type,entity_type=entity_type,entity_id=str(entity_id),payload=payload,previous_hash=previous_hash,event_hash=digest,created_at=created))

@app.get('/api/v1/financial-audit-events')
def list_financial_audit_events(tenant_id:int,branch_id:int|None=None,limit:int=100,db:Session=Depends(get_db)):
    if limit<1 or limit>500: raise HTTPException(400,'limit must be between 1 and 500')
    q=select(FinancialAuditEvent).where(FinancialAuditEvent.tenant_id==tenant_id)
    if branch_id is not None:q=q.where(FinancialAuditEvent.branch_id==branch_id)
    rows=db.scalars(q.order_by(FinancialAuditEvent.id.desc()).limit(limit)).all()
    return [{'id':x.id,'branch_id':x.branch_id,'actor_user_id':x.actor_user_id,'actor_email':x.actor_email,'actor_role':x.actor_role,'event_type':x.event_type,'entity_type':x.entity_type,'entity_id':x.entity_id,'payload':x.payload,'previous_hash':x.previous_hash,'event_hash':x.event_hash,'created_at':x.created_at.isoformat()} for x in rows]

# Accounts payable v3.4.0: invoices, payment allocations, credit allocation and aging.
def _ap_actor(request:Request):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('role') not in ('ADMIN','MANAGER'): raise HTTPException(403,'Manager or admin approval required')
    return actor
def _ap_scope(request:Request,tenant_id:int,branch_id:int):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Supplier record not found')
    if actor and actor.get('branch_id') is not None and actor.get('branch_id')!=branch_id: raise HTTPException(403,'Record is outside your branch')
def _ap_allocated(db:Session,invoice_id:int):
    from sqlalchemy import func
    return Decimal(db.scalar(select(func.coalesce(func.sum(SupplierAPAllocation.amount),0)).where(SupplierAPAllocation.invoice_id==invoice_id)) or 0)
def _ap_invoice_dict(db:Session,x:SupplierInvoice):
    applied=_ap_allocated(db,x.id); remaining=max(Decimal('0'),Decimal(x.amount)-applied)
    return {'id':x.id,'supplier_id':x.supplier_id,'goods_receipt_id':x.goods_receipt_id,'invoice_number':x.invoice_number,'invoice_date':x.invoice_date.isoformat(),'due_date':x.due_date.isoformat(),'amount':str(x.amount),'currency':x.currency,'applied_amount':str(applied),'outstanding_amount':str(remaining),'status':'PAID' if remaining==0 else ('PARTIAL' if applied>0 else x.status),'created_at':x.created_at.isoformat(),'preferred_payment_method':(db.get(Supplier,x.supplier_id).preferred_payment_method if db.get(Supplier,x.supplier_id) else 'BANK_TRANSFER')}
@app.post('/api/v1/supplier-invoices',status_code=201)
async def create_supplier_invoice(request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request)
    return await _create_ap_invoice(request,db,actor)
async def _create_ap_invoice(request:Request,db:Session,actor:dict):
    data=await request.json(); tenant_id=int(data.get('tenant_id',0)); branch_id=int(data.get('branch_id',0)); _ap_scope(request,tenant_id,branch_id)
    try:
        supplier_id=int(data['supplier_id']); number=str(data['invoice_number']).strip(); amount=Decimal(str(data['amount'])); inv_date=date.fromisoformat(data['invoice_date'])
    except Exception: raise HTTPException(422,'Valid supplier, invoice number, positive amount and invoice_date are required')
    supplier=db.get(Supplier,supplier_id)
    if not supplier or supplier.tenant_id!=tenant_id or not supplier.active: raise HTTPException(404,'Active supplier not found')
    try:
        due_date=date.fromisoformat(data['due_date']) if data.get('due_date') else inv_date.fromordinal(inv_date.toordinal()+supplier.payment_terms_days)
        currency=str(data.get('currency') or supplier.default_currency or 'EGP').upper()
    except Exception: raise HTTPException(422,'Invoice due date or currency is invalid')
    if not number or amount<=0 or len(currency)!=3 or not currency.isalpha() or due_date<inv_date: raise HTTPException(422,'Invoice amount/currency/dates are invalid')
    receipt_id=data.get('goods_receipt_id')
    if receipt_id is not None:
        receipt=db.get(GoodsReceipt,int(receipt_id)); po=db.get(PurchaseOrder,receipt.purchase_order_id) if receipt else None
        if not receipt or receipt.tenant_id!=tenant_id or receipt.branch_id!=branch_id or not po or po.supplier_id!=supplier_id: raise HTTPException(422,'Goods receipt does not match supplier and branch')
        from sqlalchemy import func
        receipt_value=sum((Decimal(x.quantity_received)*Decimal(x.unit_cost) for x in receipt.lines),Decimal('0')).quantize(Decimal('0.01'))
        if abs(receipt_value-amount)>Decimal('0.01'): raise HTTPException(409,f'Invoice does not match receipt value {receipt_value} {currency}')
    exists=db.scalar(select(SupplierInvoice).where(SupplierInvoice.tenant_id==tenant_id,SupplierInvoice.supplier_id==supplier_id,SupplierInvoice.invoice_number==number))
    if exists: raise HTTPException(409,'Supplier invoice number already exists')
    row=SupplierInvoice(tenant_id=tenant_id,branch_id=branch_id,supplier_id=supplier_id,goods_receipt_id=int(receipt_id) if receipt_id else None,invoice_number=number,invoice_date=inv_date,due_date=due_date,amount=amount.quantize(Decimal('0.01')),currency=currency,status='OPEN')
    db.add(row); db.flush(); db.add(SupplierPayableEntry(tenant_id=tenant_id,branch_id=branch_id,supplier_id=supplier_id,entry_type='INVOICE',amount=row.amount,currency=currency,source_type='SUPPLIER_INVOICE',source_id=str(row.id),description=f'Supplier invoice {number}',actor_user_id=actor.get('user_id'))); _financial_audit_append(db,tenant_id=tenant_id,branch_id=branch_id,actor=actor,event_type='SUPPLIER_INVOICE_CREATED',entity_type='SUPPLIER_INVOICE',entity_id=row.id,payload={'invoice_number':number,'supplier_id':supplier_id,'amount':str(row.amount),'currency':currency,'goods_receipt_id':row.goods_receipt_id}); db.commit(); db.refresh(row); return _ap_invoice_dict(db,row)
@app.get('/api/v1/supplier-invoices')
def list_supplier_invoices(tenant_id:int,branch_id:int,supplier_id:int|None=None,db:Session=Depends(get_db)):
    q=select(SupplierInvoice).where(SupplierInvoice.tenant_id==tenant_id,SupplierInvoice.branch_id==branch_id)
    if supplier_id is not None:q=q.where(SupplierInvoice.supplier_id==supplier_id)
    return [_ap_invoice_dict(db,x) for x in db.scalars(q.order_by(SupplierInvoice.due_date.asc()).limit(500)).all()]
@app.post('/api/v1/supplier-payments',status_code=201)
async def create_supplier_payment(request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); data=await request.json(); tenant_id=int(data.get('tenant_id',0)); branch_id=int(data.get('branch_id',0)); _ap_scope(request,tenant_id,branch_id)
    try: supplier_id=int(data['supplier_id']); invoice_id=int(data['invoice_id']); amount=Decimal(str(data['amount'])); reference=str(data['payment_reference']).strip(); method=str(data.get('payment_method','BANK_TRANSFER')).upper()
    except Exception: raise HTTPException(422,'supplier_id, invoice_id, positive amount and payment_reference are required')
    if amount<=0 or not reference or method not in ('CASH','BANK_TRANSFER','CHEQUE','CARD','OTHER'): raise HTTPException(422,'Invalid payment amount, reference or method')
    invoice=db.scalar(select(SupplierInvoice).where(SupplierInvoice.id==invoice_id,SupplierInvoice.tenant_id==tenant_id,SupplierInvoice.branch_id==branch_id,SupplierInvoice.supplier_id==supplier_id).with_for_update())
    if not invoice: raise HTTPException(404,'Supplier invoice not found')
    outstanding=Decimal(invoice.amount)-_ap_allocated(db,invoice.id)
    if amount>outstanding: raise HTTPException(409,f'Payment exceeds invoice outstanding amount {outstanding}')
    duplicate=db.scalar(select(SupplierPayment).where(SupplierPayment.tenant_id==tenant_id,SupplierPayment.supplier_id==supplier_id,SupplierPayment.payment_reference==reference))
    if duplicate: raise HTTPException(409,'Supplier payment reference already exists')
    payment=SupplierPayment(tenant_id=tenant_id,branch_id=branch_id,supplier_id=supplier_id,invoice_id=invoice.id,payment_reference=reference,payment_method=method,amount=amount.quantize(Decimal('0.01')),currency=invoice.currency,status='PENDING',actor_user_id=actor.get('user_id')); db.add(payment); db.flush(); _financial_audit_append(db,tenant_id=tenant_id,branch_id=branch_id,actor=actor,event_type='SUPPLIER_PAYMENT_CREATED',entity_type='SUPPLIER_PAYMENT',entity_id=payment.id,payload={'invoice_id':invoice.id,'amount':str(payment.amount),'currency':payment.currency,'method':method,'status':'PENDING'}); db.commit(); db.refresh(payment)
    return {'id':payment.id,'supplier_id':supplier_id,'invoice_id':invoice.id,'payment_reference':reference,'payment_method':method,'amount':str(payment.amount),'currency':payment.currency,'status':payment.status,'outstanding_amount':str(outstanding),'message':'Payment recorded as pending; approval is required before allocation.'}

@app.get('/api/v1/supplier-payments')
def list_supplier_payments(tenant_id:int,branch_id:int,status:str|None=None,db:Session=Depends(get_db)):
    q=select(SupplierPayment).where(SupplierPayment.tenant_id==tenant_id,SupplierPayment.branch_id==branch_id)
    if status: q=q.where(SupplierPayment.status==status.upper())
    rows=db.scalars(q.order_by(SupplierPayment.id.desc()).limit(500)).all()
    return [{'id':x.id,'supplier_id':x.supplier_id,'payment_reference':x.payment_reference,'payment_method':x.payment_method,'amount':str(x.amount),'currency':x.currency,'status':x.status,'approved_at':x.approved_at.isoformat() if x.approved_at else None,'rejection_reason':x.rejection_reason} for x in rows]

@app.post('/api/v1/supplier-payments/{payment_id}/approve')
def approve_supplier_payment(payment_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); data={}
    # Scope comes from the persisted payment; tenant and branch are still checked against the authenticated actor.
    payment=db.scalar(select(SupplierPayment).where(SupplierPayment.id==payment_id).with_for_update())
    if not payment: raise HTTPException(404,'Supplier payment not found')
    _ap_scope(request,payment.tenant_id,payment.branch_id)
    if payment.status=='APPROVED': return {'id':payment.id,'status':'APPROVED','message':'Already approved'}
    if payment.status!='PENDING': raise HTTPException(409,'Only pending payments can be approved')
    if os.getenv('AUTH_ENFORCE','true').lower() in {'1','true','yes'} and not actor.get('user_id'): raise HTTPException(401,'Authenticated approver required')
    if actor.get('user_id') is not None and payment.actor_user_id is not None and actor.get('user_id')==payment.actor_user_id: raise HTTPException(403,'Maker-checker control: payment creator cannot approve their own payment')
    supplier=db.scalar(select(Supplier).where(Supplier.id==payment.supplier_id,Supplier.tenant_id==payment.tenant_id))
    if payment.payment_method=='BANK_TRANSFER' and (not supplier or not supplier.bank_details_encrypted or not supplier.bank_details_verified_at):
        raise HTTPException(409,'Bank transfer blocked: supplier bank instructions must be configured and independently verified by an authorized manager/admin')
    invoice_id=getattr(payment,'invoice_id',None)
    if not invoice_id: raise HTTPException(409,'Payment is missing its invoice allocation reference')
    invoice=db.scalar(select(SupplierInvoice).where(SupplierInvoice.id==invoice_id,SupplierInvoice.tenant_id==payment.tenant_id,SupplierInvoice.branch_id==payment.branch_id).with_for_update())
    if not invoice: raise HTTPException(409,'Linked supplier invoice no longer exists')
    outstanding=Decimal(invoice.amount)-_ap_allocated(db,invoice.id)
    if payment.amount>outstanding: raise HTTPException(409,'Invoice balance changed; payment now exceeds outstanding amount')
    payment.status='APPROVED'; payment.approved_at=utcnow(); payment.approved_by_user_id=actor.get('user_id')
    db.add(SupplierAPAllocation(tenant_id=payment.tenant_id,branch_id=payment.branch_id,supplier_id=payment.supplier_id,invoice_id=invoice.id,payment_id=payment.id,amount=payment.amount))
    db.add(SupplierPayableEntry(tenant_id=payment.tenant_id,branch_id=payment.branch_id,supplier_id=payment.supplier_id,entry_type='PAYMENT',amount=-Decimal(payment.amount),currency=payment.currency,source_type='SUPPLIER_PAYMENT',source_id=str(payment.id),description=f'Approved supplier payment {payment.payment_reference}',actor_user_id=actor.get('user_id')))
    _financial_audit_append(db,tenant_id=payment.tenant_id,branch_id=payment.branch_id,actor=actor,event_type='SUPPLIER_PAYMENT_APPROVED',entity_type='SUPPLIER_PAYMENT',entity_id=payment.id,payload={'invoice_id':invoice.id,'amount':str(payment.amount),'currency':payment.currency,'approved_by_user_id':actor.get('user_id')}); db.commit(); return {'id':payment.id,'status':payment.status,'invoice_id':invoice.id,'allocated_amount':str(payment.amount)}

@app.post('/api/v1/supplier-payments/{payment_id}/reject')
async def reject_supplier_payment(payment_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); data=await request.json(); reason=str(data.get('reason','')).strip()
    if not reason: raise HTTPException(422,'A rejection reason is required')
    payment=db.scalar(select(SupplierPayment).where(SupplierPayment.id==payment_id).with_for_update())
    if not payment: raise HTTPException(404,'Supplier payment not found')
    _ap_scope(request,payment.tenant_id,payment.branch_id)
    if payment.status!='PENDING': raise HTTPException(409,'Only pending payments can be rejected')
    payment.status='REJECTED'; payment.rejection_reason=reason[:500]; _financial_audit_append(db,tenant_id=payment.tenant_id,branch_id=payment.branch_id,actor=actor,event_type='SUPPLIER_PAYMENT_REJECTED',entity_type='SUPPLIER_PAYMENT',entity_id=payment.id,payload={'reason':payment.rejection_reason}); db.commit()
    return {'id':payment.id,'status':payment.status,'rejection_reason':payment.rejection_reason}
@app.post('/api/v1/supplier-credit-notes/{credit_note_id}/allocate',status_code=201)
async def allocate_supplier_credit(credit_note_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); data=await request.json(); tenant_id=int(data.get('tenant_id',0)); branch_id=int(data.get('branch_id',0)); _ap_scope(request,tenant_id,branch_id)
    try: invoice_id=int(data['invoice_id']); amount=Decimal(str(data['amount']))
    except Exception: raise HTTPException(422,'invoice_id and positive amount are required')
    note=db.scalar(select(SupplierCreditNote).where(SupplierCreditNote.id==credit_note_id,SupplierCreditNote.tenant_id==tenant_id,SupplierCreditNote.branch_id==branch_id).with_for_update())
    invoice=db.scalar(select(SupplierInvoice).where(SupplierInvoice.id==invoice_id,SupplierInvoice.tenant_id==tenant_id,SupplierInvoice.branch_id==branch_id).with_for_update())
    if not note or not invoice or note.supplier_id!=invoice.supplier_id: raise HTTPException(404,'Matching supplier credit note and invoice not found')
    if note.status!='APPROVED': raise HTTPException(409,'Only approved credit notes can be allocated')
    if amount<=0: raise HTTPException(422,'Allocation amount must be positive')
    from sqlalchemy import func
    note_used=Decimal(db.scalar(select(func.coalesce(func.sum(SupplierAPAllocation.amount),0)).where(SupplierAPAllocation.credit_note_id==note.id)) or 0)
    invoice_open=Decimal(invoice.amount)-_ap_allocated(db,invoice.id)
    if note.currency!=invoice.currency: raise HTTPException(409,'Credit note and invoice currencies must match')
    if amount>Decimal(note.amount)-note_used or amount>invoice_open: raise HTTPException(409,'Allocation exceeds available credit or invoice balance')
    db.add(SupplierAPAllocation(tenant_id=tenant_id,branch_id=branch_id,supplier_id=note.supplier_id,invoice_id=invoice.id,credit_note_id=note.id,amount=amount.quantize(Decimal('0.01')))); db.commit(); return {'credit_note_id':note.id,'invoice_id':invoice.id,'allocated_amount':str(amount.quantize(Decimal('0.01'))),'invoice_outstanding':str(invoice_open-amount)}
@app.get('/api/v1/supplier-ap/aging')
def supplier_ap_aging(tenant_id:int,branch_id:int,as_of:date|None=None,db:Session=Depends(get_db)):
    from sqlalchemy import func
    as_of=as_of or date.today(); rows=db.scalars(select(SupplierInvoice).where(SupplierInvoice.tenant_id==tenant_id,SupplierInvoice.branch_id==branch_id).order_by(SupplierInvoice.due_date.asc())).all(); buckets={'current':Decimal('0'),'1_30':Decimal('0'),'31_60':Decimal('0'),'61_90':Decimal('0'),'over_90':Decimal('0')}; details=[]
    for inv in rows:
        outstanding=max(Decimal('0'),Decimal(inv.amount)-_ap_allocated(db,inv.id)); days=(as_of-inv.due_date).days
        bucket='current' if days<=0 else ('1_30' if days<=30 else ('31_60' if days<=60 else ('61_90' if days<=90 else 'over_90')))
        if outstanding: buckets[bucket]+=outstanding; details.append({'invoice_id':inv.id,'supplier_id':inv.supplier_id,'invoice_number':inv.invoice_number,'due_date':inv.due_date.isoformat(),'days_past_due':max(0,days),'outstanding':str(outstanding),'bucket':bucket,'currency':inv.currency})
    return {'as_of':as_of.isoformat(),'currency':'EGP','buckets':{k:str(v.quantize(Decimal('0.01'))) for k,v in buckets.items()},'total_outstanding':str(sum(buckets.values(),Decimal('0')).quantize(Decimal('0.01'))),'invoices':details}


# Supplier statement reconciliation v3.6.0. Imported statement lines are matched
# against the immutable supplier payable subledger; no accounting entries are created.
def _supplier_statement_dict(db:Session, statement:SupplierStatement):
    lines=db.scalars(select(SupplierStatementLine).where(SupplierStatementLine.statement_id==statement.id).order_by(SupplierStatementLine.line_number)).all()
    matched=sum(1 for x in lines if x.match_status=='MATCHED')
    return {'id':statement.id,'supplier_id':statement.supplier_id,'statement_reference':statement.statement_reference,'statement_date':statement.statement_date.isoformat(),'opening_balance':str(statement.opening_balance),'closing_balance':str(statement.closing_balance),'currency':statement.currency,'status':statement.status,'line_count':len(lines),'matched_count':matched,'unmatched_count':sum(1 for x in lines if x.match_status=='UNMATCHED'),'variance_count':sum(1 for x in lines if x.match_status=='VARIANCE'),'lines':[{'id':x.id,'line_number':x.line_number,'external_reference':x.external_reference,'transaction_date':x.transaction_date.isoformat(),'description':x.description,'amount':str(x.amount),'match_status':x.match_status,'variance':str(x.variance),'matched_payable_entry_id':x.matched_payable_entry_id} for x in lines]}

@app.post('/api/v1/supplier-statements',status_code=201)
async def import_supplier_statement(request:Request,db:Session=Depends(get_db)):
    data=await request.json()
    try:
        tenant_id=int(data['tenant_id']); branch_id=int(data['branch_id']); supplier_id=int(data['supplier_id']); ref=str(data['statement_reference']).strip(); stmt_date=date.fromisoformat(data['statement_date']); opening=Decimal(str(data.get('opening_balance','0'))).quantize(Decimal('0.01')); closing=Decimal(str(data['closing_balance'])).quantize(Decimal('0.01')); currency=str(data.get('currency','EGP')).upper(); raw_lines=data['lines']
        if not ref or not isinstance(raw_lines,list) or not raw_lines or len(raw_lines)>1000 or len(currency)!=3: raise ValueError()
    except Exception: raise HTTPException(422,'Valid supplier, statement reference/date, balances, currency and 1-1000 lines are required')
    _ap_scope(request,tenant_id,branch_id); actor=_ap_actor(request)
    supplier=db.get(Supplier,supplier_id)
    if not supplier or supplier.tenant_id!=tenant_id: raise HTTPException(404,'Supplier not found')
    if db.scalar(select(SupplierStatement).where(SupplierStatement.tenant_id==tenant_id,SupplierStatement.supplier_id==supplier_id,SupplierStatement.statement_reference==ref)): raise HTTPException(409,'Statement reference already imported')
    stmt=SupplierStatement(tenant_id=tenant_id,branch_id=branch_id,supplier_id=supplier_id,statement_reference=ref,statement_date=stmt_date,opening_balance=opening,closing_balance=closing,currency=currency,status='IMPORTED')
    db.add(stmt); db.flush()
    seen=set()
    try:
        for i,line in enumerate(raw_lines,1):
            external=str(line['external_reference']).strip(); amount=Decimal(str(line['amount'])).quantize(Decimal('0.01')); txdate=date.fromisoformat(line['transaction_date'])
            if not external or external in seen: raise ValueError('Each line needs a unique external_reference')
            seen.add(external)
            db.add(SupplierStatementLine(statement_id=stmt.id,line_number=int(line.get('line_number',i)),external_reference=external,transaction_date=txdate,description=str(line.get('description',''))[:500],amount=amount,match_status='UNMATCHED',variance=0))
    except Exception as exc:
        db.rollback(); raise HTTPException(422,str(exc) if str(exc) else 'Invalid statement line')
    db.commit(); db.refresh(stmt); return _supplier_statement_dict(db,stmt)

@app.get('/api/v1/supplier-statements')
def list_supplier_statements(tenant_id:int,branch_id:int,supplier_id:int|None=None,db:Session=Depends(get_db)):
    q=select(SupplierStatement).where(SupplierStatement.tenant_id==tenant_id,SupplierStatement.branch_id==branch_id)
    if supplier_id is not None:q=q.where(SupplierStatement.supplier_id==supplier_id)
    rows=db.scalars(q.order_by(SupplierStatement.statement_date.desc(),SupplierStatement.id.desc()).limit(200)).all()
    return [_supplier_statement_dict(db,x) for x in rows]

@app.post('/api/v1/supplier-statements/{statement_id}/reconcile')
def reconcile_supplier_statement(statement_id:int,request:Request,db:Session=Depends(get_db)):
    statement=db.get(SupplierStatement,statement_id)
    if not statement: raise HTTPException(404,'Supplier statement not found')
    _ap_scope(request,statement.tenant_id,statement.branch_id); _ap_actor(request)
    lines=db.scalars(select(SupplierStatementLine).where(SupplierStatementLine.statement_id==statement.id).order_by(SupplierStatementLine.line_number).with_for_update()).all()
    for line in lines:
        if line.match_status=='MATCHED': continue
        inv=db.scalar(select(SupplierInvoice).where(SupplierInvoice.tenant_id==statement.tenant_id,SupplierInvoice.branch_id==statement.branch_id,SupplierInvoice.supplier_id==statement.supplier_id,SupplierInvoice.invoice_number==line.external_reference))
        payment=db.scalar(select(SupplierPayment).where(SupplierPayment.tenant_id==statement.tenant_id,SupplierPayment.branch_id==statement.branch_id,SupplierPayment.supplier_id==statement.supplier_id,SupplierPayment.payment_reference==line.external_reference,SupplierPayment.status=='APPROVED'))
        credit=db.scalar(select(SupplierCreditNote).where(SupplierCreditNote.tenant_id==statement.tenant_id,SupplierCreditNote.branch_id==statement.branch_id,SupplierCreditNote.supplier_id==statement.supplier_id,SupplierCreditNote.credit_note_number==line.external_reference,SupplierCreditNote.status=='APPROVED'))
        source_type=source_id=None
        if inv: source_type,source_id='SUPPLIER_INVOICE',str(inv.id)
        elif payment: source_type,source_id='SUPPLIER_PAYMENT',str(payment.id)
        elif credit: source_type,source_id='SUPPLIER_CREDIT_NOTE',str(credit.id)
        if not source_type:
            line.match_status='UNMATCHED'; line.variance=0; continue
        entry=db.scalar(select(SupplierPayableEntry).where(SupplierPayableEntry.tenant_id==statement.tenant_id,SupplierPayableEntry.branch_id==statement.branch_id,SupplierPayableEntry.supplier_id==statement.supplier_id,SupplierPayableEntry.source_type==source_type,SupplierPayableEntry.source_id==source_id,SupplierPayableEntry.currency==statement.currency))
        if not entry:
            line.match_status='UNMATCHED'; line.variance=0
        elif Decimal(entry.amount)==Decimal(line.amount):
            line.match_status='MATCHED'; line.matched_payable_entry_id=entry.id; line.variance=0
        else:
            line.match_status='VARIANCE'; line.variance=(Decimal(line.amount)-Decimal(entry.amount)).quantize(Decimal('0.01'))
    db.flush()
    matched=sum(1 for x in lines if x.match_status=='MATCHED'); variances=sum(1 for x in lines if x.match_status=='VARIANCE'); unmatched=sum(1 for x in lines if x.match_status=='UNMATCHED')
    movement=sum((Decimal(x.amount) for x in lines),Decimal('0')).quantize(Decimal('0.01'))
    balance_variance=(Decimal(statement.opening_balance)+movement-Decimal(statement.closing_balance)).quantize(Decimal('0.01'))
    statement.status='RECONCILED' if matched==len(lines) and not variances and balance_variance==0 else ('VARIANCE' if variances or balance_variance!=0 else 'PARTIAL')
    db.commit(); db.refresh(statement)
    result=_supplier_statement_dict(db,statement); result.update({'balance_variance':str(balance_variance),'matched_count':matched,'unmatched_count':unmatched,'variance_count':variances,'message':'Statement lines matched to the supplier payable ledger; unmatched lines require review.'})
    return result

@app.get('/api/v1/suppliers')
def list_suppliers(tenant_id:int,active:bool|None=None,search:str|None=None,db:Session=Depends(get_db)):
    q=select(Supplier).where(Supplier.tenant_id==tenant_id).order_by(Supplier.name.asc())
    if active is not None:q=q.where(Supplier.active==active)
    if search:
        term=f"%{search.strip()}%"
        q=q.where((Supplier.name.ilike(term))|(Supplier.code.ilike(term))|(Supplier.email.ilike(term))|(Supplier.tax_registration_number.ilike(term))|(Supplier.commercial_registration_number.ilike(term)))
    return [_supplier_dict(x) for x in db.scalars(q.limit(500)).all()]

@app.patch('/api/v1/suppliers/{supplier_id}')
async def update_supplier(supplier_id:int,request:Request,db:Session=Depends(get_db)):
    data=await request.json(); actor=_ap_actor(request)
    try: tenant_id=int(data['tenant_id'])
    except Exception: raise HTTPException(422,'tenant_id is required')
    if actor and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Supplier not found')
    row=db.scalar(select(Supplier).where(Supplier.id==supplier_id,Supplier.tenant_id==tenant_id).with_for_update())
    if not row: raise HTTPException(404,'Supplier not found')
    limits={'name':160,'code':40,'contact_name':160,'email':254,'phone':40,'website':255,'billing_address':1000,'shipping_address':1000,'tax_registration_number':80,'commercial_registration_number':80,'notes':1000}
    for field,limit in limits.items():
        if field in data:
            value=data[field]
            value=str(value).strip() if value is not None else None
            if value=='' : value=None
            if value is not None and len(value)>limit: raise HTTPException(422,f'{field} exceeds {limit} characters')
            if field in ('name','code') and not value: raise HTTPException(422,f'{field} is required')
            if field=='code' and db.scalar(select(Supplier).where(Supplier.tenant_id==tenant_id,Supplier.code==value,Supplier.id!=supplier_id)): raise HTTPException(409,'Supplier code already exists')
            if field=='tax_registration_number' and value and db.scalar(select(Supplier).where(Supplier.tenant_id==tenant_id,Supplier.tax_registration_number==value,Supplier.id!=supplier_id)): raise HTTPException(409,'Tax registration number already exists for this tenant')
            if field=='email' and value and ('@' not in value or value.startswith('@') or value.endswith('@')): raise HTTPException(422,'Supplier email is invalid')
            if field=='website' and value and not value.lower().startswith(('https://','http://')): raise HTTPException(422,'Supplier website must start with http:// or https://')
            setattr(row,field,value)
    if 'payment_terms_days' in data:
        try: days=int(data['payment_terms_days'])
        except Exception: raise HTTPException(422,'payment_terms_days must be an integer from 0 to 365')
        if not 0<=days<=365: raise HTTPException(422,'payment_terms_days must be an integer from 0 to 365')
        row.payment_terms_days=days; row.payment_terms_confirmed=True
    if 'default_currency' in data:
        currency=str(data['default_currency']).upper()
        if len(currency)!=3 or not currency.isalpha(): raise HTTPException(422,'default_currency must be a 3-letter code')
        row.default_currency=currency
    if 'tax_country_code' in data:
        country=str(data['tax_country_code']).upper()
        if len(country)!=2 or not country.isalpha(): raise HTTPException(422,'tax_country_code must be a 2-letter code')
        row.tax_country_code=country
    if 'preferred_payment_method' in data:
        method=str(data['preferred_payment_method']).upper()
        if method not in ('BANK_TRANSFER','CASH','CHEQUE','CARD','OTHER'): raise HTTPException(422,'preferred_payment_method is invalid')
        row.preferred_payment_method=method
    if 'credit_limit' in data:
        try: limit=Decimal(str(data['credit_limit']))
        except Exception: raise HTTPException(422,'credit_limit must be a non-negative amount')
        if limit<0: raise HTTPException(422,'credit_limit must be a non-negative amount')
        row.credit_limit=limit.quantize(Decimal('0.01'))
    if 'lead_time_days' in data:
        try: lead=int(data['lead_time_days'])
        except Exception: raise HTTPException(422,'lead_time_days must be between 0 and 365')
        if not 0<=lead<=365: raise HTTPException(422,'lead_time_days must be between 0 and 365')
        row.lead_time_days=lead; row.lead_time_confirmed=True
    if 'active' in data: row.active=bool(data['active'])
    if 'bank_details' in data:
        row.bank_details_encrypted=_supplier_bank_encrypt(data['bank_details'])
        row.bank_details_verified_at=None; row.bank_details_verified_by_user_id=None
    db.commit();db.refresh(row);return _supplier_dict(row)

def _contains_sensitive_bank_key(value):
    forbidden={'accountnumber','iban','swiftbic','password','routingnumber','bankaccountnumber'}
    if isinstance(value,dict):
        for key,child in value.items():
            normalized=''.join(ch for ch in str(key).lower() if ch.isalnum())
            if normalized in forbidden or _contains_sensitive_bank_key(child): return True
    elif isinstance(value,list):
        return any(_contains_sensitive_bank_key(item) for item in value)
    return False

@app.post('/api/v1/suppliers/{supplier_id}/submissions',status_code=201)
async def submit_supplier_data(supplier_id:int,request:Request,db:Session=Depends(get_db)):
    data=await request.json()
    try: tenant_id=int(data.get('tenant_id',0))
    except Exception: raise HTTPException(422,'tenant_id is required')
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Supplier not found')
    supplier=db.scalar(select(Supplier).where(Supplier.id==supplier_id,Supplier.tenant_id==tenant_id))
    if not supplier: raise HTTPException(404,'Supplier not found')
    category=str(data.get('category','')).strip().upper()
    allowed={'CONTACTS','TAX_IDENTITY','COMMERCIAL_REGISTRATION','BANK_DETAILS','PAYMENT_TERMS_PROPOSAL','DELIVERY_LEAD_TIME','COMPLIANCE_DOCUMENT','OTHER'}
    if category not in allowed: raise HTTPException(422,'Unsupported supplier submission category')
    submitted=data.get('submitted_data')
    if not isinstance(submitted,dict) or not submitted: raise HTTPException(422,'submitted_data must be a non-empty object')
    if len(json.dumps(submitted,default=str))>12000: raise HTTPException(413,'Supplier submission is too large')
    # Never accept raw banking credentials in the general-purpose JSON submission table.
    if _contains_sensitive_bank_key(submitted):
        raise HTTPException(422,'Do not submit raw bank credentials or passwords in supplier submissions; use the encrypted bank-instructions workflow')
    prior=db.scalar(select(func.max(SupplierDataSubmission.version)).where(SupplierDataSubmission.tenant_id==tenant_id,SupplierDataSubmission.supplier_id==supplier_id,SupplierDataSubmission.category==category)) or 0
    row=SupplierDataSubmission(tenant_id=tenant_id,supplier_id=supplier_id,category=category,submitted_data=submitted,source='SUPPLIER',submitter_user_id=actor.get('user_id'),submitter_role=actor.get('role','UNKNOWN'),status='PENDING',version=int(prior)+1)
    db.add(row);db.commit();db.refresh(row)
    return _supplier_submission_dict(row)

def _supplier_submission_dict(row):
    return {'id':row.id,'tenant_id':row.tenant_id,'supplier_id':row.supplier_id,'category':row.category,'submitted_data':row.submitted_data,'source':row.source,'submitter_user_id':row.submitter_user_id,'submitter_role':row.submitter_role,'status':row.status,'review_note':row.review_note,'reviewer_user_id':row.reviewer_user_id,'reviewed_at':row.reviewed_at.isoformat() if row.reviewed_at else None,'version':row.version,'applied_at':row.applied_at.isoformat() if row.applied_at else None,'applied_by_user_id':row.applied_by_user_id,'applied_fields':row.applied_fields,'created_at':row.created_at.isoformat()}

@app.get('/api/v1/supplier-data-submissions')
def list_supplier_data_submissions(request:Request,tenant_id:int,supplier_id:int|None=None,status:str|None=None,db:Session=Depends(get_db)):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Supplier submissions not found')
    q=select(SupplierDataSubmission).where(SupplierDataSubmission.tenant_id==tenant_id)
    if supplier_id is not None:q=q.where(SupplierDataSubmission.supplier_id==supplier_id)
    if status:q=q.where(SupplierDataSubmission.status==status.upper())
    rows=db.scalars(q.order_by(SupplierDataSubmission.created_at.desc(),SupplierDataSubmission.id.desc()).limit(500)).all()
    return [_supplier_submission_dict(x) for x in rows]

@app.post('/api/v1/supplier-data-submissions/{submission_id}/review')
async def review_supplier_data_submission(submission_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request)
    data=await request.json()
    decision=str(data.get('decision','')).upper()
    note=str(data.get('note','')).strip()
    if decision not in ('APPROVE','REJECT'): raise HTTPException(422,'decision must be APPROVE or REJECT')
    if decision=='REJECT' and not note: raise HTTPException(422,'A rejection reason is required')
    if len(note)>1000: raise HTTPException(422,'Review note exceeds 1000 characters')
    row=db.scalar(select(SupplierDataSubmission).where(SupplierDataSubmission.id==submission_id).with_for_update())
    if not row: raise HTTPException(404,'Supplier submission not found')
    if actor and actor.get('tenant_id')!=row.tenant_id: raise HTTPException(404,'Supplier submission not found')
    if row.status!='PENDING': raise HTTPException(409,'Only pending submissions can be reviewed')
    row.status='APPROVED' if decision=='APPROVE' else 'REJECTED'
    row.review_note=note or None
    row.reviewer_user_id=actor.get('user_id')
    row.reviewed_at=utcnow()
    db.commit();db.refresh(row)
    return {'submission':_supplier_submission_dict(row),'applied_to_supplier_master':False,'message':'Decision recorded. Supplier master data is not changed automatically; an authorized owner must explicitly apply verified values.'}

@app.get('/api/v1/supplier-completion-queue')
def supplier_completion_queue(request:Request,tenant_id:int,db:Session=Depends(get_db)):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Supplier queue not found')
    suppliers=db.scalars(select(Supplier).where(Supplier.tenant_id==tenant_id).order_by(Supplier.name)).all()
    result=[]
    fields=[
      ('PRIMARY_CONTACT','Primary contact',lambda s:bool(s.contact_name and (s.email or s.phone)),'NORMAL'),
      ('TAX_IDENTITY','Tax registration',lambda s:bool(s.tax_registration_number),'HIGH'),
      ('COMMERCIAL_REGISTRATION','Commercial registration',lambda s:bool(s.commercial_registration_number),'NORMAL'),
      ('BILLING_ADDRESS','Billing address',lambda s:bool(s.billing_address),'NORMAL'),
      ('DELIVERY_ADDRESS','Delivery address',lambda s:bool(s.shipping_address),'NORMAL'),
      ('BANK_DETAILS','Verified bank instructions',lambda s:bool(s.bank_details_encrypted and s.bank_details_verified_at),'CRITICAL'),
      ('PAYMENT_TERMS','Owner-confirmed payment terms',lambda s:bool(s.payment_terms_confirmed),'NORMAL'),
      ('LEAD_TIME','Owner-confirmed delivery lead time',lambda s:bool(s.lead_time_confirmed),'NORMAL'),
    ]
    for supplier in suppliers:
        tasks=[]
        for category,label,present,priority in fields:
            latest=db.scalar(select(SupplierDataSubmission).where(SupplierDataSubmission.tenant_id==tenant_id,SupplierDataSubmission.supplier_id==supplier.id,SupplierDataSubmission.category==category).order_by(SupplierDataSubmission.version.desc()).limit(1))
            if latest and latest.status=='PENDING': status='PENDING_REVIEW'
            elif latest and latest.status=='REJECTED': status='REJECTED'
            elif latest and latest.status=='APPROVED' and not latest.applied_at: status='APPROVED_NOT_APPLIED'
            elif latest and latest.status=='APPROVED' and latest.applied_at: status='APPLIED'
            elif present(supplier): status='ON_FILE_OWNER_CONFIRMATION'
            else: status='NOT_PROVIDED'
            if category=='BANK_DETAILS' and supplier.bank_details_encrypted and not supplier.bank_details_verified_at and not latest: status='OWNER_VERIFICATION_REQUIRED'
            if category=='PRIMARY_CONTACT' and db.scalar(select(SupplierContact.id).where(SupplierContact.tenant_id==tenant_id,SupplierContact.supplier_id==supplier.id,SupplierContact.is_primary.is_(True),SupplierContact.active.is_(True))): status='ON_FILE_OWNER_CONFIRMATION'
            if status not in ('ON_FILE_OWNER_CONFIRMATION','APPLIED'):
                tasks.append({'category':category,'label':label,'priority':priority,'status':status,'submission_id':latest.id if latest else None})
        docs=db.scalars(select(SupplierDocument).where(SupplierDocument.tenant_id==tenant_id,SupplierDocument.supplier_id==supplier.id)).all()
        for doc in docs:
            days_left=(doc.expiry_date-date.today()).days if doc.expiry_date else None
            if doc.status=='PENDING' or doc.status=='REJECTED' or (days_left is not None and days_left<=30):
                doc_status='PENDING_REVIEW' if doc.status=='PENDING' else ('REJECTED' if doc.status=='REJECTED' else ('EXPIRED' if days_left is not None and days_left<0 else 'EXPIRING'))
                tasks.append({'category':'DOCUMENT:'+doc.document_type,'label':doc.document_name,'priority':'HIGH','status':doc_status,'document_id':doc.id})
        result.append({'supplier_id':supplier.id,'supplier_name':supplier.name,'supplier_code':supplier.code,'active':supplier.active,'tasks':tasks,'open_task_count':len(tasks)})
    return result

@app.get('/api/v1/suppliers/{supplier_id}/summary')
def supplier_summary(supplier_id:int,tenant_id:int,branch_id:int,request:Request,db:Session=Depends(get_db)):
    _ap_scope(request,tenant_id,branch_id)
    supplier=db.scalar(select(Supplier).where(Supplier.id==supplier_id,Supplier.tenant_id==tenant_id))
    if not supplier: raise HTTPException(404,'Supplier not found')
    invoices=db.scalars(select(SupplierInvoice).where(SupplierInvoice.tenant_id==tenant_id,SupplierInvoice.branch_id==branch_id,SupplierInvoice.supplier_id==supplier_id)).all()
    payments=db.scalars(select(SupplierPayment).where(SupplierPayment.tenant_id==tenant_id,SupplierPayment.branch_id==branch_id,SupplierPayment.supplier_id==supplier_id)).all()
    credits=db.scalars(select(SupplierCreditNote).where(SupplierCreditNote.tenant_id==tenant_id,SupplierCreditNote.branch_id==branch_id,SupplierCreditNote.supplier_id==supplier_id)).all()
    orders=db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id==tenant_id,PurchaseOrder.branch_id==branch_id,PurchaseOrder.supplier_id==supplier_id)).all()
    returns=db.scalars(select(SupplierReturn).where(SupplierReturn.tenant_id==tenant_id,SupplierReturn.branch_id==branch_id,SupplierReturn.supplier_id==supplier_id)).all()
    currencies={}
    payable_entries=db.scalars(select(SupplierPayableEntry).where(SupplierPayableEntry.tenant_id==tenant_id,SupplierPayableEntry.branch_id==branch_id,SupplierPayableEntry.supplier_id==supplier_id)).all()
    for entry in payable_entries:
        currencies.setdefault(entry.currency,Decimal('0'));currencies[entry.currency]+=Decimal(entry.amount)
    return {'supplier':_supplier_dict(supplier),'branch_id':branch_id,'invoice_count':len(invoices),'open_invoice_count':sum(1 for i in invoices if Decimal(i.amount)-_ap_allocated(db,i.id)>0),'pending_payment_count':sum(1 for p in payments if p.status=='PENDING'),'pending_credit_note_count':sum(1 for c in credits if c.status=='PENDING'),'purchase_order_count':len(orders),'return_count':len(returns),'outstanding_by_currency':{k:str(v.quantize(Decimal('0.01'))) for k,v in currencies.items()}}


# Supplier governance v3.9.0: explicit master-data application, contacts, document register and bank verification.
def _supplier_scope(request:Request,tenant_id:int,supplier_id:int,db:Session):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Supplier not found')
    supplier=db.scalar(select(Supplier).where(Supplier.id==supplier_id,Supplier.tenant_id==tenant_id))
    if not supplier: raise HTTPException(404,'Supplier not found')
    return supplier

@app.post('/api/v1/suppliers/{supplier_id}/submissions/{submission_id}/apply')
async def apply_approved_supplier_submission(supplier_id:int,submission_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); data=await request.json()
    try: tenant_id=int(data.get('tenant_id',0))
    except Exception: raise HTTPException(422,'tenant_id is required')
    supplier=_supplier_scope(request,tenant_id,supplier_id,db)
    row=db.scalar(select(SupplierDataSubmission).where(SupplierDataSubmission.id==submission_id,SupplierDataSubmission.tenant_id==tenant_id,SupplierDataSubmission.supplier_id==supplier_id).with_for_update())
    if not row: raise HTTPException(404,'Supplier submission not found')
    if row.status!='APPROVED': raise HTTPException(409,'Only approved submissions may be applied')
    if row.applied_at: raise HTTPException(409,'This approved submission has already been applied')
    d=row.submitted_data if isinstance(row.submitted_data,dict) else {}
    applied=[]
    if row.category=='TAX_IDENTITY':
        value=str(d.get('tax_registration_number','')).strip()
        if not value or len(value)>80: raise HTTPException(422,'Approved submission must contain a tax_registration_number of 1-80 characters')
        conflict=db.scalar(select(Supplier).where(Supplier.tenant_id==tenant_id,Supplier.tax_registration_number==value,Supplier.id!=supplier_id))
        if conflict: raise HTTPException(409,'Tax registration number already belongs to another supplier')
        supplier.tax_registration_number=value; applied=['tax_registration_number']
    elif row.category=='COMMERCIAL_REGISTRATION':
        value=str(d.get('commercial_registration_number','')).strip()
        if not value or len(value)>80: raise HTTPException(422,'Approved submission must contain a commercial_registration_number of 1-80 characters')
        supplier.commercial_registration_number=value; applied=['commercial_registration_number']
    elif row.category=='PAYMENT_TERMS_PROPOSAL':
        if 'payment_terms_days' not in d: raise HTTPException(422,'Approved submission has no payment_terms_days')
        try: days=int(d['payment_terms_days'])
        except Exception: raise HTTPException(422,'payment_terms_days must be an integer from 0 to 365')
        if not 0<=days<=365: raise HTTPException(422,'payment_terms_days must be from 0 to 365')
        supplier.payment_terms_days=days; supplier.payment_terms_confirmed=True; applied=['payment_terms_days']
    elif row.category=='DELIVERY_LEAD_TIME':
        if 'lead_time_days' not in d: raise HTTPException(422,'Approved submission has no lead_time_days')
        try: days=int(d['lead_time_days'])
        except Exception: raise HTTPException(422,'lead_time_days must be an integer from 0 to 365')
        if not 0<=days<=365: raise HTTPException(422,'lead_time_days must be from 0 to 365')
        supplier.lead_time_days=days; supplier.lead_time_confirmed=True; applied=['lead_time_days']
    elif row.category=='CONTACTS':
        name=str(d.get('contact_name','')).strip()
        if not name or len(name)>160: raise HTTPException(422,'Approved submission must contain a contact_name of 1-160 characters')
        if d.get('email') is not None:
            email=str(d['email']).strip()
            if email and ('@' not in email or len(email)>254): raise HTTPException(422,'Approved contact email is invalid')
        if d.get('phone') is not None and len(str(d['phone']).strip())>40: raise HTTPException(422,'Approved contact phone exceeds 40 characters')
        supplier.contact_name=name
        if d.get('email') is not None: supplier.email=str(d['email']).strip() or None
        if d.get('phone') is not None: supplier.phone=str(d['phone']).strip() or None
        applied=['contact_name']+(['email'] if 'email' in d else [])+(['phone'] if 'phone' in d else [])
    else:
        raise HTTPException(409,'This category must be completed through its dedicated secure workflow; it cannot be copied to supplier master data')
    row.applied_at=utcnow(); row.applied_by_user_id=actor.get('user_id'); row.applied_fields=applied
    db.commit();db.refresh(supplier)
    return {'supplier':_supplier_dict(supplier),'submission_id':row.id,'applied_fields':applied,'applied_by_user_id':actor.get('user_id'),'message':'Approved values explicitly applied by an authorized manager/admin; submission history remains immutable.'}

@app.post('/api/v1/suppliers/{supplier_id}/bank-verification')
async def verify_supplier_bank_details(supplier_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); data=await request.json()
    try: tenant_id=int(data.get('tenant_id',0))
    except Exception: raise HTTPException(422,'tenant_id is required')
    supplier=_supplier_scope(request,tenant_id,supplier_id,db)
    action=str(data.get('action','VERIFY')).upper(); note=str(data.get('note','')).strip()
    if action not in ('VERIFY','REVOKE'): raise HTTPException(422,'action must be VERIFY or REVOKE')
    if action=='VERIFY':
        if not supplier.bank_details_encrypted: raise HTTPException(409,'Bank instructions must be configured before verification')
        if len(note)<8: raise HTTPException(422,'Record the independent verification method/reference (at least 8 characters)')
        supplier.bank_details_verified_at=utcnow(); supplier.bank_details_verified_by_user_id=actor.get('user_id')
    else:
        supplier.bank_details_verified_at=None; supplier.bank_details_verified_by_user_id=None
        if not note: raise HTTPException(422,'A reason is required to revoke bank verification')
    db.commit();db.refresh(supplier)
    return {'supplier_id':supplier.id,'bank_details_verified':bool(supplier.bank_details_verified_at),'verified_at':supplier.bank_details_verified_at.isoformat() if supplier.bank_details_verified_at else None,'verified_by_user_id':supplier.bank_details_verified_by_user_id,'note':note,'message':'Verification state updated. Changing bank instructions automatically revokes this verification.'}

@app.get('/api/v1/suppliers/{supplier_id}/contacts')
def list_supplier_contacts(supplier_id:int,tenant_id:int,request:Request,db:Session=Depends(get_db)):
    _supplier_scope(request,tenant_id,supplier_id,db)
    rows=db.scalars(select(SupplierContact).where(SupplierContact.tenant_id==tenant_id,SupplierContact.supplier_id==supplier_id).order_by(SupplierContact.is_primary.desc(),SupplierContact.full_name)).all()
    return [{'id':x.id,'full_name':x.full_name,'job_title':x.job_title,'email':x.email,'phone':x.phone,'is_primary':x.is_primary,'active':x.active} for x in rows]

@app.post('/api/v1/suppliers/{supplier_id}/contacts',status_code=201)
async def create_supplier_contact(supplier_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); d=await request.json()
    try: tenant_id=int(d.get('tenant_id',0)); name=str(d.get('full_name','')).strip()
    except Exception: raise HTTPException(422,'tenant_id and full_name are required')
    _supplier_scope(request,tenant_id,supplier_id,db)
    email=str(d.get('email','')).strip().lower() or None; phone=str(d.get('phone','')).strip() or None
    if not name or len(name)>160 or not (email or phone): raise HTTPException(422,'Contact name and at least email or phone are required')
    if email and ('@' not in email or len(email)>254): raise HTTPException(422,'Contact email is invalid')
    if email and db.scalar(select(SupplierContact).where(SupplierContact.supplier_id==supplier_id,SupplierContact.email==email)): raise HTTPException(409,'Contact email already exists for this supplier')
    primary=bool(d.get('is_primary',False))
    if primary:
        for old in db.scalars(select(SupplierContact).where(SupplierContact.supplier_id==supplier_id,SupplierContact.is_primary.is_(True))): old.is_primary=False
    row=SupplierContact(tenant_id=tenant_id,supplier_id=supplier_id,full_name=name,job_title=str(d.get('job_title','')).strip()[:100] or None,email=email,phone=phone,is_primary=primary)
    db.add(row);db.commit();db.refresh(row)
    return {'id':row.id,'full_name':row.full_name,'job_title':row.job_title,'email':row.email,'phone':row.phone,'is_primary':row.is_primary,'active':row.active,'created_by_user_id':actor.get('user_id')}

@app.patch('/api/v1/suppliers/{supplier_id}/contacts/{contact_id}')
async def update_supplier_contact(supplier_id:int,contact_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); d=await request.json()
    try: tenant_id=int(d.get('tenant_id',0))
    except Exception: raise HTTPException(422,'tenant_id is required')
    _supplier_scope(request,tenant_id,supplier_id,db)
    row=db.scalar(select(SupplierContact).where(SupplierContact.id==contact_id,SupplierContact.tenant_id==tenant_id,SupplierContact.supplier_id==supplier_id).with_for_update())
    if not row: raise HTTPException(404,'Supplier contact not found')
    if 'full_name' in d:
        name=str(d['full_name']).strip()
        if not name or len(name)>160: raise HTTPException(422,'full_name must contain 1-160 characters')
        row.full_name=name
    if 'job_title' in d: row.job_title=str(d['job_title']).strip()[:100] or None
    if 'email' in d:
        email=str(d['email']).strip().lower() or None
        if email and ('@' not in email or len(email)>254): raise HTTPException(422,'Contact email is invalid')
        if email and db.scalar(select(SupplierContact).where(SupplierContact.supplier_id==supplier_id,SupplierContact.email==email,SupplierContact.id!=contact_id)): raise HTTPException(409,'Contact email already exists for this supplier')
        row.email=email
    if 'phone' in d: row.phone=str(d['phone']).strip()[:40] or None
    if 'active' in d: row.active=bool(d['active'])
    if 'is_primary' in d and bool(d['is_primary']):
        for old in db.scalars(select(SupplierContact).where(SupplierContact.supplier_id==supplier_id,SupplierContact.id!=contact_id,SupplierContact.is_primary.is_(True))): old.is_primary=False
        row.is_primary=True
    if not row.email and not row.phone: raise HTTPException(422,'At least one contact channel (email or phone) is required')
    db.commit();db.refresh(row)
    return {'id':row.id,'full_name':row.full_name,'job_title':row.job_title,'email':row.email,'phone':row.phone,'is_primary':row.is_primary,'active':row.active,'updated_by_user_id':actor.get('user_id')}

@app.post('/api/v1/suppliers/{supplier_id}/documents',status_code=201)
async def register_supplier_document(supplier_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); d=await request.json()
    try:
        tenant_id=int(d.get('tenant_id',0)); doc_type=str(d['document_type']).strip().upper(); name=str(d['document_name']).strip(); ref=str(d['document_reference']).strip()
        issue=date.fromisoformat(d['issue_date']) if d.get('issue_date') else None
        expiry=date.fromisoformat(d['expiry_date']) if d.get('expiry_date') else None
    except Exception: raise HTTPException(422,'tenant_id, document_type, document_name and document_reference are required; dates must be ISO format')
    _supplier_scope(request,tenant_id,supplier_id,db)
    if not doc_type or len(doc_type)>48 or not name or len(name)>180 or not ref or len(ref)>100: raise HTTPException(422,'Document metadata exceeds allowed lengths')
    if issue and expiry and expiry<issue: raise HTTPException(422,'Document expiry date cannot precede issue date')
    if db.scalar(select(SupplierDocument).where(SupplierDocument.tenant_id==tenant_id,SupplierDocument.supplier_id==supplier_id,SupplierDocument.document_type==doc_type,SupplierDocument.document_reference==ref)): raise HTTPException(409,'Document reference already exists for this supplier and type')
    row=SupplierDocument(tenant_id=tenant_id,supplier_id=supplier_id,document_type=doc_type,document_name=name,document_reference=ref,issue_date=issue,expiry_date=expiry,status='PENDING')
    db.add(row);db.commit();db.refresh(row)
    return {'id':row.id,'supplier_id':supplier_id,'document_type':doc_type,'document_name':name,'document_reference':ref,'issue_date':issue.isoformat() if issue else None,'expiry_date':expiry.isoformat() if expiry else None,'status':row.status,'message':'Metadata registered. This endpoint does not upload or store document binaries.'}

@app.get('/api/v1/supplier-documents')
def list_supplier_documents(tenant_id:int,supplier_id:int|None=None,status:str|None=None,request:Request=None,db:Session=Depends(get_db)):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor and actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Supplier documents not found')
    q=select(SupplierDocument).where(SupplierDocument.tenant_id==tenant_id)
    if supplier_id is not None:q=q.where(SupplierDocument.supplier_id==supplier_id)
    if status:q=q.where(SupplierDocument.status==status.upper())
    rows=db.scalars(q.order_by(SupplierDocument.expiry_date.asc().nullslast(),SupplierDocument.id.desc()).limit(500)).all()
    today=date.today()
    return [{'id':x.id,'supplier_id':x.supplier_id,'document_type':x.document_type,'document_name':x.document_name,'document_reference':x.document_reference,'issue_date':x.issue_date.isoformat() if x.issue_date else None,'expiry_date':x.expiry_date.isoformat() if x.expiry_date else None,'status':x.status,'expiry_state':'EXPIRED' if x.expiry_date and x.expiry_date<today else ('EXPIRING' if x.expiry_date and (x.expiry_date-today).days<=30 else 'VALID'),'review_note':x.review_note,'reviewed_at':x.reviewed_at.isoformat() if x.reviewed_at else None} for x in rows]

@app.post('/api/v1/supplier-documents/{document_id}/review')
async def review_supplier_document(document_id:int,request:Request,db:Session=Depends(get_db)):
    actor=_ap_actor(request); d=await request.json(); decision=str(d.get('decision','')).upper(); note=str(d.get('note','')).strip()
    if decision not in ('VERIFY','REJECT'): raise HTTPException(422,'decision must be VERIFY or REJECT')
    if decision=='REJECT' and not note: raise HTTPException(422,'A rejection reason is required')
    row=db.scalar(select(SupplierDocument).where(SupplierDocument.id==document_id).with_for_update())
    if not row: raise HTTPException(404,'Supplier document not found')
    if actor and actor.get('tenant_id')!=row.tenant_id: raise HTTPException(404,'Supplier document not found')
    if row.status!='PENDING': raise HTTPException(409,'Only pending documents can be reviewed')
    row.status='VERIFIED' if decision=='VERIFY' else 'REJECTED';row.review_note=note or None;row.reviewed_by_user_id=actor.get('user_id');row.reviewed_at=utcnow()
    db.commit();db.refresh(row)
    return {'id':row.id,'status':row.status,'reviewed_by_user_id':row.reviewed_by_user_id,'reviewed_at':row.reviewed_at.isoformat(),'note':row.review_note}


# v4.0.0 Inventory Control: count, waste, controlled adjustments, transfers and reversals.
def _inventory_actor(request:Request, tenant_id:int, branch_id:int, *, manager_only:bool=False):
    actor=getattr(request.state,'audit_actor',None) or {}
    if actor:
        if actor.get('tenant_id')!=tenant_id: raise HTTPException(404,'Inventory document not found')
        if actor.get('branch_id') is not None and actor.get('branch_id')!=branch_id: raise HTTPException(403,'Inventory document is outside your branch')
        allowed=('ADMIN','MANAGER') if manager_only else ('ADMIN','MANAGER','INVENTORY')
        if actor.get('role') not in allowed: raise HTTPException(403,'Insufficient inventory operation permission')
    return actor

def _inventory_operation_dict(op:InventoryOperation):
    return {'id':op.id,'tenant_id':op.tenant_id,'branch_id':op.branch_id,'operation_type':op.operation_type,'status':op.status,
            'warehouse_id':op.warehouse_id,'target_warehouse_id':op.target_warehouse_id,'reason':op.reason,
            'lines':op.lines,'reversal_of_id':op.reversal_of_id,'created_by_user_id':op.created_by_user_id,
            'posted_by_user_id':op.posted_by_user_id,'created_at':op.created_at.isoformat() if op.created_at else None,
            'posted_at':op.posted_at.isoformat() if op.posted_at else None}

@app.get('/api/v1/inventory/operations')
def list_inventory_operations(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    rows=db.scalars(select(InventoryOperation).where(InventoryOperation.tenant_id==tenant_id,InventoryOperation.branch_id==branch_id).order_by(InventoryOperation.id.desc()).limit(200)).all()
    return [_inventory_operation_dict(x) for x in rows]

@app.post('/api/v1/inventory/operations',status_code=201)
async def create_inventory_operation(request:Request,db:Session=Depends(get_db)):
    try: data=await request.json()
    except Exception: raise HTTPException(400,'Invalid inventory operation payload')
    try:
        tenant_id=int(data['tenant_id']); branch_id=int(data['branch_id']); warehouse_id=int(data['warehouse_id'])
        kind=str(data['operation_type']).upper(); reason=str(data.get('reason','')).strip(); key=str(data.get('idempotency_key','')).strip()
        target_id=int(data['target_warehouse_id']) if data.get('target_warehouse_id') is not None else None
        raw_lines=data['lines']
    except Exception: raise HTTPException(422,'tenant_id, branch_id, warehouse_id, operation_type, reason, idempotency_key and lines are required')
    actor=_inventory_actor(request,tenant_id,branch_id)
    if kind not in ('COUNT','WASTE','ADJUSTMENT','TRANSFER'): raise HTTPException(422,'operation_type must be COUNT, WASTE, ADJUSTMENT or TRANSFER')
    if not reason or len(reason)>500 or not key or len(key)>128 or not isinstance(raw_lines,list) or not raw_lines: raise HTTPException(422,'Reason, idempotency key and at least one line are required')
    request_hash=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
    existing=db.scalar(select(InventoryOperation).where(InventoryOperation.tenant_id==tenant_id,InventoryOperation.idempotency_key==key))
    if existing:
        if existing.request_hash!=request_hash: raise HTTPException(409,'Idempotency key was already used with a different payload')
        return _inventory_operation_dict(existing)
    branch=db.scalar(select(Branch).where(Branch.id==branch_id,Branch.tenant_id==tenant_id))
    warehouse=db.scalar(select(Warehouse).where(Warehouse.id==warehouse_id,Warehouse.tenant_id==tenant_id,Warehouse.branch_id==branch_id,Warehouse.active==True))
    target=db.scalar(select(Warehouse).where(Warehouse.id==target_id,Warehouse.tenant_id==tenant_id,Warehouse.branch_id==branch_id,Warehouse.active==True)) if target_id else None
    if not branch or not warehouse: raise HTTPException(404,'Branch or source warehouse not found')
    if kind=='TRANSFER' and (not target or target.id==warehouse.id): raise HTTPException(422,'Transfer requires a different active target warehouse in the same branch')
    if kind!='TRANSFER' and target_id is not None: raise HTTPException(422,'Target warehouse is only valid for transfers')
    normalized=[]; seen=set()
    for line in raw_lines:
        try: ingredient_id=int(line['ingredient_id']); ingredient=db.scalar(select(Ingredient).where(Ingredient.id==ingredient_id,Ingredient.tenant_id==tenant_id,Ingredient.active==True))
        except Exception: ingredient=None
        if not ingredient: raise HTTPException(404,'Ingredient not found in tenant')
        if ingredient_id in seen: raise HTTPException(422,'Duplicate ingredient lines are not allowed')
        seen.add(ingredient_id)
        unit=str(line.get('unit') or ingredient.base_unit).strip()
        if unit.casefold()!=ingredient.base_unit.casefold(): raise HTTPException(422,f'Use ingredient base unit {ingredient.base_unit}; conversions must be explicit')
        bal=db.scalar(select(StockBalance).where(StockBalance.tenant_id==tenant_id,StockBalance.branch_id==branch_id,StockBalance.warehouse_id==warehouse_id,StockBalance.ingredient_id==ingredient_id))
        current=Decimal(str(bal.quantity if bal else 0)); avg=Decimal(str(bal.average_cost if bal else 0))
        item={'ingredient_id':ingredient_id,'unit':ingredient.base_unit,'snapshot_quantity':str(current),'snapshot_average_cost':str(avg)}
        try:
            if kind=='COUNT':
                counted=Decimal(str(line['counted_quantity']))
                if counted<0: raise ValueError()
                item['counted_quantity']=str(counted)
            elif kind in ('WASTE','TRANSFER'):
                qty=Decimal(str(line['quantity']))
                if qty<=0: raise ValueError()
                item['quantity']=str(qty)
            else:
                delta=Decimal(str(line['delta']))
                if delta==0: raise ValueError()
                item['delta']=str(delta)
        except Exception: raise HTTPException(422,f'Invalid quantity for ingredient {ingredient_id}')
        normalized.append(item)
    obj=InventoryOperation(tenant_id=tenant_id,branch_id=branch_id,operation_type=kind,status='DRAFT',warehouse_id=warehouse_id,target_warehouse_id=target_id,reason=reason,idempotency_key=key,request_hash=request_hash,lines=normalized,created_by_user_id=actor.get('user_id'))
    db.add(obj)
    try: db.commit()
    except Exception: db.rollback(); raise HTTPException(409,'Duplicate inventory idempotency key')
    db.refresh(obj); return _inventory_operation_dict(obj)

@app.post('/api/v1/inventory/operations/{operation_id}/post')
def post_inventory_operation(operation_id:int,request:Request,db:Session=Depends(get_db)):
    op=db.scalar(select(InventoryOperation).where(InventoryOperation.id==operation_id).with_for_update())
    if not op: raise HTTPException(404,'Inventory operation not found')
    actor=_inventory_actor(request,op.tenant_id,op.branch_id,manager_only=op.operation_type in ('COUNT','ADJUSTMENT','REVERSAL'))
    if op.status=='POSTED': return _inventory_operation_dict(op)
    if op.status!='DRAFT': raise HTTPException(409,'Only draft inventory operations can be posted')
    target_balances={}; updated=[]
    working_lines=[dict(x) for x in op.lines]
    for line in working_lines:
        ingredient=db.scalar(select(Ingredient).where(Ingredient.id==line['ingredient_id'],Ingredient.tenant_id==op.tenant_id,Ingredient.active==True))
        if not ingredient: raise HTTPException(404,'Ingredient no longer active in tenant')
        src=db.scalar(select(StockBalance).where(StockBalance.tenant_id==op.tenant_id,StockBalance.branch_id==op.branch_id,StockBalance.warehouse_id==op.warehouse_id,StockBalance.ingredient_id==ingredient.id).with_for_update())
        if not src:
            src=StockBalance(tenant_id=op.tenant_id,branch_id=op.branch_id,warehouse_id=op.warehouse_id,ingredient_id=ingredient.id,quantity=0,average_cost=0);db.add(src);db.flush()
        old=Decimal(str(src.quantity)); avg=Decimal(str(src.average_cost)); delta=Decimal('0')
        if op.operation_type=='COUNT':
            if old!=Decimal(str(line['snapshot_quantity'])): raise HTTPException(409,f'Stale count for ingredient {ingredient.id}; recount required')
            delta=Decimal(str(line['counted_quantity']))-old
        elif op.operation_type=='WASTE': delta=-Decimal(str(line['quantity']))
        elif op.operation_type=='ADJUSTMENT': delta=Decimal(str(line['delta']))
        elif op.operation_type=='REVERSAL' and op.target_warehouse_id is None: delta=Decimal(str(line['delta']))
        elif op.operation_type=='TRANSFER' or (op.operation_type=='REVERSAL' and op.target_warehouse_id is not None):
            qty=Decimal(str(line['quantity']))
            if old<qty: raise HTTPException(409,f'Insufficient stock for transfer of ingredient {ingredient.id}')
            dst=db.scalar(select(StockBalance).where(StockBalance.tenant_id==op.tenant_id,StockBalance.branch_id==op.branch_id,StockBalance.warehouse_id==op.target_warehouse_id,StockBalance.ingredient_id==ingredient.id).with_for_update())
            if not dst:
                dst=StockBalance(tenant_id=op.tenant_id,branch_id=op.branch_id,warehouse_id=op.target_warehouse_id,ingredient_id=ingredient.id,quantity=0,average_cost=0);db.add(dst);db.flush()
            dest_old=Decimal(str(dst.quantity)); dest_avg=Decimal(str(dst.average_cost)); new_dest=dest_old+qty
            dst.quantity=new_dest; dst.average_cost=((dest_old*dest_avg)+(qty*avg))/new_dest if new_dest else Decimal('0')
            delta=-qty
            db.add(StockLedger(tenant_id=op.tenant_id,branch_id=op.branch_id,warehouse_id=op.target_warehouse_id,ingredient_id=ingredient.id,movement_type='TRANSFER_IN',quantity=qty,unit=ingredient.base_unit,unit_cost=avg,source_type='INV_OP',source_id=str(op.id),source_line_id=f"{ingredient.id}:IN"))
            line['transferred_quantity']=str(qty)
        else: raise HTTPException(409,'Unsupported inventory operation state')
        new=old+delta
        if new<0: raise HTTPException(409,f'Insufficient stock for ingredient {ingredient.id}')
        src.quantity=new
        if new==0: src.average_cost=0
        line['applied_delta']=str(delta)
        movement='WASTE' if op.operation_type=='WASTE' else ('COUNT_GAIN' if delta>0 else 'COUNT_LOSS' if delta<0 else 'COUNT_MATCH') if op.operation_type=='COUNT' else 'ADJUSTMENT' if op.operation_type=='ADJUSTMENT' else 'TRANSFER_OUT' if op.operation_type in ('TRANSFER','REVERSAL') and op.target_warehouse_id is not None else 'REVERSAL'
        db.add(StockLedger(tenant_id=op.tenant_id,branch_id=op.branch_id,warehouse_id=op.warehouse_id,ingredient_id=ingredient.id,movement_type=movement,quantity=delta,unit=ingredient.base_unit,unit_cost=avg,source_type='INV_OP',source_id=str(op.id),source_line_id=f"{ingredient.id}:OUT" if op.target_warehouse_id is not None else str(ingredient.id)))
        updated.append({'ingredient_id':ingredient.id,'delta':str(delta),'balance':str(new),'unit':ingredient.base_unit,'average_cost':str(avg)})
    op.lines=working_lines; op.status='POSTED'; op.posted_by_user_id=actor.get('user_id'); op.posted_at=datetime.now(timezone.utc)
    db.commit(); db.refresh(op)
    return {**_inventory_operation_dict(op),'result_lines':updated}

@app.post('/api/v1/inventory/operations/{operation_id}/reverse',status_code=201)
def reverse_inventory_operation(operation_id:int,request:Request,db:Session=Depends(get_db)):
    original=db.scalar(select(InventoryOperation).where(InventoryOperation.id==operation_id).with_for_update())
    if not original: raise HTTPException(404,'Inventory operation not found')
    actor=_inventory_actor(request,original.tenant_id,original.branch_id,manager_only=True)
    if original.status!='POSTED' or original.operation_type=='REVERSAL': raise HTTPException(409,'Only posted non-reversal operations can be reversed')
    if db.scalar(select(InventoryOperation).where(InventoryOperation.reversal_of_id==original.id)): raise HTTPException(409,'Operation already reversed')
    transfer=original.operation_type=='TRANSFER'
    lines=[]
    for line in original.lines:
        if transfer: lines.append({'ingredient_id':line['ingredient_id'],'unit':line['unit'],'quantity':line['quantity']})
        else: lines.append({'ingredient_id':line['ingredient_id'],'unit':line['unit'],'delta':str(-Decimal(str(line.get('applied_delta','0'))))})
    rev=InventoryOperation(tenant_id=original.tenant_id,branch_id=original.branch_id,operation_type='REVERSAL',status='DRAFT',warehouse_id=original.target_warehouse_id if transfer else original.warehouse_id,target_warehouse_id=original.warehouse_id if transfer else None,reason=f'Reversal of inventory operation #{original.id}',idempotency_key=f'reversal-{original.id}',request_hash=hashlib.sha256(f'reversal:{original.id}'.encode()).hexdigest(),lines=lines,reversal_of_id=original.id,created_by_user_id=actor.get('user_id'))
    db.add(rev);db.commit();db.refresh(rev)
    return _inventory_operation_dict(rev)


# v4.1.0 Cross-branch inventory dispatch and destination receipt.
def _interbranch_dict(x:InterBranchTransfer):
    return {'id':x.id,'tenant_id':x.tenant_id,'source_branch_id':x.source_branch_id,'destination_branch_id':x.destination_branch_id,
            'source_warehouse_id':x.source_warehouse_id,'destination_warehouse_id':x.destination_warehouse_id,'status':x.status,
            'reason':x.reason,'lines':x.lines,'receipt_events':x.receipt_events or [],'created_by_user_id':x.created_by_user_id,'dispatched_by_user_id':x.dispatched_by_user_id,
            'received_by_user_id':x.received_by_user_id,'created_at':x.created_at.isoformat() if x.created_at else None,
            'dispatched_at':x.dispatched_at.isoformat() if x.dispatched_at else None,'received_at':x.received_at.isoformat() if x.received_at else None}

@app.get('/api/v1/inventory/inter-branch-transfers')
def list_interbranch_transfers(tenant_id:int,branch_id:int,db:Session=Depends(get_db)):
    rows=db.scalars(select(InterBranchTransfer).where(InterBranchTransfer.tenant_id==tenant_id,
        (InterBranchTransfer.source_branch_id==branch_id)|(InterBranchTransfer.destination_branch_id==branch_id)).order_by(InterBranchTransfer.id.desc()).limit(200)).all()
    return [_interbranch_dict(x) for x in rows]

@app.post('/api/v1/inventory/inter-branch-transfers',status_code=201)
async def create_interbranch_transfer(request:Request,db:Session=Depends(get_db)):
    try: d=await request.json(); tenant_id=int(d['tenant_id']); source_branch_id=int(d['source_branch_id']); destination_branch_id=int(d['destination_branch_id']); source_warehouse_id=int(d['source_warehouse_id']); destination_warehouse_id=int(d['destination_warehouse_id']); lines=d['lines']; reason=str(d.get('reason','')).strip(); key=str(d.get('idempotency_key','')).strip()
    except Exception: raise HTTPException(422,'Tenant, source/destination branches and warehouses, lines, reason and idempotency key are required')
    actor=_inventory_actor(request,tenant_id,source_branch_id)
    if source_branch_id==destination_branch_id: raise HTTPException(422,'Cross-branch transfer requires two different branches')
    if not reason or len(reason)>500 or not key or len(key)>128 or not isinstance(lines,list) or not lines: raise HTTPException(422,'Reason, idempotency key and at least one line are required')
    request_hash=hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
    existing=db.scalar(select(InterBranchTransfer).where(InterBranchTransfer.tenant_id==tenant_id,InterBranchTransfer.idempotency_key==key))
    if existing:
        if existing.request_hash!=request_hash: raise HTTPException(409,'Idempotency key payload conflict')
        return _interbranch_dict(existing)
    src_branch=db.scalar(select(Branch).where(Branch.id==source_branch_id,Branch.tenant_id==tenant_id,Branch.active==True))
    dst_branch=db.scalar(select(Branch).where(Branch.id==destination_branch_id,Branch.tenant_id==tenant_id,Branch.active==True))
    src_wh=db.scalar(select(Warehouse).where(Warehouse.id==source_warehouse_id,Warehouse.tenant_id==tenant_id,Warehouse.branch_id==source_branch_id,Warehouse.active==True))
    dst_wh=db.scalar(select(Warehouse).where(Warehouse.id==destination_warehouse_id,Warehouse.tenant_id==tenant_id,Warehouse.branch_id==destination_branch_id,Warehouse.active==True))
    if not src_branch or not dst_branch or not src_wh or not dst_wh: raise HTTPException(404,'Active source/destination branch or warehouse not found in tenant')
    normalized=[]; seen=set()
    for line in lines:
        try:
            iid=int(line['ingredient_id']); qty=Decimal(str(line['quantity'])); ing=db.scalar(select(Ingredient).where(Ingredient.id==iid,Ingredient.tenant_id==tenant_id,Ingredient.active==True))
        except Exception: ing=None; qty=Decimal('0'); iid=-1
        if not ing: raise HTTPException(404,'Ingredient not found in tenant')
        if iid in seen: raise HTTPException(422,'Duplicate ingredient lines are not allowed')
        if qty<=0: raise HTTPException(422,'Transfer quantities must be positive')
        if str(line.get('unit') or ing.base_unit).casefold()!=ing.base_unit.casefold(): raise HTTPException(422,f'Use ingredient base unit {ing.base_unit}')
        bal=db.scalar(select(StockBalance).where(StockBalance.tenant_id==tenant_id,StockBalance.branch_id==source_branch_id,StockBalance.warehouse_id==source_warehouse_id,StockBalance.ingredient_id==iid))
        available=Decimal(str(bal.quantity if bal else 0))
        if available<qty: raise HTTPException(409,f'Insufficient source stock for ingredient {iid}')
        seen.add(iid); normalized.append({'ingredient_id':iid,'unit':ing.base_unit,'quantity':str(qty),'dispatched_quantity':'0','received_quantity':'0','unit_cost_snapshot':str(bal.average_cost if bal else 0)})
    obj=InterBranchTransfer(tenant_id=tenant_id,source_branch_id=source_branch_id,destination_branch_id=destination_branch_id,source_warehouse_id=source_warehouse_id,destination_warehouse_id=destination_warehouse_id,status='DRAFT',reason=reason,idempotency_key=key,request_hash=request_hash,lines=normalized,receipt_events=[],created_by_user_id=actor.get('user_id'))
    db.add(obj)
    try: db.commit()
    except Exception: db.rollback(); raise HTTPException(409,'Duplicate transfer idempotency key')
    db.refresh(obj); return _interbranch_dict(obj)

@app.post('/api/v1/inventory/inter-branch-transfers/{transfer_id}/dispatch')
def dispatch_interbranch_transfer(transfer_id:int,request:Request,db:Session=Depends(get_db)):
    x=db.scalar(select(InterBranchTransfer).where(InterBranchTransfer.id==transfer_id).with_for_update())
    if not x: raise HTTPException(404,'Transfer not found')
    actor=_inventory_actor(request,x.tenant_id,x.source_branch_id)
    if x.status!='DRAFT':
        if x.dispatched_at: return _interbranch_dict(x)
        raise HTTPException(409,'Only draft transfers can be dispatched')
    work=[dict(v) for v in x.lines]
    for line in work:
        iid=int(line['ingredient_id']); bal=db.scalar(select(StockBalance).where(StockBalance.tenant_id==x.tenant_id,StockBalance.branch_id==x.source_branch_id,StockBalance.warehouse_id==x.source_warehouse_id,StockBalance.ingredient_id==iid).with_for_update())
        qty=Decimal(str(line['quantity']))
        if not bal or Decimal(str(bal.quantity))<qty: raise HTTPException(409,f'Insufficient source stock for ingredient {iid}')
        bal.quantity=Decimal(str(bal.quantity))-qty
        if bal.quantity==0: bal.average_cost=0
        cost=Decimal(str(line['unit_cost_snapshot'])); line['dispatched_quantity']=str(qty)
        db.add(StockLedger(tenant_id=x.tenant_id,branch_id=x.source_branch_id,warehouse_id=x.source_warehouse_id,ingredient_id=iid,movement_type='INTERBRANCH_DISPATCH',quantity=-qty,unit=line['unit'],unit_cost=cost,source_type='INTERBRANCH',source_id=str(x.id),source_line_id=f'{iid}:OUT'))
    x.lines=work; x.status='IN_TRANSIT'; x.dispatched_by_user_id=actor.get('user_id'); x.dispatched_at=utcnow(); db.commit(); db.refresh(x)
    return _interbranch_dict(x)

@app.post('/api/v1/inventory/inter-branch-transfers/{transfer_id}/receive')
async def receive_interbranch_transfer(transfer_id:int,request:Request,db:Session=Depends(get_db)):
    x=db.scalar(select(InterBranchTransfer).where(InterBranchTransfer.id==transfer_id).with_for_update())
    if not x: raise HTTPException(404,'Transfer not found')
    actor=_inventory_actor(request,x.tenant_id,x.destination_branch_id)
    try: d=await request.json(); receipt=d['lines']; final=bool(d.get('final_receipt',False)); receipt_key=str(d['idempotency_key']).strip()
    except Exception: raise HTTPException(422,'Receipt lines and idempotency_key are required')
    if not receipt_key or len(receipt_key)>128 or not isinstance(receipt,list) or not receipt: raise HTTPException(422,'A valid idempotency key and at least one receipt line are required')
    receipt_hash=hashlib.sha256(json.dumps({'lines':receipt,'final_receipt':final},sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
    prior=next((e for e in (x.receipt_events or []) if e.get('idempotency_key')==receipt_key),None)
    if prior:
        if prior.get('request_hash')!=receipt_hash: raise HTTPException(409,'Receipt idempotency key payload conflict')
        return _interbranch_dict(x)
    if x.status not in ('IN_TRANSIT','PARTIALLY_RECEIVED'): raise HTTPException(409,'Transfer is not awaiting receipt')
    work=[dict(v) for v in x.lines]; by_id={int(v['ingredient_id']):v for v in work}; seen=set(); all_done=True
    for r in receipt:
        try: iid=int(r['ingredient_id']); qty=Decimal(str(r['quantity_received']))
        except Exception: raise HTTPException(422,'Each receipt line needs ingredient_id and quantity_received')
        if iid in seen or iid not in by_id or qty<0: raise HTTPException(422,'Invalid or duplicate receipt ingredient/quantity')
        seen.add(iid); line=by_id[iid]; dispatched=Decimal(str(line['dispatched_quantity'])); received=Decimal(str(line['received_quantity'])); remaining=dispatched-received
        if qty>remaining: raise HTTPException(409,f'Received quantity exceeds outstanding dispatched quantity for ingredient {iid}')
        if qty>0:
            iid_ing=db.get(Ingredient,iid); bal=db.scalar(select(StockBalance).where(StockBalance.tenant_id==x.tenant_id,StockBalance.branch_id==x.destination_branch_id,StockBalance.warehouse_id==x.destination_warehouse_id,StockBalance.ingredient_id==iid).with_for_update())
            if not bal: bal=StockBalance(tenant_id=x.tenant_id,branch_id=x.destination_branch_id,warehouse_id=x.destination_warehouse_id,ingredient_id=iid,quantity=0,average_cost=0); db.add(bal); db.flush()
            old=Decimal(str(bal.quantity)); avg=Decimal(str(bal.average_cost)); cost=Decimal(str(line['unit_cost_snapshot'])); new=old+qty
            bal.average_cost=((old*avg)+(qty*cost))/new if new else Decimal('0'); bal.quantity=new
            line['received_quantity']=str(received+qty)
            db.add(StockLedger(tenant_id=x.tenant_id,branch_id=x.destination_branch_id,warehouse_id=x.destination_warehouse_id,ingredient_id=iid,movement_type='INTERBRANCH_RECEIPT',quantity=qty,unit=line['unit'],unit_cost=cost,source_type='INTERBRANCH',source_id=str(x.id),source_line_id=f'{iid}:IN:{received}'))
    for line in work:
        if Decimal(str(line['received_quantity']))<Decimal(str(line['dispatched_quantity'])): all_done=False
    if final and not all_done:
        for line in work:
            line['short_quantity']=str(Decimal(str(line['dispatched_quantity']))-Decimal(str(line['received_quantity'])))
    x.lines=work; x.status='RECEIVED' if all_done else 'RECEIVED_WITH_VARIANCE' if final else 'PARTIALLY_RECEIVED'; x.received_by_user_id=actor.get('user_id'); x.received_at=utcnow() if (all_done or final) else None
    events=list(x.receipt_events or []); events.append({'idempotency_key':receipt_key,'request_hash':receipt_hash,'lines':receipt,'final_receipt':final,'recorded_at':utcnow().isoformat()}); x.receipt_events=events
    db.commit(); db.refresh(x); return _interbranch_dict(x)
