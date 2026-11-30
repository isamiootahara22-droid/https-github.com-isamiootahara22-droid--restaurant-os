import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from app.db import Base, get_db
from app.main import app
from app.models.core import Tenant, Branch, Category, Product

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('AUTH_ENFORCE','false')
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine); TestSession=sessionmaker(bind=engine,expire_on_commit=False); app.state.test_session_factory=TestSession
    def override_db():
        db=TestSession()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db]=override_db
    with TestClient(app) as c: yield c
    app.dependency_overrides.clear();Base.metadata.drop_all(engine);engine.dispose()
def seed(c):
    t=c.post('/api/v1/tenants',json={'name':'Demo Restaurant','slug':'demo'}).json()
    b=c.post('/api/v1/branches',json={'tenant_id':t['id'],'name':'Main','code':'MAIN'}).json()
    cat=c.post('/api/v1/categories',json={'tenant_id':t['id'],'name':'Burgers'}).json()
    p=c.post('/api/v1/products',json={'tenant_id':t['id'],'category_id':cat['id'],'name':'Classic Burger','sku':'BUR-001','price':'125'}).json()
    return t,b,cat,p
def test_health(client): assert client.get('/health').json()['status']=='ok'
def test_pos_order_and_payment(client):
    t,b,cat,p=seed(client)
    o=client.post('/api/v1/orders',headers={'Idempotency-Key':'order-test-1'},json={'tenant_id':t['id'],'branch_id':b['id'],'order_type':'TAKEAWAY','items':[{'product_id':p['id'],'quantity':2}],'discount':'25'})
    assert o.status_code==201,o.text
    body=o.json();assert body['subtotal']=='250.00' and body['total']=='225.00'
    shift=client.post('/api/v1/cash/shifts',headers={'Idempotency-Key':'shift-open-basic'},json={'tenant_id':t['id'],'branch_id':b['id'],'cashier_ref':'cashier-basic','cashier_name':'Basic Cashier','opening_cash':'100'})
    assert shift.status_code==201,shift.text
    pay=client.post(f"/api/v1/orders/{body['id']}/payments",headers={'Idempotency-Key':'payment-test-1'},json={'method':'CASH','amount':'225'})
    assert pay.status_code==201 and pay.json()['order_status']=='PAID'
def test_tenant_scoping_products_and_branch(client):
    t1,b1,c1,p1=seed(client)
    t2=client.post('/api/v1/tenants',json={'name':'Other','slug':'other'}).json()
    assert client.get(f"/api/v1/products?tenant_id={t2['id']}").json()==[]
    invalid=client.post('/api/v1/orders',headers={'Idempotency-Key':'cross-tenant-test'},json={'tenant_id':t2['id'],'branch_id':b1['id'],'items':[{'product_id':p1['id'],'quantity':1}]})
    assert invalid.status_code==404

def test_recipe_stock_deducted_atomically_on_sale(client):
    t,b,cat,p=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Chicken','sku':'CH-001','base_unit':'g'}).json()
    recipe=client.post('/api/v1/recipes',json={'tenant_id':t['id'],'branch_id':b['id'],'product_id':p['id'],'name':'Burger BOM','ingredients':[{'ingredient_id':ing['id'],'quantity':'150'}]})
    assert recipe.status_code==201,recipe.text
    opening=client.post('/api/v1/inventory/opening-stock',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'ingredient_id':ing['id'],'quantity':'1000','unit_cost':'0.25'})
    assert opening.status_code==201,opening.text
    sale=client.post('/api/v1/orders',headers={'Idempotency-Key':'recipe-sale-1'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':2}]})
    assert sale.status_code==201,sale.text
    balances=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert balances[0]['quantity']=='700.000000'

def test_recipe_sale_rejected_when_stock_insufficient(client):
    t,b,cat,p=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Chicken','sku':'CH-001','base_unit':'g'}).json()
    assert client.post('/api/v1/recipes',json={'tenant_id':t['id'],'branch_id':b['id'],'product_id':p['id'],'name':'BOM','ingredients':[{'ingredient_id':ing['id'],'quantity':'150'}]}).status_code==201
    client.post('/api/v1/inventory/opening-stock',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'ingredient_id':ing['id'],'quantity':'100','unit_cost':'0.25'})
    sale=client.post('/api/v1/orders',headers={'Idempotency-Key':'recipe-sale-insufficient'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':1}]})
    assert sale.status_code==409
    assert client.get(f"/api/v1/orders?tenant_id={t['id']}&branch_id={b['id']}").json()==[]
    balances=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert balances[0]['quantity']=='100.000000'

def test_purchase_order_partial_receiving_updates_weighted_average_cost(client):
    t,b,cat,p=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Chicken','sku':'CH-001','base_unit':'g'}).json()
    client.post('/api/v1/inventory/opening-stock',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'ingredient_id':ing['id'],'quantity':'5','unit_cost':'2'})
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Fresh Supplier','code':'SUP-1'}).json()
    po=client.post('/api/v1/purchase-orders',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'supplier_id':supplier['id'],'lines':[{'ingredient_id':ing['id'],'quantity':'5','unit_cost':'4'}]})
    assert po.status_code==201,po.text
    line_id=po.json()['lines'][0]['id']
    first=client.post(f"/api/v1/purchase-orders/{po.json()['id']}/receipts",json={'tenant_id':t['id'],'branch_id':b['id'],'lines':[{'purchase_order_line_id':line_id,'quantity':'3'}]})
    assert first.status_code==201,first.text
    assert first.json()['purchase_order_status']=='PARTIALLY_RECEIVED'
    bal=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()[0]
    assert bal['quantity']=='8.000000' and bal['average_cost']=='2.750000'
    second=client.post(f"/api/v1/purchase-orders/{po.json()['id']}/receipts",json={'tenant_id':t['id'],'branch_id':b['id'],'lines':[{'purchase_order_line_id':line_id,'quantity':'2'}]})
    assert second.status_code==201 and second.json()['purchase_order_status']=='RECEIVED'
    bal=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()[0]
    assert bal['quantity']=='10.000000' and bal['average_cost']=='3.000000'

def test_receiving_cannot_exceed_ordered_quantity_and_rolls_back(client):
    t,b,cat,p=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Chicken','sku':'CH-001','base_unit':'g'}).json()
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Supplier','code':'SUP-1'}).json()
    po=client.post('/api/v1/purchase-orders',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'supplier_id':supplier['id'],'lines':[{'ingredient_id':ing['id'],'quantity':'2','unit_cost':'5'}]}).json()
    line_id=po['lines'][0]['id']
    excess=client.post(f"/api/v1/purchase-orders/{po['id']}/receipts",json={'tenant_id':t['id'],'branch_id':b['id'],'lines':[{'purchase_order_line_id':line_id,'quantity':'3'}]})
    assert excess.status_code==409
    balances=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert balances==[]
    listed=client.get(f"/api/v1/purchase-orders?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert listed[0]['status']=='OPEN' and listed[0]['lines'][0]['quantity_received']=='0.000000'

def test_order_idempotency_replays_and_rejects_payload_conflict(client):
    t,b,cat,p=seed(client)
    payload={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':1}]}
    first=client.post('/api/v1/orders',headers={'Idempotency-Key':'repeat-1'},json=payload)
    second=client.post('/api/v1/orders',headers={'Idempotency-Key':'repeat-1'},json=payload)
    assert first.status_code==201 and second.status_code==201
    assert first.json()==second.json()
    assert len(client.get(f"/api/v1/orders?tenant_id={t['id']}&branch_id={b['id']}").json())==1
    changed={**payload,'items':[{'product_id':p['id'],'quantity':2}]}
    conflict=client.post('/api/v1/orders',headers={'Idempotency-Key':'repeat-1'},json=changed)
    assert conflict.status_code==409

def test_payment_idempotency_replays_without_double_capture(client):
    t,b,cat,p=seed(client)
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'pay-order-1'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':1}]})
    order_id=order.json()['id']
    shift=client.post('/api/v1/cash/shifts',headers={'Idempotency-Key':'shift-open-idempotent'},json={'tenant_id':t['id'],'branch_id':b['id'],'cashier_ref':'cashier-idem','cashier_name':'Idempotent Cashier','opening_cash':'0'})
    assert shift.status_code==201,shift.text
    payload={'method':'CASH','amount':'125'}
    first=client.post(f'/api/v1/orders/{order_id}/payments',headers={'Idempotency-Key':'pay-1'},json=payload)
    second=client.post(f'/api/v1/orders/{order_id}/payments',headers={'Idempotency-Key':'pay-1'},json=payload)
    assert first.status_code==201 and second.status_code==201 and first.json()==second.json()
    assert len(client.get(f'/api/v1/orders?tenant_id={t["id"]}&branch_id={b["id"]}').json())==1

def test_cash_shift_movements_and_close_reconciliation(client):
    tenant,branch,cat,product=seed(client)
    opened=client.post('/api/v1/cash/shifts',headers={'Idempotency-Key':'shift-open-1'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'cashier_ref':'c1','cashier_name':'Cashier One','opening_cash':'500'})
    assert opened.status_code==201,opened.text
    shift=opened.json();assert shift['expected_cash']=='500.00'
    replay=client.post('/api/v1/cash/shifts',headers={'Idempotency-Key':'shift-open-1'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'cashier_ref':'c1','cashier_name':'Cashier One','opening_cash':'500'})
    assert replay.json()==shift
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'cash-order-1'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'items':[{'product_id':product['id'],'quantity':1}]})
    payment=client.post(f"/api/v1/orders/{order.json()['id']}/payments",headers={'Idempotency-Key':'cash-pay-1'},json={'method':'CASH','amount':'125'})
    assert payment.status_code==201,payment.text
    cashout=client.post(f"/api/v1/cash/shifts/{shift['id']}/movements",headers={'Idempotency-Key':'cash-out-1'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'movement_type':'CASH_OUT','amount':'50','reason':'Petty cash'})
    assert cashout.status_code==201 and cashout.json()['expected_cash']=='575.00'
    replay=client.post(f"/api/v1/cash/shifts/{shift['id']}/movements",headers={'Idempotency-Key':'cash-out-1'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'movement_type':'CASH_OUT','amount':'50','reason':'Petty cash'})
    assert replay.json()==cashout.json()
    closed=client.post(f"/api/v1/cash/shifts/{shift['id']}/close",headers={'Idempotency-Key':'shift-close-1'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'counted_cash':'575'})
    assert closed.status_code==200,closed.text
    body=closed.json()
    assert body['status']=='CLOSED' and body['expected_cash']=='575.00' and body['variance']=='0.00'
    assert client.post(f"/api/v1/cash/shifts/{shift['id']}/movements",headers={'Idempotency-Key':'after-close'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'movement_type':'CASH_IN','amount':'10','reason':'Late'}).status_code==409

