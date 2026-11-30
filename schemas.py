from decimal import Decimal
from datetime import datetime
from pydantic import BaseModel, Field
class TenantIn(BaseModel): name:str=Field(min_length=2,max_length=160); slug:str=Field(min_length=2,max_length=80)
class BranchIn(BaseModel): tenant_id:int; name:str; code:str
class CategoryIn(BaseModel): tenant_id:int; name:str
class ProductIn(BaseModel): tenant_id:int; category_id:int|None=None; name:str; sku:str; price:Decimal=Field(gt=0); description:str|None=None
class OrderLineIn(BaseModel): product_id:int; quantity:int=Field(gt=0,le=1000)
class OrderIn(BaseModel): tenant_id:int; branch_id:int; order_type:str='TAKEAWAY'; items:list[OrderLineIn]=Field(min_length=1); discount:Decimal=Field(default=Decimal('0'),ge=0)
class PaymentIn(BaseModel): method:str; amount:Decimal=Field(gt=0)

class WarehouseIn(BaseModel): tenant_id:int; branch_id:int; name:str=Field(min_length=1,max_length=160); code:str=Field(min_length=1,max_length=40)
class IngredientIn(BaseModel): tenant_id:int; name:str=Field(min_length=1,max_length=160); sku:str=Field(min_length=1,max_length=80); base_unit:str=Field(min_length=1,max_length=24)
class RecipeLineIn(BaseModel): ingredient_id:int; quantity:Decimal=Field(gt=0)
class RecipeIn(BaseModel): tenant_id:int; branch_id:int; product_id:int; name:str=Field(min_length=1,max_length=160); ingredients:list[RecipeLineIn]=Field(min_length=1)
class RecipeVersionLineIn(BaseModel): ingredient_id:int; quantity:Decimal=Field(gt=0); unit:str=Field(min_length=1,max_length=24)
class RecipeVersionIn(BaseModel): tenant_id:int; ingredients:list[RecipeVersionLineIn]=Field(min_length=1)
class RecipePublishIn(BaseModel): effective_from:datetime|None=None
class UnitConversionIn(BaseModel): tenant_id:int; ingredient_id:int; from_unit:str=Field(min_length=1,max_length=24); to_unit:str=Field(min_length=1,max_length=24); factor:Decimal=Field(gt=0,le=Decimal('1000000000'))
class OpeningStockIn(BaseModel): tenant_id:int; branch_id:int; warehouse_id:int; ingredient_id:int; quantity:Decimal=Field(gt=0); unit_cost:Decimal=Field(ge=0)

class SupplierIn(BaseModel):
    tenant_id:int
    name:str=Field(min_length=1,max_length=160)
    code:str=Field(min_length=1,max_length=40)
    contact_name:str|None=Field(default=None,max_length=160)
    email:str|None=Field(default=None,max_length=254)
    phone:str|None=Field(default=None,max_length=40)
    website:str|None=Field(default=None,max_length=255)
    billing_address:str|None=Field(default=None,max_length=1000)
    shipping_address:str|None=Field(default=None,max_length=1000)
    tax_country_code:str=Field(default='EG',min_length=2,max_length=2)
    tax_registration_number:str|None=Field(default=None,max_length=80)
    commercial_registration_number:str|None=Field(default=None,max_length=80)
    payment_terms_days:int=Field(default=30,ge=0,le=365)
    default_currency:str=Field(default='EGP',min_length=3,max_length=3)
    preferred_payment_method:str=Field(default='BANK_TRANSFER',max_length=24)
    credit_limit:Decimal=Field(default=Decimal('0'),ge=0)
    lead_time_days:int=Field(default=0,ge=0,le=365)
    notes:str|None=Field(default=None,max_length=1000)
    bank_details:dict|None=None
class PurchaseOrderLineIn(BaseModel): ingredient_id:int; quantity:Decimal=Field(gt=0); unit_cost:Decimal=Field(ge=0)
class PurchaseOrderIn(BaseModel): tenant_id:int; branch_id:int; warehouse_id:int; supplier_id:int; lines:list[PurchaseOrderLineIn]=Field(min_length=1)
class GoodsReceiptLineIn(BaseModel): purchase_order_line_id:int; quantity:Decimal=Field(gt=0)
class GoodsReceiptIn(BaseModel): tenant_id:int; branch_id:int; lines:list[GoodsReceiptLineIn]=Field(min_length=1)

class ShiftOpenIn(BaseModel):
    tenant_id:int
    branch_id:int
    cashier_ref:str=Field(min_length=1,max_length=80)
    cashier_name:str=Field(min_length=1,max_length=160)
    opening_cash:Decimal=Field(ge=0)
class CashMovementIn(BaseModel):
    tenant_id:int
    branch_id:int
    movement_type:str
    amount:Decimal=Field(gt=0)
    reason:str=Field(min_length=2,max_length=240)
class ShiftCloseIn(BaseModel):
    tenant_id:int
    branch_id:int
    counted_cash:Decimal=Field(ge=0)

class SupplierReturnLineIn(BaseModel):
    goods_receipt_line_id:int
    quantity:Decimal=Field(gt=0)
class SupplierReturnIn(BaseModel):
    tenant_id:int
    branch_id:int
    reason:str=Field(min_length=3,max_length=500)
    lines:list[SupplierReturnLineIn]=Field(min_length=1)