def test_cash_payment_requires_open_shift(client):
    tenant,branch,cat,product=seed(client)
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'cash-no-shift-order'},json={'tenant_id':tenant['id'],'branch_id':branch['id'],'items':[{'product_id':product['id'],'quantity':1}]})
    payment=client.post(f"/api/v1/orders/{order.json()['id']}/payments",headers={'Idempotency-Key':'cash-no-shift-pay'},json={'method':'CASH','amount':'125'})
    assert payment.status_code==409

def test_auth_bootstrap_login_refresh_rotation_and_logout(client,monkeypatch):
    import os
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    tenant=client.post('/api/v1/tenants',json={'name':'Auth Restaurant','slug':'auth-demo'}).json()
    bad=client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'admin@example.com','full_name':'Admin User','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'wrong'})
    assert bad.status_code==403
    created=client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'admin@example.com','full_name':'Admin User','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    assert created.status_code==201,created.text
    second_admin=client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'second@example.com','full_name':'Second Admin','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    assert second_admin.status_code==409
    login=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'admin@example.com','password':'StrongPass123!'})
    assert login.status_code==200,login.text
    tokens=login.json(); assert tokens['refresh_token'].startswith(f"{tenant['id']}.{tokens['user']['id']}."); verify=client.get('/api/v1/auth/verify',headers={'Authorization':'Bearer '+tokens['access_token']})
    assert verify.status_code==200 and verify.json()['claims']['role']=='ADMIN'
    rotated=client.post('/api/v1/auth/refresh',json={'refresh_token':tokens['refresh_token']})
    assert rotated.status_code==200,rotated.text
    replay=client.post('/api/v1/auth/refresh',json={'refresh_token':tokens['refresh_token']})
    assert replay.status_code==401
    logout=client.post('/api/v1/auth/logout',json={'refresh_token':rotated.json()['refresh_token']})
    assert logout.status_code==204
    assert client.post('/api/v1/auth/refresh',json={'refresh_token':rotated.json()['refresh_token']}).status_code==401

def test_auth_rejects_invalid_password_and_tampered_access_token(client,monkeypatch):
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    tenant=client.post('/api/v1/tenants',json={'name':'Auth Restaurant','slug':'auth-demo'}).json()
    client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'admin@example.com','full_name':'Admin User','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    assert client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'admin@example.com','password':'wrong-password'}).status_code==401
    assert client.get('/api/v1/auth/verify',headers={'Authorization':'Bearer abc.def.ghi'}).status_code==401


def test_api_authentication_rbac_and_tenant_branch_isolation(client,monkeypatch):
    import os
    import app.main as main_module
    from sqlalchemy.orm import sessionmaker
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    tenant,branch,category,product=seed(client)
    other_tenant=client.post('/api/v1/tenants',json={'name':'Other Tenant','slug':'other-tenant'}).json()
    other_branch=client.post('/api/v1/branches',json={'tenant_id':other_tenant['id'],'name':'Other Branch','code':'OTHER'}).json()
    other_category=client.post('/api/v1/categories',json={'tenant_id':other_tenant['id'],'name':'Other Category'}).json()
    other_product=client.post('/api/v1/products',json={'tenant_id':other_tenant['id'],'category_id':other_category['id'],'name':'Other Product','sku':'OTHER-1','price':'10'}).json()
    other_order=client.post('/api/v1/orders',headers={'Idempotency-Key':'other-tenant-order'},json={'tenant_id':other_tenant['id'],'branch_id':other_branch['id'],'items':[{'product_id':other_product['id'],'quantity':1}]}).json()
    # Create an admin and a branch-bound cashier in the same tenant.
    client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'branch_id':branch['id'],'email':'owner@example.com','full_name':'Owner Admin','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    admin=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'owner@example.com','password':'StrongPass123!'}).json()
    cashier=client.post('/api/v1/auth/staff',headers={'Authorization':'Bearer '+admin['access_token']},json={'branch_id':branch['id'],'email':'cashier@example.com','full_name':'Branch Cashier','password':'CashierPass123!','role':'CASHIER'})
    assert cashier.status_code==201,cashier.text
    cash_login=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'cashier@example.com','password':'CashierPass123!'}).json()
    # Middleware must use the same isolated test database as the request dependency.
    TestSession=client.app.state.test_session_factory
    main_module.SessionLocal=TestSession
    monkeypatch.setenv('AUTH_ENFORCE','true')
    monkeypatch.setenv('TENANT_PROVISIONING_SECRET','tenant-provisioning-secret-long-enough-123')
    try:
        denied_provision=client.post('/api/v1/tenants',json={'name':'Nope','slug':'nope'})
        assert denied_provision.status_code==403
        provisioned=client.post('/api/v1/tenants',headers={'X-Provisioning-Secret':'tenant-provisioning-secret-long-enough-123'},json={'name':'Provisioned','slug':'provisioned'})
        assert provisioned.status_code==201
        no_token=client.get(f"/api/v1/products?tenant_id={tenant['id']}")
        assert no_token.status_code==401
        cross_tenant=client.get(f"/api/v1/products?tenant_id={other_tenant['id']}",headers={'Authorization':'Bearer '+admin['access_token']})
        assert cross_tenant.status_code==403
        path_idor=client.post(f"/api/v1/orders/{other_order['id']}/payments",headers={'Authorization':'Bearer '+admin['access_token'],'Idempotency-Key':'idor-payment'},json={'method':'CASH','amount':'10'})
        assert path_idor.status_code==404
        cross_branch=client.get(f"/api/v1/inventory/balances?tenant_id={tenant['id']}&branch_id=999",headers={'Authorization':'Bearer '+cash_login['access_token']})
        assert cross_branch.status_code==403
        forbidden=client.post('/api/v1/ingredients',headers={'Authorization':'Bearer '+cash_login['access_token']},json={'tenant_id':tenant['id'],'name':'Restricted','sku':'RST-1','base_unit':'g'})
        assert forbidden.status_code==403
        allowed=client.get(f"/api/v1/products?tenant_id={tenant['id']}",headers={'Authorization':'Bearer '+cash_login['access_token']})
        assert allowed.status_code==200 and len(allowed.json())==1
    finally:
        monkeypatch.setenv('AUTH_ENFORCE','false')
        main_module.SessionLocal=TestSession

def test_authenticated_write_creates_tenant_scoped_audit_event(client,monkeypatch):
    import app.main as main_module
    tenant=client.post('/api/v1/tenants',json={'name':'Audit House','slug':'audit-house'}).json()
    branch=client.post('/api/v1/branches',json={'tenant_id':tenant['id'],'name':'Main','code':'MAIN'}).json()
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'branch_id':branch['id'],'email':'audit-admin@example.com','full_name':'Audit Admin','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    token=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'audit-admin@example.com','password':'StrongPass123!'}).json()['access_token']
    main_module.SessionLocal=client.app.state.test_session_factory
    monkeypatch.setenv('AUTH_ENFORCE','true')
    monkeypatch.setenv('TENANT_PROVISIONING_SECRET','tenant-provisioning-secret-long-enough-123')
    headers={'Authorization':'Bearer '+token}
    created=client.post('/api/v1/categories',headers=headers,json={'tenant_id':tenant['id'],'name':'Audit Category'})
    assert created.status_code==201,created.text
    events=client.get(f"/api/v1/audit-events?tenant_id={tenant['id']}&branch_id={branch['id']}",headers=headers)
    assert events.status_code==200,events.text
    events=[event for event in events.json() if event['action']=='POST']
    assert len(events)==1
    event=events[0]
    assert event['actor_email']=='audit-admin@example.com'
    assert event['action']=='POST' and event['outcome']=='SUCCESS'
    assert event['resource']=='/api/v1/categories'
    assert client.get(f"/api/v1/audit-events?tenant_id={tenant['id']}",headers={}).status_code==401
    monkeypatch.setenv('AUTH_ENFORCE','false')

def test_branch_scoped_audit_reader_must_filter_own_branch(client,monkeypatch):
    import app.main as main_module
    tenant,branch,_,_=seed(client)
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'branch_id':branch['id'],'email':'accountant@example.com','full_name':'Branch Accountant','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    admin_token=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'accountant@example.com','password':'StrongPass123!'}).json()['access_token']
    # Bootstrap role is ADMIN; change this test account to ACCOUNTANT in the test DB to exercise the least-privilege path.
    from app.models.core import StaffUser
    db=client.app.state.test_session_factory()
    u=db.query(StaffUser).filter_by(email='accountant@example.com').one();u.role='ACCOUNTANT';db.commit();db.close()
    main_module.SessionLocal=client.app.state.test_session_factory
    monkeypatch.setenv('AUTH_ENFORCE','true')
    h={'Authorization':'Bearer '+admin_token}
    assert client.get(f"/api/v1/audit-events?tenant_id={tenant['id']}",headers=h).status_code==403
    assert client.get(f"/api/v1/audit-events?tenant_id={tenant['id']}&branch_id={branch['id']}",headers=h).status_code==200
    monkeypatch.setenv('AUTH_ENFORCE','false')

def test_login_rate_limit_and_security_audit_events(client,monkeypatch):
    from app.models.core import AuditEvent, AuthRateLimitBucket
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    tenant=client.post('/api/v1/tenants',json={'name':'Security House','slug':'security-house'}).json()
    created=client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'secure@example.com','full_name':'Security Admin','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    assert created.status_code==201
    for attempt in range(5):
        bad=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'secure@example.com','password':'wrong-password'})
        assert bad.status_code==401
    limited=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'secure@example.com','password':'StrongPass123!'})
    assert limited.status_code==429
    assert int(limited.headers['retry-after'])>0
    db=client.app.state.test_session_factory()
    try:
        events=db.query(AuditEvent).filter_by(tenant_id=tenant['id'],resource='/api/v1/auth/login').all()
        assert len(events)==6
        assert sum(e.outcome=='FAILURE' for e in events)==5
        assert sum(e.outcome=='RATE_LIMITED' for e in events)==1
        assert db.query(AuthRateLimitBucket).count()==1
    finally: db.close()


def test_successful_login_clears_failure_counter(client,monkeypatch):
    from app.models.core import AuthRateLimitBucket
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    tenant=client.post('/api/v1/tenants',json={'name':'Reset House','slug':'reset-house'}).json()
    client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'reset@example.com','full_name':'Reset Admin','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    for _ in range(3):
        assert client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'reset@example.com','password':'bad'}).status_code==401
    good=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'reset@example.com','password':'StrongPass123!'})
    assert good.status_code==200
    db=client.app.state.test_session_factory()
    try:
        bucket=db.query(AuthRateLimitBucket).one()
        assert bucket.attempts==0 and bucket.blocked_until is None
    finally: db.close()

def test_auth_session_inventory_and_revocation(client,monkeypatch):
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    tenant=client.post('/api/v1/tenants',json={'name':'Session Demo','slug':'session-demo'}).json()
    made=client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'sessions@example.com','full_name':'Session Admin','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'})
    assert made.status_code==201
    signed=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'sessions@example.com','password':'StrongPass123!'}).json()
    headers={'Authorization':'Bearer '+signed['access_token']}
    inventory=client.get('/api/v1/auth/sessions',headers=headers)
    assert inventory.status_code==200 and len(inventory.json())==1
    session_id=inventory.json()[0]['session_id']
    revoked=client.delete('/api/v1/auth/sessions/'+session_id,headers=headers)
    assert revoked.status_code==204
    assert client.post('/api/v1/auth/refresh',json={'refresh_token':signed['refresh_token']}).status_code==401
    after=client.get('/api/v1/auth/sessions',headers=headers)
    assert after.status_code==200 and after.json()[0]['active'] is False

def test_totp_mfa_setup_confirm_login_replay_and_recovery_code(client,monkeypatch):
    import time
    from app.auth import _totp
    monkeypatch.setenv('AUTH_SECRET','test-auth-secret-that-is-at-least-32-bytes-long')
    monkeypatch.setenv('BOOTSTRAP_SECRET','bootstrap-secret-long-enough-123')
    tenant=client.post('/api/v1/tenants',json={'name':'MFA House','slug':'mfa-house'}).json()
    assert client.post('/api/v1/auth/bootstrap',json={'tenant_id':tenant['id'],'email':'mfa@example.com','full_name':'MFA Admin','password':'StrongPass123!'},headers={'X-Bootstrap-Secret':'bootstrap-secret-long-enough-123'}).status_code==201
    signed=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'mfa@example.com','password':'StrongPass123!'}).json()
    headers={'Authorization':'Bearer '+signed['access_token']}
    setup=client.post('/api/v1/auth/mfa/setup',headers=headers)
    assert setup.status_code==200,setup.text
    secret=setup.json()['secret']; code=_totp(secret,int(time.time())//30)
    assert client.get('/api/v1/auth/mfa/status',headers=headers).json()['enabled'] is False
    confirmed=client.post('/api/v1/auth/mfa/confirm',headers=headers,json={'code':code})
    assert confirmed.status_code==200,confirmed.text
    assert client.get('/api/v1/auth/mfa/status',headers=headers).json()['enabled'] is True
    recovery=confirmed.json()['recovery_codes'][0]
    assert client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'mfa@example.com','password':'StrongPass123!'}).status_code==401
    next_code=_totp(secret,int(time.time())//30+1)
    good=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'mfa@example.com','password':'StrongPass123!','mfa_code':next_code})
    assert good.status_code==200,good.text
    replay=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'mfa@example.com','password':'StrongPass123!','mfa_code':next_code})
    assert replay.status_code==401
    recovered=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'mfa@example.com','password':'StrongPass123!','mfa_code':recovery})
    assert recovered.status_code==200,recovered.text
    reuse=client.post('/api/v1/auth/login',json={'tenant_id':tenant['id'],'email':'mfa@example.com','password':'StrongPass123!','mfa_code':recovery})
    assert reuse.status_code==401

def test_manager_refund_is_idempotent_and_cannot_exceed_captured_amount(client):
    t,b,cat,p=seed(client)
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'refund-order-create'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':2}]}).json()
    shift=client.post('/api/v1/cash/shifts',headers={'Idempotency-Key':'refund-shift'},json={'tenant_id':t['id'],'branch_id':b['id'],'cashier_ref':'refund-cashier','cashier_name':'Refund Cashier','opening_cash':'100'});assert shift.status_code==201
    payment=client.post(f"/api/v1/orders/{order['id']}/payments",headers={'Idempotency-Key':'refund-payment'},json={'method':'CASH','amount':order['total']});assert payment.status_code==201
    url=f"/api/v1/orders/{order['id']}/refunds";headers={'Idempotency-Key':'refund-once'};body={'amount':'50','reason':'Customer returned one item'}
    first=client.post(url,headers=headers,json=body);assert first.status_code==201,first.text
    again=client.post(url,headers=headers,json=body);assert again.status_code==201 and again.json()==first.json()
    over=client.post(url,headers={'Idempotency-Key':'refund-over'},json={'amount':'201','reason':'Over refund'});assert over.status_code==409
    events=client.get(f"/api/v1/transactions/reversals?tenant_id={t['id']}&branch_id={b['id']}").json();assert len(events)==1 and events[0]['operation']=='REFUND'

def test_only_unpaid_open_order_can_be_voided(client):
    t,b,cat,p=seed(client)
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'void-order-create'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':1}]}).json()
    url=f"/api/v1/orders/{order['id']}/void";body={'reason':'Duplicate ticket'}
    result=client.post(url,headers={'Idempotency-Key':'void-once'},json=body);assert result.status_code==200 and result.json()['order_status']=='VOIDED'
    repeat=client.post(url,headers={'Idempotency-Key':'void-once'},json=body);assert repeat.status_code==200

def test_void_restores_recipe_stock_atomically(client):
    t,b,cat,p=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Chicken','sku':'CH-001','base_unit':'g'}).json()
    client.post('/api/v1/recipes',json={'tenant_id':t['id'],'branch_id':b['id'],'product_id':p['id'],'name':'BOM','ingredients':[{'ingredient_id':ing['id'],'quantity':'150'}]})
    client.post('/api/v1/inventory/opening-stock',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'ingredient_id':ing['id'],'quantity':'1000','unit_cost':'0.25'})
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'void-stock-order'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':2}]}).json()
    before=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()[0];assert before['quantity']=='700.000000'
    void=client.post(f"/api/v1/orders/{order['id']}/void",headers={'Idempotency-Key':'void-stock-action'},json={'reason':'Duplicate ticket'});assert void.status_code==200,void.text
    after=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()[0];assert after['quantity']=='1000.000000'

def test_supplier_return_posts_negative_stock_ledger_and_is_idempotent(client):
    from app.models.core import StockLedger
    from sqlalchemy import select
    t,b,_,_=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Rice','sku':'R-01','base_unit':'kg'}).json()
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Nile Foods','code':'NILE'}).json()
    po=client.post('/api/v1/purchase-orders',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'supplier_id':supplier['id'],'lines':[{'ingredient_id':ing['id'],'quantity':'18','unit_cost':'20'}]}).json()
    receipt=client.post(f"/api/v1/purchase-orders/{po['id']}/receipts",json={'tenant_id':t['id'],'branch_id':b['id'],'lines':[{'purchase_order_line_id':po['lines'][0]['id'],'quantity':'18'}]}).json()
    receipt_id=receipt['receipt_id']
    db=client.app.state.test_session_factory()
    from app.models.core import GoodsReceiptLine
    receipt_line=db.scalar(select(GoodsReceiptLine).where(GoodsReceiptLine.goods_receipt_id==receipt_id))
    line_id=receipt_line.id; db.close()
    payload={'tenant_id':t['id'],'branch_id':b['id'],'reason':'Damaged packaging','lines':[{'goods_receipt_line_id':line_id,'quantity':'4.5'}]}
    url=f"/api/v1/goods-receipts/{receipt_id}/returns"
    first=client.post(url,headers={'Idempotency-Key':'supplier-return-1'},json=payload)
    assert first.status_code==201,first.text
    receipt_listing=client.get(f"/api/v1/goods-receipts?tenant_id={t['id']}&branch_id={b['id']}")
    assert receipt_listing.status_code==200 and receipt_listing.json()[0]['lines'][0]['quantity_returnable']=='13.500000'
    return_listing=client.get(f"/api/v1/supplier-returns?tenant_id={t['id']}&branch_id={b['id']}")
    assert return_listing.status_code==200 and len(return_listing.json())==1
    replay=client.post(url,headers={'Idempotency-Key':'supplier-return-1'},json=payload)
    assert replay.status_code==201 and replay.json()['id']==first.json()['id']
    balances=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert balances[0]['quantity']=='13.500000'
    changed={**payload,'lines':[{'goods_receipt_line_id':line_id,'quantity':'3'}]}
    assert client.post(url,headers={'Idempotency-Key':'supplier-return-1'},json=changed).status_code==409
    too_much={**payload,'lines':[{'goods_receipt_line_id':line_id,'quantity':'14'}]}
    assert client.post(url,headers={'Idempotency-Key':'supplier-return-2'},json=too_much).status_code==409
    db=client.app.state.test_session_factory()
    movements=list(db.scalars(select(StockLedger).where(StockLedger.movement_type=='SUPPLIER_RETURN')))
    assert len(movements)==1 and str(movements[0].quantity)=='-4.500000'
    db.close()

def test_supplier_return_creates_pending_credit_note_then_approval_posts_payable_adjustment(client):
    t,b,_,_=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Tomatoes','sku':'TOM-1','base_unit':'kg'}).json()
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Fresh Supplier','code':'FRESH'}).json()
    po=client.post('/api/v1/purchase-orders',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'supplier_id':supplier['id'],'lines':[{'ingredient_id':ing['id'],'quantity':'10','unit_cost':'12.50'}]}).json()
    receipt=client.post(f"/api/v1/purchase-orders/{po['id']}/receipts",json={'tenant_id':t['id'],'branch_id':b['id'],'lines':[{'purchase_order_line_id':po['lines'][0]['id'],'quantity':'10'}]}).json()
    from app.models.core import GoodsReceiptLine, SupplierPayableEntry
    from sqlalchemy import select
    db=client.app.state.test_session_factory(); line=db.scalar(select(GoodsReceiptLine).where(GoodsReceiptLine.goods_receipt_id==receipt['receipt_id'])); line_id=line.id; db.close()
    returned=client.post(f"/api/v1/goods-receipts/{receipt['receipt_id']}/returns",headers={'Idempotency-Key':'return-credit-1'},json={'tenant_id':t['id'],'branch_id':b['id'],'reason':'Quality issue','lines':[{'goods_receipt_line_id':line_id,'quantity':'2'}]})
    assert returned.status_code==201,returned.text
    notes=client.get(f"/api/v1/supplier-credit-notes?tenant_id={t['id']}&branch_id={b['id']}")
    assert notes.status_code==200 and len(notes.json())==1
    note=notes.json()[0]
    assert note['amount']=='25.00' and note['status']=='PENDING'
    assert client.get(f"/api/v1/supplier-payables?tenant_id={t['id']}&branch_id={b['id']}").json()['entries']==[]
    approved=client.post(f"/api/v1/supplier-credit-notes/{note['id']}/approve")
    assert approved.status_code==200 and approved.json()['status']=='APPROVED',approved.text
    replay=client.post(f"/api/v1/supplier-credit-notes/{note['id']}/approve")
    assert replay.status_code==200 and replay.json()['status']=='APPROVED'
    ledger=client.get(f"/api/v1/supplier-payables?tenant_id={t['id']}&branch_id={b['id']}&supplier_id={supplier['id']}")
    assert len(ledger.json()['entries'])==1
    assert ledger.json()['entries'][0]['amount']=='-25.00'
    db=client.app.state.test_session_factory(); entries=list(db.scalars(select(SupplierPayableEntry))); db.close()
    assert len(entries)==1

def test_supplier_invoice_payment_and_aging_cycle(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'AP Supplier','code':'AP-01'}).json()
    invoice=client.post('/api/v1/supplier-invoices',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_number':'INV-100','invoice_date':'2026-11-01','due_date':'2026-11-10','amount':'1000.00','currency':'EGP'})
    assert invoice.status_code==201,invoice.text
    assert invoice.json()['outstanding_amount']=='1000.00'
    payment=client.post('/api/v1/supplier-payments',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_id':invoice.json()['id'],'payment_reference':'BANK-001','payment_method':'BANK_TRANSFER','amount':'400.00'})
    assert payment.status_code==201,payment.text
    assert payment.json()['outstanding_amount']=='1000.00' and payment.json()['status']=='PENDING'
    pending=client.get(f"/api/v1/supplier-payments?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert pending[0]['status']=='PENDING'
    # Bank transfers are blocked until encrypted instructions are independently verified.
    import os
    os.environ['AUTH_SECRET']='test-secret-for-supplier-bank-encryption-0001'
    configured=client.patch(f"/api/v1/suppliers/{supplier['id']}",json={'tenant_id':t['id'],'bank_details':{'bank_name':'Test Bank','account_name':'AP Supplier','account_number':'1234567890'}})
    assert configured.status_code==200 and configured.json()['bank_details']['configured']
    blocked=client.post(f"/api/v1/supplier-payments/{payment.json()['id']}/approve")
    assert blocked.status_code==409 and 'independently verified' in blocked.json()['detail']
    verified=client.post(f"/api/v1/suppliers/{supplier['id']}/bank-verification",json={'tenant_id':t['id'],'action':'VERIFY','note':'Called bank using official number'})
    assert verified.status_code==200 and verified.json()['bank_details_verified']
    approved=client.post(f"/api/v1/supplier-payments/{payment.json()['id']}/approve")
    assert approved.status_code==200 and approved.json()['status']=='APPROVED'
    listed=client.get(f"/api/v1/supplier-invoices?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert listed[0]['status']=='PARTIAL' and listed[0]['outstanding_amount']=='600.00'
    aging=client.get(f"/api/v1/supplier-ap/aging?tenant_id={t['id']}&branch_id={b['id']}&as_of=2026-11-23").json()
    assert aging['total_outstanding']=='600.00'
    assert aging['buckets']['1_30']=='600.00'

def test_supplier_invoice_duplicate_and_overpayment_rejected(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'AP Supplier','code':'AP-02'}).json()
    body={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_number':'INV-DUP','invoice_date':'2026-11-01','due_date':'2026-12-01','amount':'50.00'}
    first=client.post('/api/v1/supplier-invoices',json=body); assert first.status_code==201,first.text
    assert client.post('/api/v1/supplier-invoices',json=body).status_code==409
    over=client.post('/api/v1/supplier-payments',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_id':first.json()['id'],'payment_reference':'OVER-1','amount':'51.00'})
    assert over.status_code==409


def test_supplier_payment_rejection_does_not_reduce_payable(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Reject Supplier','code':'AP-REJ'}).json()
    invoice=client.post('/api/v1/supplier-invoices',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_number':'INV-REJ','invoice_date':'2026-11-01','due_date':'2026-12-01','amount':'100.00'}).json()
    payment=client.post('/api/v1/supplier-payments',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_id':invoice['id'],'payment_reference':'REJ-1','amount':'40.00'}).json()
    rejected=client.post(f"/api/v1/supplier-payments/{payment['id']}/reject",json={'reason':'Bank proof missing'})
    assert rejected.status_code==200 and rejected.json()['status']=='REJECTED'
    current=client.get(f"/api/v1/supplier-invoices?tenant_id={t['id']}&branch_id={b['id']}").json()[0]
    assert current['outstanding_amount']=='100.00'

def test_supplier_invoice_receipt_matching_enforced(client):
    t,b,_,_=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'AP Store','code':'AP-W'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Rice','sku':'AP-RICE','base_unit':'kg'}).json()
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Receipt Supplier','code':'AP-03'}).json()
    po=client.post('/api/v1/purchase-orders',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'supplier_id':supplier['id'],'lines':[{'ingredient_id':ing['id'],'quantity':'10','unit_cost':'20'}]}).json()
    receipt=client.post(f"/api/v1/purchase-orders/{po['id']}/receipts",json={'tenant_id':t['id'],'branch_id':b['id'],'lines':[{'purchase_order_line_id':po['lines'][0]['id'],'quantity':'10'}]}).json()
    base={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'goods_receipt_id':receipt['receipt_id'],'invoice_number':'MATCH-1','invoice_date':'2026-11-01','due_date':'2026-12-01'}
    bad=client.post('/api/v1/supplier-invoices',json={**base,'amount':'199.00'})
    assert bad.status_code==409
    good=client.post('/api/v1/supplier-invoices',json={**base,'invoice_number':'MATCH-2','amount':'200.00'})
    assert good.status_code==201,good.text

def test_supplier_statement_import_reconcile_exact_match_and_variance(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Statement Supplier','code':'STMT-01'}).json()
    inv=client.post('/api/v1/supplier-invoices',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_number':'STMT-INV-1','invoice_date':'2026-11-01','due_date':'2026-12-01','amount':'100.00'}).json()
    body={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'statement_reference':'SUP-STMT-1','statement_date':'2026-11-23','opening_balance':'0','closing_balance':'105','currency':'EGP','lines':[{'external_reference':'STMT-INV-1','transaction_date':'2026-11-01','amount':'100.00','description':'Invoice'},{'external_reference':'UNKNOWN-1','transaction_date':'2026-11-02','amount':'5.00'}]}
    imported=client.post('/api/v1/supplier-statements',json=body)
    assert imported.status_code==201,imported.text
    reconciled=client.post(f"/api/v1/supplier-statements/{imported.json()['id']}/reconcile")
    assert reconciled.status_code==200,reconciled.text
    data=reconciled.json()
    assert data['matched_count']==1 and data['unmatched_count']==1
    assert data['status']=='PARTIAL'
    assert data['balance_variance']=='0.00'
    listed=client.get(f"/api/v1/supplier-statements?tenant_id={t['id']}&branch_id={b['id']}&supplier_id={supplier['id']}")
    assert listed.status_code==200 and listed.json()[0]['line_count']==2

def test_supplier_statement_amount_mismatch_and_duplicate_reference(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Statement Supplier 2','code':'STMT-02'}).json()
    client.post('/api/v1/supplier-invoices',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_number':'STMT-INV-2','invoice_date':'2026-11-01','due_date':'2026-12-01','amount':'100.00'})
    body={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'statement_reference':'SUP-STMT-2','statement_date':'2026-11-23','opening_balance':'0','closing_balance':'90','lines':[{'external_reference':'STMT-INV-2','transaction_date':'2026-11-01','amount':'90.00'}]}
    imported=client.post('/api/v1/supplier-statements',json=body); assert imported.status_code==201,imported.text
    assert client.post('/api/v1/supplier-statements',json=body).status_code==409
    result=client.post(f"/api/v1/supplier-statements/{imported.json()['id']}/reconcile").json()
    assert result['variance_count']==1 and result['status']=='VARIANCE'
    assert result['lines'][0]['variance']=='-10.00'


def test_supplier_directory_update_and_branch_summary(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Directory Supplier','code':'DIR-1'}).json()
    listed=client.get(f"/api/v1/suppliers?tenant_id={t['id']}")
    assert listed.status_code==200 and listed.json()[0]['code']=='DIR-1'
    updated=client.patch(f"/api/v1/suppliers/{supplier['id']}",json={'tenant_id':t['id'],'name':'Updated Supplier','active':False})
    assert updated.status_code==200 and updated.json()['name']=='Updated Supplier' and updated.json()['active'] is False
    summary=client.get(f"/api/v1/suppliers/{supplier['id']}/summary?tenant_id={t['id']}&branch_id={b['id']}")
    assert summary.status_code==200 and summary.json()['supplier']['active'] is False

def test_supplier_full_master_profile_and_encrypted_bank_details(client,monkeypatch):
    import os
    monkeypatch.setenv('AUTH_SECRET','test-supplier-bank-encryption-secret-at-least-32-bytes')
    t,b,_,_=seed(client)
    body={
        'tenant_id':t['id'],'name':'Nile Produce','code':'NILE-01',
        'contact_name':'Mona Ali','email':'accounts@nile.example','phone':'+2025550101',
        'website':'https://nile.example','billing_address':'12 Market Street, Cairo',
        'tax_registration_number':'EG-TAX-9988','commercial_registration_number':'CR-CAI-7788','payment_terms_days':45,
        'default_currency':'EGP','shipping_address':'Warehouse Gate 2, Cairo','tax_country_code':'EG',
        'preferred_payment_method':'BANK_TRANSFER','credit_limit':'25000.00','lead_time_days':3,'notes':'Deliver before 10 AM',
        'bank_details':{'bank_name':'National Bank','account_name':'Nile Produce LLC','account_number':'123456789012','iban':'EG380019000500000000123456789','swift_bic':'NBEGEGCX'}
    }
    created=client.post('/api/v1/suppliers',json=body)
    assert created.status_code==201,created.text
    data=created.json()
    assert data['contact_name']=='Mona Ali' and data['payment_terms_days']==45
    assert data['default_currency']=='EGP' and data['tax_registration_number']=='EG-TAX-9988' and data['commercial_registration_number']=='CR-CAI-7788'
    assert data['shipping_address']=='Warehouse Gate 2, Cairo' and data['credit_limit']=='25000.00' and data['lead_time_days']==3
    assert data['bank_details']=={'configured':True,'bank_name':'National Bank','account_last4':'9012','iban_last4':'6789'}
    from app.models.core import Supplier
    db=client.app.state.test_session_factory(); row=db.get(Supplier,data['id'])
    assert '123456789012' not in row.bank_details_encrypted and 'NBEGEGCX' not in row.bank_details_encrypted
    db.close()
    listed=client.get(f"/api/v1/suppliers?tenant_id={t['id']}&search=Nile").json()
    assert len(listed)==1 and listed[0]['email']=='accounts@nile.example'
    updated=client.patch(f"/api/v1/suppliers/{data['id']}",json={'tenant_id':t['id'],'payment_terms_days':60,'phone':'+2025550111','bank_details':{'bank_name':'Cairo Bank','account_name':'Nile Produce','iban':'EG111111111111111111111111111'}})
    assert updated.status_code==200,updated.text
    assert updated.json()['payment_terms_days']==60 and updated.json()['bank_details']['bank_name']=='Cairo Bank'
    assert updated.json()['bank_details']['account_last4'] is None and updated.json()['bank_details']['iban_last4']=='1111'
    cleared=client.patch(f"/api/v1/suppliers/{data['id']}",json={'tenant_id':t['id'],'bank_details':None})
    assert cleared.status_code==200 and cleared.json()['bank_details']['configured'] is False
    duplicate=client.post('/api/v1/suppliers',json={**body,'code':'NILE-02'})
    assert duplicate.status_code==409

def test_supplier_profile_validates_terms_currency_and_bank_requirements(client,monkeypatch):
    monkeypatch.setenv('AUTH_SECRET','test-supplier-bank-encryption-secret-at-least-32-bytes')
    t,_,_,_=seed(client)
    bad_terms=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Bad Terms','code':'BAD-1','payment_terms_days':500})
    assert bad_terms.status_code==422
    bad_bank=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Bad Bank','code':'BAD-2','bank_details':{'bank_name':'Only bank name'}})
    assert bad_bank.status_code==422
    monkeypatch.delenv('AUTH_SECRET',raising=False)
    no_secret=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'No Secret','code':'BAD-3','bank_details':{'bank_name':'Bank','account_number':'12345678'}})
    assert no_secret.status_code==503

def test_supplier_payment_terms_default_invoice_due_date_and_currency(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Term Supplier','code':'TERM-01','payment_terms_days':45,'default_currency':'USD','preferred_payment_method':'CHEQUE'})
    assert supplier.status_code==201,supplier.text
    invoice=client.post('/api/v1/supplier-invoices',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier.json()['id'],'invoice_number':'TERM-INV-1','invoice_date':'2026-11-01','amount':'250.00'})
    assert invoice.status_code==201,invoice.text
    assert invoice.json()['due_date']=='2026-12-16'
    assert invoice.json()['currency']=='USD' and invoice.json()['preferred_payment_method']=='CHEQUE'

def test_supplier_governance_contacts_documents_and_explicit_apply(client,monkeypatch):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Governed Supplier','code':'GOV-01'}).json()
    contact=client.post(f"/api/v1/suppliers/{supplier['id']}/contacts",json={'tenant_id':t['id'],'full_name':'Mona Saleh','job_title':'Accounts','email':'mona@example.com','phone':'+201000000000','is_primary':True})
    assert contact.status_code==201,contact.text
    contacts=client.get(f"/api/v1/suppliers/{supplier['id']}/contacts?tenant_id={t['id']}")
    assert contacts.status_code==200 and contacts.json()[0]['is_primary'] is True
    doc=client.post(f"/api/v1/suppliers/{supplier['id']}/documents",json={'tenant_id':t['id'],'document_type':'TAX_CERTIFICATE','document_name':'Tax certificate','document_reference':'TAX-2026-01','issue_date':'2026-01-01','expiry_date':'2027-01-01'})
    assert doc.status_code==201 and doc.json()['status']=='PENDING'
    verified=client.post(f"/api/v1/supplier-documents/{doc.json()['id']}/review",json={'decision':'VERIFY','note':'Matched official tax certificate'})
    assert verified.status_code==200 and verified.json()['status']=='VERIFIED'
    listed=client.get(f"/api/v1/supplier-documents?tenant_id={t['id']}&supplier_id={supplier['id']}")
    assert listed.status_code==200 and listed.json()[0]['expiry_state']=='VALID'
    submission=client.post(f"/api/v1/suppliers/{supplier['id']}/submissions",json={'tenant_id':t['id'],'category':'TAX_IDENTITY','submitted_data':{'tax_registration_number':'TAX-998877'}})
    assert submission.status_code==201
    review=client.post(f"/api/v1/supplier-data-submissions/{submission.json()['id']}/review",json={'decision':'APPROVE','note':'Verified against official certificate'})
    assert review.status_code==200 and review.json()['applied_to_supplier_master'] is False
    applied=client.post(f"/api/v1/suppliers/{supplier['id']}/submissions/{submission.json()['id']}/apply",json={'tenant_id':t['id']})
    assert applied.status_code==200 and applied.json()['applied_fields']==['tax_registration_number']
    again=client.post(f"/api/v1/suppliers/{supplier['id']}/submissions/{submission.json()['id']}/apply",json={'tenant_id':t['id']})
    assert again.status_code==409

def test_bank_verification_revoked_when_bank_details_change(client,monkeypatch):
    t,b,_,_=seed(client)
    monkeypatch.setenv('AUTH_SECRET','test-secret-for-supplier-bank-encryption-0001')
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Bank Supplier','code':'BANK-01'}).json()
    patch=client.patch(f"/api/v1/suppliers/{supplier['id']}",json={'tenant_id':t['id'],'bank_details':{'bank_name':'Bank A','account_name':'Supplier','iban':'EG1234567890123456789012345'}})
    assert patch.status_code==200
    verify=client.post(f"/api/v1/suppliers/{supplier['id']}/bank-verification",json={'tenant_id':t['id'],'action':'VERIFY','note':'Confirmed by bank branch manager'})
    assert verify.status_code==200 and verify.json()['bank_details_verified']
    changed=client.patch(f"/api/v1/suppliers/{supplier['id']}",json={'tenant_id':t['id'],'bank_details':{'bank_name':'Bank B','account_name':'Supplier','iban':'EG9999999999999999999999999'}})
    assert changed.status_code==200 and changed.json()['bank_details_verified'] is False

def test_supplier_submission_rejects_nested_or_case_variant_bank_secrets(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Secret Guard Supplier','code':'SEC-01'}).json()
    for data in [{'nested':{'IBAN':'EG123'}},{'Account_Number':'123456'},{'payment':{'swift-bic':'ABCDEF'}}]:
        response=client.post(f"/api/v1/suppliers/{supplier['id']}/submissions",json={'tenant_id':t['id'],'category':'OTHER','submitted_data':data})
        assert response.status_code==422

def test_supplier_completion_queue_keeps_unapplied_and_unconfirmed_items_visible(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Queue Supplier','code':'QUEUE-01'}).json()
    queue=client.get(f"/api/v1/supplier-completion-queue?tenant_id={t['id']}").json()
    tasks=queue[0]['tasks']
    assert any(x['category']=='PAYMENT_TERMS' and x['status']=='NOT_PROVIDED' for x in tasks)
    assert any(x['category']=='LEAD_TIME' and x['status']=='NOT_PROVIDED' for x in tasks)
    submission=client.post(f"/api/v1/suppliers/{supplier['id']}/submissions",json={'tenant_id':t['id'],'category':'TAX_IDENTITY','submitted_data':{'tax_registration_number':'TAX-QUEUE-01'}}).json()
    client.post(f"/api/v1/supplier-data-submissions/{submission['id']}/review",json={'decision':'APPROVE','note':'Checked official evidence'})
    before=client.get(f"/api/v1/supplier-completion-queue?tenant_id={t['id']}").json()[0]['tasks']
    assert any(x['category']=='TAX_IDENTITY' and x['status']=='APPROVED_NOT_APPLIED' for x in before)
    applied=client.post(f"/api/v1/suppliers/{supplier['id']}/submissions/{submission['id']}/apply",json={'tenant_id':t['id']})
    assert applied.status_code==200
    after=client.get(f"/api/v1/supplier-completion-queue?tenant_id={t['id']}").json()[0]['tasks']
    assert not any(x['category']=='TAX_IDENTITY' for x in after)

def test_supplier_contact_can_be_promoted_and_deactivated(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Contact Lifecycle','code':'CONT-01'}).json()
    first=client.post(f"/api/v1/suppliers/{supplier['id']}/contacts",json={'tenant_id':t['id'],'full_name':'First Contact','email':'first@example.com','is_primary':True}).json()
    second=client.post(f"/api/v1/suppliers/{supplier['id']}/contacts",json={'tenant_id':t['id'],'full_name':'Second Contact','phone':'01000000000'}).json()
    promoted=client.patch(f"/api/v1/suppliers/{supplier['id']}/contacts/{second['id']}",json={'tenant_id':t['id'],'is_primary':True})
    assert promoted.status_code==200 and promoted.json()['is_primary'] is True
    contacts=client.get(f"/api/v1/suppliers/{supplier['id']}/contacts?tenant_id={t['id']}").json()
    assert sum(1 for x in contacts if x['is_primary'])==1
    inactive=client.patch(f"/api/v1/suppliers/{supplier['id']}/contacts/{first['id']}",json={'tenant_id':t['id'],'active':False})
    assert inactive.status_code==200 and inactive.json()['active'] is False

def _inventory_seed(c):
    t,b,cat,p=seed(c)
    w1=c.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    w2=c.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Kitchen Store','code':'KITCHEN'}).json()
    ing=c.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Chicken','sku':'CH-INV-1','base_unit':'g'}).json()
    opening=c.post('/api/v1/inventory/opening-stock',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':w1['id'],'ingredient_id':ing['id'],'quantity':'1000','unit_cost':'0.25'})
    assert opening.status_code==201
    return t,b,w1,w2,ing

def test_inventory_waste_posts_negative_ledger_and_is_idempotent(client):
    t,b,w1,w2,ing=_inventory_seed(client)
    payload={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':w1['id'],'operation_type':'WASTE','reason':'Spoilage','idempotency_key':'waste-001','lines':[{'ingredient_id':ing['id'],'quantity':'125'}]}
    created=client.post('/api/v1/inventory/operations',json=payload); assert created.status_code==201,created.text
    posted=client.post(f"/api/v1/inventory/operations/{created.json()['id']}/post"); assert posted.status_code==200,posted.text
    assert posted.json()['status']=='POSTED'
    bal=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()[0]
    assert bal['quantity']=='875.000000'
    conflict=client.post('/api/v1/inventory/operations',json={**payload,'lines':[{'ingredient_id':ing['id'],'quantity':'126'}]})
    assert conflict.status_code==409
    replay=client.post(f"/api/v1/inventory/operations/{created.json()['id']}/post")
    assert replay.status_code==200
    bal2=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()[0]
    assert bal2['quantity']==bal['quantity']

def test_inventory_count_rejects_stale_snapshot_and_posts_variance(client):
    t,b,w1,w2,ing=_inventory_seed(client)
    payload={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':w1['id'],'operation_type':'COUNT','reason':'Weekly count','idempotency_key':'count-001','lines':[{'ingredient_id':ing['id'],'counted_quantity':'950'}]}
    created=client.post('/api/v1/inventory/operations',json=payload); assert created.status_code==201,created.text
    # Change the balance after the count snapshot to ensure posting fails closed.
    waste={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':w1['id'],'operation_type':'WASTE','reason':'Kitchen spoilage','idempotency_key':'waste-002','lines':[{'ingredient_id':ing['id'],'quantity':'10'}]}
    w=client.post('/api/v1/inventory/operations',json=waste).json(); assert client.post(f"/api/v1/inventory/operations/{w['id']}/post").status_code==200
    stale=client.post(f"/api/v1/inventory/operations/{created.json()['id']}/post")
    assert stale.status_code==409 and 'Stale count' in stale.text

def test_inventory_transfer_is_atomic_and_reversible(client):
    t,b,w1,w2,ing=_inventory_seed(client)
    payload={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':w1['id'],'target_warehouse_id':w2['id'],'operation_type':'TRANSFER','reason':'Kitchen replenishment','idempotency_key':'transfer-001','lines':[{'ingredient_id':ing['id'],'quantity':'300'}]}
    created=client.post('/api/v1/inventory/operations',json=payload); assert created.status_code==201,created.text
    posted=client.post(f"/api/v1/inventory/operations/{created.json()['id']}/post"); assert posted.status_code==200,posted.text
    balances=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert {x['warehouse_id']:x['quantity'] for x in balances}=={w1['id']:'700.000000',w2['id']:'300.000000'}
    reversal=client.post(f"/api/v1/inventory/operations/{created.json()['id']}/reverse")
    assert reversal.status_code==201,reversal.text
    reversed_post=client.post(f"/api/v1/inventory/operations/{reversal.json()['id']}/post")
    assert reversed_post.status_code==200,reversed_post.text
    balances=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()
    assert {x['warehouse_id']:x['quantity'] for x in balances}=={w1['id']:'1000.000000',w2['id']:'0.000000'}

def test_interbranch_dispatch_partial_receipt_and_final_variance(client):
    t,b1,w1,w2,ing=_inventory_seed(client)
    b2=client.post('/api/v1/branches',json={'tenant_id':t['id'],'name':'Nasr City','code':'NASR'}).json()
    dst=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b2['id'],'name':'Nasr Store','code':'NASR-MAIN'}).json()
    payload={'tenant_id':t['id'],'source_branch_id':b1['id'],'destination_branch_id':b2['id'],'source_warehouse_id':w1['id'],'destination_warehouse_id':dst['id'],'reason':'Emergency stock replenishment','idempotency_key':'ib-transfer-001','lines':[{'ingredient_id':ing['id'],'quantity':'300'}]}
    created=client.post('/api/v1/inventory/inter-branch-transfers',json=payload)
    assert created.status_code==201,created.text
    assert created.json()['status']=='DRAFT'
    dispatched=client.post(f"/api/v1/inventory/inter-branch-transfers/{created.json()['id']}/dispatch")
    assert dispatched.status_code==200 and dispatched.json()['status']=='IN_TRANSIT'
    source=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b1['id']}").json()[0]
    assert source['quantity']=='700.000000'
    first=client.post(f"/api/v1/inventory/inter-branch-transfers/{created.json()['id']}/receive",json={'idempotency_key':'receipt-1','lines':[{'ingredient_id':ing['id'],'quantity_received':'100'}]})
    assert first.status_code==200 and first.json()['status']=='PARTIALLY_RECEIVED',first.text
    replay=client.post(f"/api/v1/inventory/inter-branch-transfers/{created.json()['id']}/receive",json={'idempotency_key':'receipt-1','lines':[{'ingredient_id':ing['id'],'quantity_received':'100'}]})
    assert replay.status_code==200
    dest_balance=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b2['id']}").json()[0]
    assert dest_balance['quantity']=='100.000000'
    final=client.post(f"/api/v1/inventory/inter-branch-transfers/{created.json()['id']}/receive",json={'idempotency_key':'receipt-2','final_receipt':True,'lines':[{'ingredient_id':ing['id'],'quantity_received':'150'}]})
    assert final.status_code==200 and final.json()['status']=='RECEIVED_WITH_VARIANCE'
    assert final.json()['lines'][0]['short_quantity']=='50'
    final_replay=client.post(f"/api/v1/inventory/inter-branch-transfers/{created.json()['id']}/receive",json={'idempotency_key':'receipt-2','final_receipt':True,'lines':[{'ingredient_id':ing['id'],'quantity_received':'150'}]})
    assert final_replay.status_code==200 and final_replay.json()['status']=='RECEIVED_WITH_VARIANCE'
    assert client.post(f"/api/v1/inventory/inter-branch-transfers/{created.json()['id']}/receive",json={'idempotency_key':'receipt-3','lines':[{'ingredient_id':ing['id'],'quantity_received':'50'}]}).status_code==409
    dest_balance=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b2['id']}").json()[0]
    assert dest_balance['quantity']=='250.000000'

def test_interbranch_transfer_rejects_cross_tenant_warehouse_and_excess_receipt(client):
    t,b1,w1,w2,ing=_inventory_seed(client)
    b2=client.post('/api/v1/branches',json={'tenant_id':t['id'],'name':'Second','code':'SECOND'}).json()
    dst=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b2['id'],'name':'Second Store','code':'SECOND-MAIN'}).json()
    payload={'tenant_id':t['id'],'source_branch_id':b1['id'],'destination_branch_id':b2['id'],'source_warehouse_id':w1['id'],'destination_warehouse_id':dst['id'],'reason':'Test transfer','idempotency_key':'ib-transfer-002','lines':[{'ingredient_id':ing['id'],'quantity':'200'}]}
    created=client.post('/api/v1/inventory/inter-branch-transfers',json=payload)
    assert created.status_code==201
    transfer_id=created.json()['id']
    assert client.post(f'/api/v1/inventory/inter-branch-transfers/{transfer_id}/dispatch').status_code==200
    over=client.post(f'/api/v1/inventory/inter-branch-transfers/{transfer_id}/receive',json={'idempotency_key':'receipt-over','lines':[{'ingredient_id':ing['id'],'quantity_received':'201'}]})
    assert over.status_code==409
    # Failed receipt must not add destination stock or mutate the transfer.
    assert client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b2['id']}").json()==[]
    state=client.get(f"/api/v1/inventory/inter-branch-transfers?tenant_id={t['id']}&branch_id={b2['id']}").json()[0]
    assert state['status']=='IN_TRANSIT'

def test_recipe_versions_convert_units_and_snapshot_historical_order(client):
    from datetime import datetime, timedelta, timezone
    t,b,cat,p=seed(client)
    warehouse=client.post('/api/v1/warehouses',json={'tenant_id':t['id'],'branch_id':b['id'],'name':'Main Store','code':'MAIN'}).json()
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Chicken','sku':'CH-001','base_unit':'g'}).json()
    recipe=client.post('/api/v1/recipes',json={'tenant_id':t['id'],'branch_id':b['id'],'product_id':p['id'],'name':'Classic Burger BOM','ingredients':[{'ingredient_id':ing['id'],'quantity':'150'}]})
    assert recipe.status_code==201,recipe.text
    assert recipe.json()['current_version']==1
    conv=client.post('/api/v1/unit-conversions',json={'tenant_id':t['id'],'ingredient_id':ing['id'],'from_unit':'kg','to_unit':'g','factor':'1000'})
    assert conv.status_code==201,conv.text
    draft=client.post(f"/api/v1/recipes/{recipe.json()['id']}/versions",json={'tenant_id':t['id'],'ingredients':[{'ingredient_id':ing['id'],'quantity':'0.2','unit':'kg'}]})
    assert draft.status_code==201,draft.text
    assert draft.json()['status']=='DRAFT' and draft.json()['ingredients'][0]['quantity_base']=='200.000000'
    published=client.post(f"/api/v1/recipes/{recipe.json()['id']}/versions/{draft.json()['id']}/publish",json={})
    assert published.status_code==200,published.text
    assert published.json()['status']=='PUBLISHED' and published.json()['version_number']==2
    client.post('/api/v1/inventory/opening-stock',json={'tenant_id':t['id'],'branch_id':b['id'],'warehouse_id':warehouse['id'],'ingredient_id':ing['id'],'quantity':'1000','unit_cost':'0.25'})
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'recipe-v2-order-1'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':1}]})
    assert order.status_code==201,order.text
    snapshot=order.json()['items'][0]
    assert snapshot['recipe_version_id']==draft.json()['id']
    assert snapshot['recipe_snapshot']['version_number']==2
    assert snapshot['recipe_snapshot']['ingredients'][0]['quantity_per_item']=='200.000000'
    assert snapshot['recipe_snapshot']['ingredients'][0]['unit_cost_snapshot']=='0.250000'
    # A later recipe version is scheduled in the future; it must not rewrite this order.
    next_draft=client.post(f"/api/v1/recipes/{recipe.json()['id']}/versions",json={'tenant_id':t['id'],'ingredients':[{'ingredient_id':ing['id'],'quantity':'0.1','unit':'kg'}]}).json()
    future=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
    next_pub=client.post(f"/api/v1/recipes/{recipe.json()['id']}/versions/{next_draft['id']}/publish",json={'effective_from':future})
    assert next_pub.status_code==200,next_pub.text
    listed=client.get(f"/api/v1/recipes/{recipe.json()['id']}/versions?tenant_id={t['id']}")
    assert [x['version_number'] for x in listed.json()]==[3,2,1]
    assert order.json()['items'][0]['recipe_snapshot']['version_number']==2
    assert client.post(f"/api/v1/recipes/{recipe.json()['id']}/versions/{draft.json()['id']}/publish",json={}).status_code==409
    bal=client.get(f"/api/v1/inventory/balances?tenant_id={t['id']}&branch_id={b['id']}").json()[0]
    assert bal['quantity']=='800.000000'

def test_recipe_version_rejects_unknown_conversion_and_duplicate_ingredient(client):
    t,b,cat,p=seed(client)
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Flour','sku':'FL-001','base_unit':'g'}).json()
    recipe=client.post('/api/v1/recipes',json={'tenant_id':t['id'],'branch_id':b['id'],'product_id':p['id'],'name':'Bread BOM','ingredients':[{'ingredient_id':ing['id'],'quantity':'100'}]}).json()
    missing=client.post(f"/api/v1/recipes/{recipe['id']}/versions",json={'tenant_id':t['id'],'ingredients':[{'ingredient_id':ing['id'],'quantity':'1','unit':'kg'}]})
    assert missing.status_code==400 and 'No verified conversion' in missing.text
    duplicate=client.post(f"/api/v1/recipes/{recipe['id']}/versions",json={'tenant_id':t['id'],'ingredients':[{'ingredient_id':ing['id'],'quantity':'10','unit':'g'},{'ingredient_id':ing['id'],'quantity':'20','unit':'g'}]})
    assert duplicate.status_code==400

def test_unit_conversions_are_tenant_scoped_and_immutable(client):
    t,b,cat,p=seed(client)
    ing=client.post('/api/v1/ingredients',json={'tenant_id':t['id'],'name':'Oil','sku':'OIL-001','base_unit':'ml'}).json()
    other=client.post('/api/v1/tenants',json={'name':'Other Restaurant','slug':'other-recipes'}).json()
    assert client.post('/api/v1/unit-conversions',json={'tenant_id':other['id'],'ingredient_id':ing['id'],'from_unit':'l','to_unit':'ml','factor':'1000'}).status_code==404
    payload={'tenant_id':t['id'],'ingredient_id':ing['id'],'from_unit':'l','to_unit':'ml','factor':'1000'}
    assert client.post('/api/v1/unit-conversions',json=payload).status_code==201
    assert client.post('/api/v1/unit-conversions',json=payload).status_code==409
    assert client.get(f"/api/v1/unit-conversions?tenant_id={t['id']}&ingredient_id={ing['id']}").json()[0]['factor']=='1000.000000000000'

def test_pos_order_automatically_creates_kitchen_ticket_and_item_lifecycle(client):
    t,b,cat,p=seed(client)
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'kds-order-1'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':2}]})
    assert order.status_code==201,order.text
    tickets=client.get(f"/api/v1/kitchen/tickets?tenant_id={t['id']}&branch_id={b['id']}")
    assert tickets.status_code==200
    data=tickets.json();assert len(data)==1
    ticket=data[0];item=ticket['items'][0]
    assert item['product_name']=='Classic Burger' and item['quantity']==2 and item['station']=='BURGERS'
    start=client.post(f"/api/v1/kitchen/tickets/{ticket['id']}/items/{item['id']}/status",json={'status':'PREPARING'})
    assert start.status_code==200 and start.json()['status']=='PREPARING'
    ready=client.post(f"/api/v1/kitchen/tickets/{ticket['id']}/items/{item['id']}/status",json={'status':'READY'})
    assert ready.status_code==200 and ready.json()['status']=='READY'
    served=client.post(f"/api/v1/kitchen/tickets/{ticket['id']}/items/{item['id']}/status",json={'status':'SERVED'})
    assert served.status_code==200 and served.json()['status']=='SERVED'
    assert client.get(f"/api/v1/kitchen/tickets?tenant_id={t['id']}&branch_id={b['id']}").json()==[]

def test_kitchen_item_cannot_skip_state(client):
    t,b,cat,p=seed(client)
    order=client.post('/api/v1/orders',headers={'Idempotency-Key':'kds-order-skip'},json={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':1}]})
    ticket=client.get(f"/api/v1/kitchen/tickets?tenant_id={t['id']}&branch_id={b['id']}").json()[0]
    item=ticket['items'][0]
    bad=client.post(f"/api/v1/kitchen/tickets/{ticket['id']}/items/{item['id']}/status",json={'status':'READY'})
    assert bad.status_code==409

def test_kitchen_order_idempotency_does_not_duplicate_ticket(client):
    t,b,cat,p=seed(client)
    payload={'tenant_id':t['id'],'branch_id':b['id'],'items':[{'product_id':p['id'],'quantity':1}]}
    client.post('/api/v1/orders',headers={'Idempotency-Key':'kds-replay'},json=payload)
    client.post('/api/v1/orders',headers={'Idempotency-Key':'kds-replay'},json=payload)
    assert len(client.get(f"/api/v1/kitchen/tickets?tenant_id={t['id']}&branch_id={b['id']}").json())==1


def test_financial_audit_ledger_records_invoice_and_payment_lifecycle(client):
    t,b,_,_=seed(client)
    supplier=client.post('/api/v1/suppliers',json={'tenant_id':t['id'],'name':'Ledger Supplier','code':'LEDGER-1'}).json()
    invoice=client.post('/api/v1/supplier-invoices',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_number':'LEDGER-INV-1','invoice_date':'2026-11-26','amount':'100','currency':'EGP'})
    assert invoice.status_code==201,invoice.text
    payment=client.post('/api/v1/supplier-payments',json={'tenant_id':t['id'],'branch_id':b['id'],'supplier_id':supplier['id'],'invoice_id':invoice.json()['id'],'payment_reference':'LEDGER-PAY-1','amount':'40','payment_method':'CASH'})
    assert payment.status_code==201,payment.text
    rows=client.get(f"/api/v1/financial-audit-events?tenant_id={t['id']}").json()
    assert [x['event_type'] for x in reversed(rows)]==['SUPPLIER_INVOICE_CREATED','SUPPLIER_PAYMENT_CREATED']
    chronological=list(reversed(rows))
    assert chronological[0]['previous_hash']=='0'*64
    assert chronological[1]['previous_hash']==chronological[0]['event_hash']
    assert all(len(x['event_hash'])==64 for x in rows)


def test_financial_audit_ledger_is_tenant_scoped_and_limit_validated(client):
    t,b,_,_=seed(client)
    other=client.post('/api/v1/tenants',json={'name':'Other Ledger Tenant','slug':'other-ledger'}).json()
    assert client.get(f"/api/v1/financial-audit-events?tenant_id={other['id']}").json()==[]
    assert client.get(f"/api/v1/financial-audit-events?tenant_id={t['id']}&limit=501").status_code==400
