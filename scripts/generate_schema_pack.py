"""Generate data/ examples and json_schemas/ for 租事大吉 JSON Schema v1."""
import json, os, sys

ROOT = sys.argv[1]
DATA = os.path.join(ROOT, "data")
SCH = os.path.join(ROOT, "json_schemas")
TODAY = "2026-10-22"
DRAFT = "https://json-schema.org/draft/2020-12/schema"

# ---------------------------------------------------------------- enums
PET = ["allowed", "not_allowed", "negotiable", "unknown"]
ROOM = ["independent_studio", "shared_studio", "shared_room", "whole_unit", "unknown"]
STATUS = ["completed", "partial", "needs_clarification", "failed"]
HC = ["pass", "fail", "pending"]
CATEGORY = ["recommended", "pending", "excluded"]
RISK = ["low", "medium", "high"]
MODE = ["transit", "walking", "bicycling", "driving"]
SOURCE = ["synthetic", "manual_copy", "user_url", "open_data", "authorized_api"]
FETCH = ["ok", "partial", "failed"]
AGENT = ["supervisor", "requirement", "discovery", "cost_commute", "risk", "comparison"]
ELEC = ["per_degree", "included", "fixed", "unknown"]
EQUIP = ["washing_machine", "air_conditioner", "refrigerator", "water_heater", "internet",
         "bed", "desk", "wardrobe", "elevator", "dryer", "tv", "cable_tv", "balcony", "kitchen"]

# ---------------------------------------------------------------- schema helpers
def money(desc):
    return {"type": ["integer", "null"], "minimum": 0,
            "description": f"{desc}（新台幣整數；0 = 確定免費，null = 未知）"}

def num_or_null(desc, minimum=0):
    return {"type": ["number", "null"], "minimum": minimum, "description": desc}

def int_or_null(desc, minimum=0):
    return {"type": ["integer", "null"], "minimum": minimum, "description": desc}

def str_or_null(desc):
    return {"type": ["string", "null"], "description": desc}

def enum(values, desc, nullable=False):
    s = {"type": "string", "enum": values, "description": desc}
    if nullable:
        s = {"anyOf": [{"type": "string", "enum": values}, {"type": "null"}], "description": desc}
    return s

def arr(items, desc, unique=True):
    s = {"type": "array", "items": items, "description": desc}
    if unique:
        s["uniqueItems"] = True
    return s

def strarr(desc):
    return arr({"type": "string"}, desc)

def obj(props, required, desc, additional=False):
    return {"type": "object", "description": desc, "properties": props,
            "required": required, "additionalProperties": additional}

def schema(sid, title, desc, body):
    return {"$schema": DRAFT, "$id": f"https://rent-luck.local/schemas/{sid}.schema.json",
            "title": title, "description": desc, **body}

def list_schema(sid, title, desc, item, min_items=1):
    return schema(sid, title, desc, {"type": "array", "minItems": min_items, "items": item})

ID = {"type": "string", "pattern": "^[A-Z0-9-]+$"}
LISTING_ID = {"type": "string", "pattern": "^(SYN|MAN|URL|OD|API)-L[0-9]{3,}$",
              "description": "房源 ID；前綴代表來源：SYN 合成、MAN 人工抄錄、URL 使用者貼網址、OD 開放資料、API 授權介接"}
DATETIME = {"type": "string", "format": "date-time"}
DATE = {"type": "string", "format": "date"}

# ================================================================ E3 listings
LISTING_PROPS = {
    "listing_id": LISTING_ID,
    "source_type": enum(SOURCE, "資料來源類型"),
    "source_id": {"type": "string", "description": "對應 source_metadata.json 的 source_id"},
    "source_url": str_or_null("原始頁面網址；合成資料為 null"),
    "source_date": DATE | {"description": "資料擷取或產生日期"},
    "fetch_status": enum(FETCH, "頁面讀取狀態"),
    "title": {"type": "string", "description": "刊登標題"},
    "raw_description": {"type": "string", "description": "刊登內文原文，供 Risk Agent 做語意比對"},
    "address": obj({
        "city": {"type": "string"},
        "district": {"type": "string"},
        "street": str_or_null("路段；未提供為 null"),
        "full_address": str_or_null("完整地址；通常刊登不提供"),
        "approximate": {"type": "boolean", "description": "true 表示地址不完整，通勤時間為近似值"},
    }, ["city", "district", "street", "full_address", "approximate"], "地點"),
    "rent": {"type": "integer", "minimum": 1, "description": "月租金（新台幣）"},
    "management_fee": money("每月管理費"),
    "deposit": money("押金總額"),
    "deposit_months": num_or_null("押金月數；與 deposit 擇一必有，另一個可為 null"),
    "size_ping": num_or_null("坪數", 0),
    "room_type": enum(ROOM, "房型"),
    "floor": int_or_null("所在樓層"),
    "total_floors": int_or_null("總樓層"),
    "elevator": {"type": ["boolean", "null"], "description": "有無電梯；null = 未知"},
    "pet_policy": enum(PET, "寵物規定；negotiable（須議）不等於 allowed"),
    "pet_policy_raw": str_or_null("刊登原文中關於寵物的句子，作為證據"),
    "equipment": arr(enum(EQUIP, "設備"), "刊登提供的設備"),
    "electricity_fee": money("每月電費"),
    "electricity_billing": enum(ELEC, "電費計算方式", nullable=True),
    "electricity_rate_per_degree": num_or_null("每度電價；per_degree 時填寫"),
    "water_fee": money("每月水費"),
    "internet_fee": money("每月網路費"),
    "min_lease_months": int_or_null("最短租期（月）"),
    "available_from": {"anyOf": [DATE, {"type": "null"}], "description": "可入住日期"},
    "missing_fields": strarr("刊登未提供的欄位名稱清單，與值為 null 的欄位一致"),
    "notes": str_or_null("擷取備註"),
}
LISTING_REQUIRED = ["listing_id", "source_type", "source_id", "source_url", "source_date", "fetch_status",
                    "title", "raw_description", "address", "rent", "management_fee", "deposit",
                    "deposit_months", "size_ping", "room_type", "floor", "total_floors", "elevator",
                    "pet_policy", "pet_policy_raw", "equipment", "electricity_fee", "electricity_billing",
                    "electricity_rate_per_degree", "water_fee", "internet_fee", "min_lease_months",
                    "available_from", "missing_fields"]
LISTING_SCHEMA = obj(LISTING_PROPS, LISTING_REQUIRED, "標準化房源")


def listing(**kw):
    base = dict(source_type="synthetic", source_id="SRC-SYN-001", source_url=None, source_date=TODAY,
                fetch_status="ok", floor=None, total_floors=None, elevator=None, pet_policy_raw=None,
                electricity_fee=None, electricity_billing=None, electricity_rate_per_degree=None,
                water_fee=None, internet_fee=None, min_lease_months=None, available_from=None,
                deposit_months=None, notes=None)
    base.update(kw)
    tracked = ["management_fee", "deposit", "size_ping", "floor", "elevator", "pet_policy",
               "electricity_billing", "water_fee", "internet_fee", "min_lease_months"]
    missing = [f for f in tracked if base.get(f) is None or base.get(f) == "unknown"]
    base["missing_fields"] = missing
    return base

LISTINGS = [
    listing(listing_id="SYN-L001", title="示範：文山區獨立套房 近政大 可議寵物",
            raw_description="指南路二段獨立套房，約8坪，三樓無電梯。月租15000元，管理費1000元，押金兩個月。附洗衣機、冷氣、冰箱、熱水器。寵物可議。水電另計。",
            address=dict(city="臺北市", district="文山區", street="指南路二段", full_address=None, approximate=True),
            rent=15000, management_fee=1000, deposit=30000, deposit_months=2, size_ping=8,
            room_type="independent_studio", floor=3, total_floors=5, elevator=False,
            pet_policy="negotiable", pet_policy_raw="寵物可議。",
            equipment=["washing_machine", "air_conditioner", "refrigerator", "water_heater"],
            min_lease_months=12, notes="水電「另計」但未說明金額，水費與電費保留 null。"),
    listing(listing_id="SYN-L002", title="示範：木柵路電梯套房 可養貓 含網路",
            raw_description="木柵路三段電梯大樓獨立套房10坪，七樓。租金18000含管理費，押金兩個月36000。可養貓。電費每度5元，水費與網路由房東負擔。洗衣機、冷氣、冰箱、熱水器、床、書桌、衣櫃齊全。最短租一年。",
            address=dict(city="臺北市", district="文山區", street="木柵路三段", full_address=None, approximate=True),
            rent=18000, management_fee=0, deposit=36000, deposit_months=2, size_ping=10,
            room_type="independent_studio", floor=7, total_floors=12, elevator=True,
            pet_policy="allowed", pet_policy_raw="可養貓。",
            equipment=["washing_machine", "air_conditioner", "refrigerator", "water_heater",
                       "bed", "desk", "wardrobe", "elevator", "internet"],
            electricity_billing="per_degree", electricity_rate_per_degree=5, water_fee=0, internet_fee=0,
            min_lease_months=12, available_from="2026-11-01"),
    listing(listing_id="SYN-L003", title="示範：興隆路超值分租套房 可養寵物",
            raw_description="興隆路二段分租套房約6坪，月租9500元。冷氣、熱水器。本物件禁止飼養寵物，請勿詢問。其餘細節來電洽詢。",
            address=dict(city="臺北市", district="文山區", street="興隆路二段", full_address=None, approximate=True),
            rent=9500, management_fee=None, deposit=None, size_ping=6,
            room_type="shared_studio", pet_policy="unknown",
            pet_policy_raw="標題：可養寵物；內文：本物件禁止飼養寵物，請勿詢問。",
            equipment=["air_conditioner", "water_heater"],
            notes="標題與內文對寵物規定矛盾；管理費、押金、水電皆未揭露。"),
    listing(listing_id="SYN-L004", title="示範：萬芳社區全新裝潢套房",
            raw_description="萬芳路全新裝潢獨立套房12坪，五樓有電梯。月租22000，管理費1500，押金兩個月。不可養寵物。全套家電含洗衣機、烘衣機。水費每月100元，電費每度5.5元。",
            address=dict(city="臺北市", district="文山區", street="萬芳路", full_address=None, approximate=True),
            rent=22000, management_fee=1500, deposit=44000, deposit_months=2, size_ping=12,
            room_type="independent_studio", floor=5, total_floors=9, elevator=True,
            pet_policy="not_allowed", pet_policy_raw="不可養寵物。",
            equipment=["washing_machine", "dryer", "air_conditioner", "refrigerator", "water_heater", "elevator"],
            electricity_billing="per_degree", electricity_rate_per_degree=5.5, water_fee=100,
            min_lease_months=12),
    listing(listing_id="SYN-L005", title="示範：政大一街雅房 走路到校",
            raw_description="政大一街雅房4坪，與房東同住，共用衛浴與洗衣機。月租8500含水費，管理費500。押金兩個月。禁養寵物。電費平均分攤。",
            address=dict(city="臺北市", district="文山區", street="政大一街", full_address=None, approximate=True),
            rent=8500, management_fee=500, deposit=17000, deposit_months=2, size_ping=4,
            room_type="shared_room", floor=2, total_floors=4, elevator=False,
            pet_policy="not_allowed", pet_policy_raw="禁養寵物。",
            equipment=["air_conditioner", "water_heater"], water_fee=0,
            electricity_billing="unknown", notes="洗衣機為共用，不列入設備；電費「平均分攤」金額未知。"),
]

SOURCE_METADATA = [
    {"source_id": "SRC-SYN-001", "source_type": "synthetic", "name": "合成示範房源",
     "url": None, "retrieved_at": TODAY, "retrieved_by": "E3",
     "terms_note": "由組員依文山區常見刊登格式自行撰寫，非真實可租物件，demo 時須標示。",
     "listing_ids": [l["listing_id"] for l in LISTINGS]},
]

# ================================================================ E2 requirements
REQUIREMENT_CASES = [
    {"case_id": "Q001", "raw_input": "房租兩萬元以下，一定要能養貓，希望搭公車到政大20分鐘內，最好有洗衣機。", "tags": ["pet", "budget_rent", "commute"]},
    {"case_id": "Q002", "raw_input": "每個月全部開銷不想超過一萬五，走路到學校，不養寵物。", "tags": ["budget_total", "walking", "incomplete"]},
    {"case_id": "Q003", "raw_input": "想找獨立套房，預算一萬八含管理費，要有電梯跟冷氣，通勤三十分鐘內都可以，有沒有洗衣機無所謂。", "tags": ["room_type", "must_have", "budget_total"]},
]

def req_gt(case_id, hard, soft, needs, questions, assumptions):
    base_hard = dict(rent_budget_max=None, total_monthly_budget_max=None, pet_required=False, pet_type=None,
                     commute_max_minutes=None, commute_mode=None, room_types=[], must_have_equipment=[],
                     location_districts=["文山區"])
    base_hard.update(hard)
    base_soft = dict(nice_to_have_equipment=[], preferred_room_types=[], other=[])
    base_soft.update(soft)
    return {"case_id": case_id, "hard_constraints": base_hard, "soft_preferences": base_soft,
            "needs_clarification": needs, "clarification_questions": questions, "assumptions": assumptions}

REQUIREMENT_GT = [
    req_gt("Q001", dict(rent_budget_max=20000, pet_required=True, pet_type="cat", commute_max_minutes=20, commute_mode="transit"),
           dict(nice_to_have_equipment=["washing_machine"]), False, [], []),
    req_gt("Q002", dict(total_monthly_budget_max=15000, pet_required=False, commute_mode="walking"),
           {}, True, ["走路到學校大約可以接受幾分鐘？", "想找套房、雅房還是不限？"], []),
    req_gt("Q003", dict(total_monthly_budget_max=18000, room_types=["independent_studio"], must_have_equipment=["elevator", "air_conditioner"], commute_max_minutes=30, commute_mode="transit"),
           {}, False, [], ["使用者未指定交通方式，預設為大眾運輸（transit）。", "「預算一萬八含管理費」解讀為租金加管理費上限 18000，記為 total_monthly_budget_max。"]),
]

HARD_SCHEMA = obj({
    "rent_budget_max": money("租金上限"),
    "total_monthly_budget_max": money("每月總支出上限（租金+管理費+已知固定費用）"),
    "pet_required": {"type": "boolean"},
    "pet_type": str_or_null("寵物種類"),
    "commute_max_minutes": int_or_null("通勤上限（分鐘）"),
    "commute_mode": enum(MODE, "交通方式", nullable=True),
    "room_types": arr(enum(ROOM, ""), "可接受房型；空陣列 = 不限"),
    "must_have_equipment": arr(enum(EQUIP, ""), "必要設備"),
    "location_districts": strarr("目標行政區"),
}, ["rent_budget_max", "total_monthly_budget_max", "pet_required", "pet_type", "commute_max_minutes",
    "commute_mode", "room_types", "must_have_equipment", "location_districts"], "Hard Constraints")
SOFT_SCHEMA = obj({
    "nice_to_have_equipment": arr(enum(EQUIP, ""), "加分設備"),
    "preferred_room_types": arr(enum(ROOM, ""), "偏好房型"),
    "other": strarr("其他自由描述偏好"),
}, ["nice_to_have_equipment", "preferred_room_types", "other"], "Soft Preferences")
REQ_PROFILE_SCHEMA = obj({
    "case_id": ID, "hard_constraints": HARD_SCHEMA, "soft_preferences": SOFT_SCHEMA,
    "needs_clarification": {"type": "boolean"}, "clarification_questions": strarr("需追問的問題"),
    "assumptions": strarr("解析時採用的假設"),
}, ["case_id", "hard_constraints", "soft_preferences", "needs_clarification", "clarification_questions", "assumptions"], "需求解析結果")

# ================================================================ E4 costs
COST_CASES = [
    {"case_id": "C001", "listing_id": "SYN-L001", "rent": 15000, "management_fee": 1000, "deposit": 30000,
     "electricity_fee": None, "electricity_billing": None, "electricity_rate_per_degree": None,
     "water_fee": None, "internet_fee": None, "transportation_cost": None},
    {"case_id": "C002", "listing_id": "SYN-L002", "rent": 18000, "management_fee": 0, "deposit": 36000,
     "electricity_fee": None, "electricity_billing": "per_degree", "electricity_rate_per_degree": 5,
     "water_fee": 0, "internet_fee": 0, "transportation_cost": None},
]
COST_GT = [
    {"case_id": "C001", "known_monthly_cost": 16000, "move_in_funds_known": 46000,
     "unknown_cost_items": ["electricity_fee", "water_fee", "internet_fee", "transportation_cost"],
     "estimated_total_monthly_cost": 17510,
     "assumptions": [
         {"item": "electricity_fee", "assumed_value": 750, "basis": "150 度 × 5 元/度（文山區套房常見電價）"},
         {"item": "water_fee", "assumed_value": 100, "basis": "套房常見固定水費"},
         {"item": "internet_fee", "assumed_value": 0, "basis": "未提及，暫不計入，待確認"},
         {"item": "transportation_cost", "assumed_value": 660, "basis": "公車 15 元 × 2 趟 × 22 天"}]},
    {"case_id": "C002", "known_monthly_cost": 18000, "move_in_funds_known": 54000,
     "unknown_cost_items": ["electricity_fee", "transportation_cost"],
     "estimated_total_monthly_cost": 19410,
     "assumptions": [
         {"item": "electricity_fee", "assumed_value": 750, "basis": "150 度 × 5 元/度（刊登電價）"},
         {"item": "transportation_cost", "assumed_value": 660, "basis": "公車 15 元 × 2 趟 × 22 天"}]},
]
COST_CASE_SCHEMA = obj({
    "case_id": ID, "listing_id": LISTING_ID, "rent": {"type": "integer", "minimum": 1},
    "management_fee": money("管理費"), "deposit": money("押金"),
    "electricity_fee": money("電費"), "electricity_billing": enum(ELEC, "", nullable=True),
    "electricity_rate_per_degree": num_or_null("每度電價"),
    "water_fee": money("水費"), "internet_fee": money("網路費"), "transportation_cost": money("每月交通費"),
}, ["case_id", "listing_id", "rent", "management_fee", "deposit", "electricity_fee", "electricity_billing",
    "electricity_rate_per_degree", "water_fee", "internet_fee", "transportation_cost"], "成本計算題目")
COST_GT_SCHEMA = obj({
    "case_id": ID,
    "known_monthly_cost": {"type": "integer", "minimum": 0, "description": "確定的每月支出：租金 + 所有已知（非 null）月費用"},
    "move_in_funds_known": {"type": "integer", "minimum": 0, "description": "入住資金：押金 + 第一個月 known_monthly_cost"},
    "unknown_cost_items": strarr("值為 null 的費用欄位"),
    "estimated_total_monthly_cost": int_or_null("含假設的預估總成本；若不估算為 null"),
    "assumptions": arr(obj({"item": {"type": "string"}, "assumed_value": {"type": "integer", "minimum": 0},
                            "basis": {"type": "string"}}, ["item", "assumed_value", "basis"], "單一假設"),
                       "每個未知項目的假設", unique=False),
}, ["case_id", "known_monthly_cost", "move_in_funds_known", "unknown_cost_items",
    "estimated_total_monthly_cost", "assumptions"], "成本計算標準答案")

NCCU = "國立政治大學（臺北市文山區指南路二段64號）"
COMMUTE_CASES = [
    {"case_id": "T001", "listing_id": "SYN-L001", "origin_address": "臺北市文山區指南路二段", "origin_approximate": True,
     "destination": NCCU, "mode": "transit", "departure_time": "2026-10-27T08:00:00+08:00"},
    {"case_id": "T002", "listing_id": "SYN-L002", "origin_address": "臺北市文山區木柵路三段", "origin_approximate": True,
     "destination": NCCU, "mode": "transit", "departure_time": "2026-10-27T08:00:00+08:00"},
]
TEST_ROUTES = [
    {"case_id": "T001", "listing_id": "SYN-L001", "mode": "transit", "duration_minutes": 12, "distance_km": 1.6,
     "status": "ok", "approximate": True, "api": "google_routes", "verified_by_api": False,
     "queried_at": None, "notes": "示範值，尚未實際呼叫 API；E4 串接後以真實結果覆蓋。"},
    {"case_id": "T002", "listing_id": "SYN-L002", "mode": "transit", "duration_minutes": 18, "distance_km": 3.2,
     "status": "ok", "approximate": True, "api": "google_routes", "verified_by_api": False,
     "queried_at": None, "notes": "示範值，尚未實際呼叫 API。"},
]
COMMUTE_CASE_SCHEMA = obj({
    "case_id": ID, "listing_id": LISTING_ID, "origin_address": {"type": "string"},
    "origin_approximate": {"type": "boolean"}, "destination": {"type": "string"},
    "mode": enum(MODE, "交通方式"), "departure_time": DATETIME,
}, ["case_id", "listing_id", "origin_address", "origin_approximate", "destination", "mode", "departure_time"], "通勤查詢題目")
ROUTE_SCHEMA = obj({
    "case_id": ID, "listing_id": LISTING_ID, "mode": enum(MODE, ""),
    "duration_minutes": int_or_null("通勤分鐘；查詢失敗為 null"),
    "distance_km": num_or_null("距離公里"),
    "status": enum(["ok", "failed", "no_route"], "查詢狀態"),
    "approximate": {"type": "boolean", "description": "起點地址不完整時為 true"},
    "api": {"type": "string"}, "verified_by_api": {"type": "boolean", "description": "false 表示為示範值"},
    "queried_at": {"anyOf": [DATETIME, {"type": "null"}]},
    "notes": str_or_null(""),
}, ["case_id", "listing_id", "mode", "duration_minutes", "distance_km", "status", "approximate", "api",
    "verified_by_api", "queried_at"], "通勤查詢紀錄")

# ================================================================ E5 risks
def risk_case(cid, l):
    return {"case_id": cid, "listing_id": l["listing_id"], "title": l["title"], "raw_description": l["raw_description"],
            "fields": {k: l[k] for k in ["rent", "management_fee", "deposit", "size_ping", "room_type", "pet_policy",
                                          "electricity_fee", "electricity_billing", "water_fee", "internet_fee"]}}
RISK_CASES = [risk_case("R001", LISTINGS[0]), risk_case("R002", LISTINGS[1]), risk_case("R003", LISTINGS[2])]
RISK_GT = [
    {"case_id": "R001", "listing_id": "SYN-L001",
     "missing_fields": ["electricity_fee", "water_fee", "internet_fee"],
     "triggered_rules": ["RL003", "RL004", "RL005"],
     "inconsistencies": [],
     "price_anomaly": {"flag": False, "reason": "市場參考價資料來源未定，暫不判斷"},
     "risk_level": "medium",
     "verification_questions": ["水電費如何計算？電費每度多少元？", "是否有網路費或第四台費用？", "寵物可議的具體條件是什麼？是否加收押金或清潔費？"]},
    {"case_id": "R002", "listing_id": "SYN-L002",
     "missing_fields": ["electricity_fee"],
     "triggered_rules": [],
     "inconsistencies": [],
     "price_anomaly": {"flag": False, "reason": "市場參考價資料來源未定，暫不判斷"},
     "risk_level": "low",
     "verification_questions": ["可養貓是否有數量限制或額外押金？"]},
    {"case_id": "R003", "listing_id": "SYN-L003",
     "missing_fields": ["management_fee", "deposit", "electricity_billing", "water_fee", "internet_fee"],
     "triggered_rules": ["RL001", "RL002", "RL003", "RL004", "RL006"],
     "inconsistencies": [{"type": "pet_policy", "evidence_title": "可養寵物", "evidence_body": "本物件禁止飼養寵物，請勿詢問。",
                          "description": "標題宣稱可養寵物，內文明確禁止。"}],
     "price_anomaly": {"flag": False, "reason": "市場參考價資料來源未定，暫不判斷"},
     "risk_level": "high",
     "verification_questions": ["到底可不可以養寵物？", "管理費多少？押金幾個月？", "水電網路如何收費？", "「其餘細節來電洽詢」具體包含哪些費用？"]},
]
RISK_RULES = {
    "version": "v1", "updated_at": TODAY,
    "rules": [
        {"rule_id": "RL001", "category": "completeness", "field": "management_fee", "condition": "is_null", "severity": "medium", "message": "管理費未揭露"},
        {"rule_id": "RL002", "category": "completeness", "field": "deposit", "condition": "is_null_and_deposit_months_is_null", "severity": "medium", "message": "押金未揭露"},
        {"rule_id": "RL003", "category": "completeness", "field": "electricity_billing", "condition": "is_null_or_unknown", "severity": "low", "message": "電費計算方式未揭露"},
        {"rule_id": "RL004", "category": "completeness", "field": "water_fee", "condition": "is_null", "severity": "low", "message": "水費未揭露"},
        {"rule_id": "RL005", "category": "fee_disclosure", "field": "raw_description", "condition": "mentions_fee_without_amount", "severity": "medium", "message": "內文提及費用（如「另計」「分攤」）但未給金額"},
        {"rule_id": "RL006", "category": "consistency", "field": "pet_policy", "condition": "llm_title_body_contradiction", "severity": "high", "message": "標題與內文對寵物規定矛盾"},
        {"rule_id": "RL007", "category": "consistency", "field": "room_type", "condition": "llm_title_body_contradiction", "severity": "high", "message": "標題與內文對房型矛盾"},
        {"rule_id": "RL008", "category": "price", "field": "rent", "condition": "below_p25_by_ratio", "threshold": 0.15, "severity": "medium", "message": "租金明顯低於市場參考 p25，需確認是否有未揭露費用"},
        {"rule_id": "RL009", "category": "price", "field": "rent", "condition": "above_p75_by_ratio", "threshold": 0.30, "severity": "low", "message": "租金明顯高於市場參考 p75"},
        {"rule_id": "RL010", "category": "completeness", "field": "address", "condition": "approximate_is_true", "severity": "low", "message": "地址不完整，通勤時間為近似值"},
    ],
    "aggregation": {
        "high": "任一 high 規則觸發",
        "medium": "無 high，且 medium 規則觸發 ≥ 1",
        "low": "其餘",
        "note": "RL010 幾乎所有刊登都會觸發，不計入 medium/high 判定。",
    },
}
RISK_CASE_SCHEMA = obj({
    "case_id": ID, "listing_id": LISTING_ID, "title": {"type": "string"}, "raw_description": {"type": "string"},
    "fields": obj({
        "rent": {"type": "integer"}, "management_fee": money(""), "deposit": money(""), "size_ping": num_or_null(""),
        "room_type": enum(ROOM, ""), "pet_policy": enum(PET, ""), "electricity_fee": money(""),
        "electricity_billing": enum(ELEC, "", nullable=True), "water_fee": money(""), "internet_fee": money(""),
    }, ["rent", "management_fee", "deposit", "size_ping", "room_type", "pet_policy", "electricity_fee",
        "electricity_billing", "water_fee", "internet_fee"], "房源欄位快照"),
}, ["case_id", "listing_id", "title", "raw_description", "fields"], "風險測試題目")
RISK_GT_SCHEMA = obj({
    "case_id": ID, "listing_id": LISTING_ID, "missing_fields": strarr(""),
    "triggered_rules": arr({"type": "string", "pattern": "^RL[0-9]{3}$"}, "觸發的規則 ID"),
    "inconsistencies": arr(obj({"type": {"type": "string"}, "evidence_title": {"type": "string"},
                                "evidence_body": {"type": "string"}, "description": {"type": "string"}},
                               ["type", "evidence_title", "evidence_body", "description"], ""), "矛盾清單", unique=False),
    "price_anomaly": obj({"flag": {"type": "boolean"}, "reason": {"type": "string"}}, ["flag", "reason"], ""),
    "risk_level": enum(RISK, ""), "verification_questions": strarr("需向房東確認的問題"),
}, ["case_id", "listing_id", "missing_fields", "triggered_rules", "inconsistencies", "price_anomaly",
    "risk_level", "verification_questions"], "風險標準答案")
RISK_RULES_SCHEMA = obj({
    "version": {"type": "string"}, "updated_at": DATE,
    "rules": arr(obj({
        "rule_id": {"type": "string", "pattern": "^RL[0-9]{3}$"},
        "category": enum(["completeness", "fee_disclosure", "consistency", "price"], ""),
        "field": {"type": "string"}, "condition": {"type": "string"},
        "threshold": {"type": "number"}, "severity": enum(RISK, ""), "message": {"type": "string"},
    }, ["rule_id", "category", "field", "condition", "severity", "message"], "單一規則"), "規則清單", unique=False),
    "aggregation": obj({"high": {"type": "string"}, "medium": {"type": "string"}, "low": {"type": "string"},
                        "note": {"type": "string"}}, ["high", "medium", "low"], "風險等級彙整規則"),
}, ["version", "updated_at", "rules", "aggregation"], "資訊風險規則")

# ================================================================ E6 comparison
SCORING_CONFIG = {
    "version": "v1-provisional", "updated_at": TODAY,
    "status": "provisional",
    "note": "權重已定（1022 討論）。正規化公式為暫定值，待全組確認後改為 final。",
    "weights": {"cost": 0.35, "commute": 0.30, "preference": 0.20, "completeness": 0.15},
    "normalization": {
        "cost": {"method": "budget_anchored", "basis": "known_monthly_cost 對 total_monthly_budget_max；若無則對 rent_budget_max",
                 "formula": "score = clamp(100 × (budget − cost) / (budget × 0.5), 0, 100)",
                 "note": "成本 ≤ 預算一半得滿分，等於預算得 0 分。"},
        "commute": {"method": "limit_anchored", "basis": "duration_minutes 對 commute_max_minutes",
                    "formula": "score = clamp(100 × (limit − minutes) / (limit × 0.5), 0, 100)",
                    "note": "通勤 ≤ 上限一半得滿分，等於上限得 0 分。"},
        "preference": {"method": "ratio", "formula": "score = 100 × matched_nice_to_have / total_nice_to_have；無偏好時為 100"},
        "completeness": {"method": "ratio",
                         "core_fields": ["management_fee", "deposit", "size_ping", "floor", "elevator", "pet_policy",
                                         "electricity_billing", "water_fee", "internet_fee", "min_lease_months"],
                         "formula": "score = 100 × (1 − missing_core / total_core)"},
    },
    "gating": {
        "excluded_if": "任一硬條件為 fail",
        "pending_if": "無 fail 但任一硬條件為 pending（如 pet_policy = negotiable / unknown，或關鍵成本欄位為 null 導致無法判定預算）",
        "scored": "fail 以外皆計分；pending 者分數僅供參考，另列待確認清單",
        "not_scored_if": "known_monthly_cost 或 duration_minutes 為 null",
    },
}
COMPARISON_CASES = [{
    "case_id": "M001", "requirement_case_id": "Q001",
    "budget_basis": {"field": "rent_budget_max", "value": 20000},
    "commute_limit_minutes": 20,
    "nice_to_have_equipment": ["washing_machine"],
    "candidates": [
        {"listing_id": "SYN-L001", "rent": 15000, "known_monthly_cost": 16000, "duration_minutes": 12,
         "pet_policy": "negotiable", "equipment": ["washing_machine", "air_conditioner", "refrigerator", "water_heater"],
         "missing_core_fields": ["electricity_billing", "water_fee", "internet_fee"], "risk_level": "medium"},
        {"listing_id": "SYN-L002", "rent": 18000, "known_monthly_cost": 18000, "duration_minutes": 18,
         "pet_policy": "allowed", "equipment": ["washing_machine", "air_conditioner", "refrigerator", "water_heater", "bed", "desk", "wardrobe", "elevator", "internet"],
         "missing_core_fields": [], "risk_level": "low"},
        {"listing_id": "SYN-L003", "rent": 9500, "known_monthly_cost": 9500, "duration_minutes": 10,
         "pet_policy": "unknown", "equipment": ["air_conditioner", "water_heater"],
         "missing_core_fields": ["management_fee", "deposit", "floor", "elevator", "pet_policy", "electricity_billing", "water_fee", "internet_fee", "min_lease_months"], "risk_level": "high"},
        {"listing_id": "SYN-L004", "rent": 22000, "known_monthly_cost": 23600, "duration_minutes": 14,
         "pet_policy": "not_allowed", "equipment": ["washing_machine", "dryer", "air_conditioner", "refrigerator", "water_heater", "elevator"],
         "missing_core_fields": ["internet_fee"], "risk_level": "low"},
        {"listing_id": "SYN-L005", "rent": 8500, "known_monthly_cost": 9000, "duration_minutes": 8,
         "pet_policy": "not_allowed", "equipment": ["air_conditioner", "water_heater"],
         "missing_core_fields": ["electricity_billing", "internet_fee", "min_lease_months"], "risk_level": "medium"},
    ],
}]

def hc(rent, pet, commute):
    return {"rent_budget": rent, "pet": pet, "commute": commute}

COMPARISON_GT = [{
    "case_id": "M001",
    "results": [
        {"listing_id": "SYN-L002", "hard_constraints": hc("pass", "pass", "pass"), "category": "recommended", "rank": 1,
         "scores": {"cost": 20.0, "commute": 20.0, "preference": 100.0, "completeness": 100.0, "total": 48.0},
         "reason": "唯一所有硬條件皆符合的房源：明確可養貓、租金在預算內、通勤 18 分鐘。資訊最完整，風險低。成本與通勤分數不高，但無需確認即可考慮。"},
        {"listing_id": "SYN-L003", "hard_constraints": hc("pass", "pending", "pass"), "category": "pending", "rank": None,
         "scores": {"cost": 100.0, "commute": 100.0, "preference": 0.0, "completeness": 10.0, "total": 66.5},
         "reason": "租金最低、通勤最短，但標題與內文對寵物規定矛盾，管理費與押金未揭露，成本可能被低估。須先確認可否養貓與實際費用。"},
        {"listing_id": "SYN-L001", "hard_constraints": hc("pass", "pending", "pass"), "category": "pending", "rank": None,
         "scores": {"cost": 40.0, "commute": 80.0, "preference": 100.0, "completeness": 70.0, "total": 68.5},
         "reason": "寵物可議，需確認養貓條件。租金與通勤合理，有洗衣機，但水電費未揭露。"},
        {"listing_id": "SYN-L004", "hard_constraints": hc("fail", "fail", "pass"), "category": "excluded", "rank": None,
         "scores": None, "reason": "租金 22000 超過預算 20000，且明確不可養寵物。"},
        {"listing_id": "SYN-L005", "hard_constraints": hc("pass", "fail", "pass"), "category": "excluded", "rank": None,
         "scores": None, "reason": "明確禁養寵物，不符合必須養貓的條件。"},
    ],
    "recommended": ["SYN-L002"],
    "pending": ["SYN-L001", "SYN-L003"],
    "excluded": ["SYN-L004", "SYN-L005"],
    "note": "pending 依 total 由高到低排列。分數依 scoring_config v1-provisional 計算，公式確定後需重算。",
}]

SCORES_SCHEMA = {"anyOf": [obj({"cost": {"type": "number"}, "commute": {"type": "number"}, "preference": {"type": "number"},
                                "completeness": {"type": "number"}, "total": {"type": "number"}},
                               ["cost", "commute", "preference", "completeness", "total"], "各項分數 0–100"),
                           {"type": "null"}]}
HC_RESULT_SCHEMA = obj({"rent_budget": enum(HC, ""), "pet": enum(HC, ""), "commute": enum(HC, "")},
                       ["rent_budget", "pet", "commute"], "各硬條件判定", additional=True)
COMPARISON_CASE_SCHEMA = obj({
    "case_id": ID, "requirement_case_id": ID,
    "budget_basis": obj({"field": enum(["rent_budget_max", "total_monthly_budget_max"], ""), "value": {"type": "integer"}}, ["field", "value"], ""),
    "commute_limit_minutes": {"type": "integer", "minimum": 1},
    "nice_to_have_equipment": arr(enum(EQUIP, ""), ""),
    "candidates": arr(obj({
        "listing_id": LISTING_ID, "rent": {"type": "integer"}, "known_monthly_cost": int_or_null(""),
        "duration_minutes": int_or_null(""), "pet_policy": enum(PET, ""), "equipment": arr(enum(EQUIP, ""), ""),
        "missing_core_fields": strarr(""), "risk_level": enum(RISK, ""),
    }, ["listing_id", "rent", "known_monthly_cost", "duration_minutes", "pet_policy", "equipment",
        "missing_core_fields", "risk_level"], "候選房源的比較輸入"), "候選清單", unique=False),
}, ["case_id", "requirement_case_id", "budget_basis", "commute_limit_minutes", "nice_to_have_equipment", "candidates"], "比較測試情境")
COMPARISON_GT_SCHEMA = obj({
    "case_id": ID,
    "results": arr(obj({
        "listing_id": LISTING_ID, "hard_constraints": HC_RESULT_SCHEMA, "category": enum(CATEGORY, ""),
        "rank": int_or_null("僅 recommended 有名次", 1), "scores": SCORES_SCHEMA, "reason": {"type": "string"},
    }, ["listing_id", "hard_constraints", "category", "rank", "scores", "reason"], ""), "", unique=False),
    "recommended": arr(LISTING_ID, ""), "pending": arr(LISTING_ID, ""), "excluded": arr(LISTING_ID, ""),
    "note": str_or_null(""),
}, ["case_id", "results", "recommended", "pending", "excluded"], "比較標準答案")
SCORING_CONFIG_SCHEMA = obj({
    "version": {"type": "string"}, "updated_at": DATE, "status": enum(["provisional", "final"], ""),
    "note": {"type": "string"},
    "weights": obj({"cost": {"type": "number"}, "commute": {"type": "number"}, "preference": {"type": "number"},
                    "completeness": {"type": "number"}}, ["cost", "commute", "preference", "completeness"], "權重，總和 1.0"),
    "normalization": {"type": "object"}, "gating": {"type": "object"},
}, ["version", "updated_at", "status", "weights", "normalization", "gating"], "MCDA 評分設定")

# ================================================================ E1 evaluation
ENVELOPE_SCHEMA = obj({
    "agent": enum(AGENT, "輸出此結果的 Agent"),
    "run_id": {"type": "string", "pattern": "^RUN-[0-9A-Za-z-]+$"},
    "requirement_version": {"type": "integer", "minimum": 1, "description": "需求每修改一次 +1"},
    "listing_id": {"anyOf": [LISTING_ID, {"type": "null"}], "description": "針對單一房源的輸出才填"},
    "status": enum(STATUS, "執行狀態"),
    "result": {"type": ["object", "array", "null"], "description": "Agent 專屬結果，格式依各 Agent schema"},
    "missing_fields": strarr("本次無法取得的欄位"),
    "errors": arr(obj({"code": {"type": "string"}, "message": {"type": "string"}}, ["code", "message"], ""), "錯誤清單", unique=False),
    "clarification_questions": strarr("status = needs_clarification 時的追問"),
    "started_at": DATETIME, "finished_at": DATETIME,
}, ["agent", "run_id", "requirement_version", "listing_id", "status", "result", "missing_fields", "errors",
    "clarification_questions", "started_at", "finished_at"], "Agent 統一輸出信封")

def env(agent, status, result, listing_id=None, missing=None, errors=None, qs=None, t0="2026-10-22T10:00:00+08:00", t1="2026-10-22T10:00:05+08:00"):
    return {"agent": agent, "run_id": "RUN-20261022-0001", "requirement_version": 1, "listing_id": listing_id,
            "status": status, "result": result, "missing_fields": missing or [], "errors": errors or [],
            "clarification_questions": qs or [], "started_at": t0, "finished_at": t1}

AGENT_ENVELOPES = [
    env("cost_commute", "completed", {"cost": COST_GT[0], "commute": TEST_ROUTES[0]}, listing_id="SYN-L001",
        missing=["electricity_fee", "water_fee", "internet_fee", "transportation_cost"]),
    env("discovery", "partial", {"listing_ids": ["SYN-L001", "SYN-L002", "SYN-L003", "SYN-L004", "SYN-L005"], "failed_urls": ["https://example.com/listing/999"]},
        errors=[{"code": "FETCH_FAILED", "message": "https://example.com/listing/999 回傳 403，已略過"}]),
    env("requirement", "needs_clarification", REQUIREMENT_GT[1], qs=REQUIREMENT_GT[1]["clarification_questions"]),
]

SHARED_STATE = {
    "run_id": "RUN-20261022-0001",
    "requirement_version": 1,
    "user_input": REQUIREMENT_CASES[0]["raw_input"],
    "requirement": REQUIREMENT_GT[0],
    "candidate_listing_ids": ["SYN-L001", "SYN-L002", "SYN-L003", "SYN-L004", "SYN-L005"],
    "prefiltered_out": [{"listing_id": "SYN-L004", "reason": "rent 22000 > rent_budget_max 20000"},
                        {"listing_id": "SYN-L005", "reason": "pet_policy not_allowed but pet_required"}],
    "current_task": "report",
    "completed_tasks": ["requirement", "discovery", "cost_commute", "risk", "comparison"],
    "agent_outputs": {
        "requirement": env("requirement", "completed", REQUIREMENT_GT[0]),
        "discovery": env("discovery", "completed", {"listing_ids": ["SYN-L001", "SYN-L002", "SYN-L003", "SYN-L004", "SYN-L005"], "failed_urls": []}),
        "cost_commute": [env("cost_commute", "completed", {"cost": COST_GT[0], "commute": TEST_ROUTES[0]}, listing_id="SYN-L001", missing=COST_GT[0]["unknown_cost_items"]),
                         env("cost_commute", "completed", {"cost": COST_GT[1], "commute": TEST_ROUTES[1]}, listing_id="SYN-L002", missing=COST_GT[1]["unknown_cost_items"])],
        "risk": [env("risk", "completed", RISK_GT[0], listing_id="SYN-L001"),
                 env("risk", "completed", RISK_GT[1], listing_id="SYN-L002"),
                 env("risk", "completed", RISK_GT[2], listing_id="SYN-L003")],
        "comparison": env("comparison", "completed", COMPARISON_GT[0]),
    },
    "decision_report": {
        "recommended": ["SYN-L002"], "pending": ["SYN-L001", "SYN-L003"], "excluded": ["SYN-L004", "SYN-L005"],
        "summary": "SYN-L002 是唯一完全符合條件的房源。SYN-L003 最便宜但資訊風險高，SYN-L001 需確認寵物條件。",
        "questions_for_landlords": {"SYN-L001": RISK_GT[0]["verification_questions"], "SYN-L003": RISK_GT[2]["verification_questions"]},
    },
    "errors": [],
    "created_at": "2026-10-22T10:00:00+08:00", "updated_at": "2026-10-22T10:01:30+08:00",
}
SHARED_STATE_SCHEMA = obj({
    "run_id": {"type": "string"}, "requirement_version": {"type": "integer", "minimum": 1},
    "user_input": {"type": "string"}, "requirement": {"anyOf": [REQ_PROFILE_SCHEMA, {"type": "null"}]},
    "candidate_listing_ids": arr(LISTING_ID, ""),
    "prefiltered_out": arr(obj({"listing_id": LISTING_ID, "reason": {"type": "string"}}, ["listing_id", "reason"], ""), "Discovery 粗篩排除", unique=False),
    "current_task": enum(["requirement", "discovery", "cost_commute", "risk", "comparison", "report", "clarify", "done"], ""),
    "completed_tasks": strarr(""),
    "agent_outputs": obj({
        "requirement": {"anyOf": [ENVELOPE_SCHEMA, {"type": "null"}]},
        "discovery": {"anyOf": [ENVELOPE_SCHEMA, {"type": "null"}]},
        "cost_commute": arr(ENVELOPE_SCHEMA, "每間房源一個信封", unique=False),
        "risk": arr(ENVELOPE_SCHEMA, "每間房源一個信封", unique=False),
        "comparison": {"anyOf": [ENVELOPE_SCHEMA, {"type": "null"}]},
    }, ["requirement", "discovery", "cost_commute", "risk", "comparison"], ""),
    "decision_report": {"anyOf": [obj({
        "recommended": arr(LISTING_ID, ""), "pending": arr(LISTING_ID, ""), "excluded": arr(LISTING_ID, ""),
        "summary": {"type": "string"}, "questions_for_landlords": {"type": "object", "additionalProperties": strarr("")},
    }, ["recommended", "pending", "excluded", "summary", "questions_for_landlords"], ""), {"type": "null"}]},
    "errors": arr(obj({"agent": enum(AGENT, ""), "code": {"type": "string"}, "message": {"type": "string"}}, ["agent", "code", "message"], ""), "", unique=False),
    "created_at": DATETIME, "updated_at": DATETIME,
}, ["run_id", "requirement_version", "user_input", "requirement", "candidate_listing_ids", "prefiltered_out",
    "current_task", "completed_tasks", "agent_outputs", "decision_report", "errors", "created_at", "updated_at"], "LangGraph 共用狀態")

E2E_CASES = [
    {"case_id": "E2E001", "requirement_case_id": "Q001", "raw_input": REQUIREMENT_CASES[0]["raw_input"],
     "listing_ids": ["SYN-L001", "SYN-L002", "SYN-L003", "SYN-L004", "SYN-L005"],
     "description": "標準完整流程：有推薦、有待確認、有排除。"},
    {"case_id": "E2E002", "requirement_case_id": "Q002", "raw_input": REQUIREMENT_CASES[1]["raw_input"],
     "listing_ids": [], "description": "需求不完整，Supervisor 應在 Requirement 後停下追問，不進入 Discovery。"},
]
EXPECTED_RESULTS = [
    {"case_id": "E2E001", "expected_final_status": "completed",
     "expected_recommended": ["SYN-L002"], "expected_pending": ["SYN-L001", "SYN-L003"],
     "expected_excluded": {"SYN-L004": "rent_over_budget", "SYN-L005": "pet_not_allowed"},
     "expected_top_recommended": "SYN-L002",
     "must_preserve_nulls": {"SYN-L001": ["electricity_fee", "water_fee"], "SYN-L003": ["management_fee", "deposit"]},
     "expected_clarification_questions": []},
    {"case_id": "E2E002", "expected_final_status": "needs_clarification",
     "expected_recommended": [], "expected_pending": [], "expected_excluded": {},
     "expected_top_recommended": None, "must_preserve_nulls": {},
     "expected_clarification_questions": REQUIREMENT_GT[1]["clarification_questions"]},
]
EVALUATION_REPORT = {
    "report_id": "EVAL-TEMPLATE", "generated_at": TODAY, "status": "not_run",
    "git_commit": None, "model": None,
    "summary": {"cases_total": 2, "passed": 0, "failed": 0, "not_run": 2},
    "metrics": {
        "requirement_field_accuracy": None, "hard_constraint_accuracy": None,
        "null_preservation_rate": None, "ranking_top1_match_rate": None,
        "avg_latency_seconds": None, "avg_llm_calls_per_run": None, "estimated_api_cost_ntd": None,
    },
    "cases": [
        {"case_id": "E2E001", "result": "not_run", "actual_recommended": None, "actual_pending": None, "actual_excluded": None, "mismatches": [], "latency_seconds": None},
        {"case_id": "E2E002", "result": "not_run", "actual_recommended": None, "actual_pending": None, "actual_excluded": None, "mismatches": [], "latency_seconds": None},
    ],
}
E2E_CASE_SCHEMA = obj({
    "case_id": {"type": "string", "pattern": "^E2E[0-9]{3}$"}, "requirement_case_id": ID, "raw_input": {"type": "string"},
    "listing_ids": arr(LISTING_ID, ""), "description": {"type": "string"},
}, ["case_id", "requirement_case_id", "raw_input", "listing_ids", "description"], "完整流程測試題目")
EXPECTED_SCHEMA = obj({
    "case_id": {"type": "string", "pattern": "^E2E[0-9]{3}$"},
    "expected_final_status": enum(STATUS, ""),
    "expected_recommended": arr(LISTING_ID, ""), "expected_pending": arr(LISTING_ID, ""),
    "expected_excluded": {"type": "object", "additionalProperties": {"type": "string"}, "description": "listing_id → 排除原因代碼"},
    "expected_top_recommended": {"anyOf": [LISTING_ID, {"type": "null"}]},
    "must_preserve_nulls": {"type": "object", "additionalProperties": strarr(""), "description": "listing_id → 必須保持 null 的欄位"},
    "expected_clarification_questions": strarr(""),
}, ["case_id", "expected_final_status", "expected_recommended", "expected_pending", "expected_excluded",
    "expected_top_recommended", "must_preserve_nulls", "expected_clarification_questions"], "完整流程預期答案")
EVAL_REPORT_SCHEMA = obj({
    "report_id": {"type": "string"}, "generated_at": DATE, "status": enum(["not_run", "completed"], ""),
    "git_commit": str_or_null(""), "model": str_or_null(""),
    "summary": obj({"cases_total": {"type": "integer"}, "passed": {"type": "integer"}, "failed": {"type": "integer"}, "not_run": {"type": "integer"}},
                   ["cases_total", "passed", "failed", "not_run"], ""),
    "metrics": {"type": "object", "additionalProperties": {"type": ["number", "null"]}},
    "cases": arr(obj({
        "case_id": {"type": "string"}, "result": enum(["pass", "fail", "not_run"], ""),
        "actual_recommended": {"anyOf": [arr(LISTING_ID, ""), {"type": "null"}]},
        "actual_pending": {"anyOf": [arr(LISTING_ID, ""), {"type": "null"}]},
        "actual_excluded": {"type": ["object", "null"]},
        "mismatches": strarr(""), "latency_seconds": num_or_null(""),
    }, ["case_id", "result", "actual_recommended", "actual_pending", "actual_excluded", "mismatches", "latency_seconds"], ""), "", unique=False),
}, ["report_id", "generated_at", "status", "git_commit", "model", "summary", "metrics", "cases"], "系統評估結果")

# ================================================================ registry
FILES = [
    # (folder, name, data, schema)
    ("evaluation", "shared_state_example", SHARED_STATE, schema("evaluation/shared_state", "Shared State", "LangGraph 共用狀態", SHARED_STATE_SCHEMA)),
    ("evaluation", "agent_envelope_example", AGENT_ENVELOPES, list_schema("evaluation/agent_envelope", "Agent Envelope", "Agent 統一輸出格式（陣列示範多種狀態）", ENVELOPE_SCHEMA)),
    ("evaluation", "e2e_cases", E2E_CASES, list_schema("evaluation/e2e_cases", "E2E Cases", "完整流程測試題目", E2E_CASE_SCHEMA)),
    ("evaluation", "expected_results", EXPECTED_RESULTS, list_schema("evaluation/expected_results", "Expected Results", "完整流程預期答案", EXPECTED_SCHEMA)),
    ("evaluation", "evaluation_report", EVALUATION_REPORT, schema("evaluation/evaluation_report", "Evaluation Report", "系統評估結果", EVAL_REPORT_SCHEMA)),
    ("requirements", "requirement_cases", REQUIREMENT_CASES, list_schema("requirements/requirement_cases", "Requirement Cases", "租屋需求題目",
        obj({"case_id": {"type": "string", "pattern": "^Q[0-9]{3}$"}, "raw_input": {"type": "string", "minLength": 1}, "tags": strarr("")}, ["case_id", "raw_input"], ""))),
    ("requirements", "requirement_ground_truth", REQUIREMENT_GT, list_schema("requirements/requirement_ground_truth", "Requirement Ground Truth", "需求解析標準答案", REQ_PROFILE_SCHEMA)),
    ("listings", "sample_listings", LISTINGS, list_schema("listings/sample_listings", "Sample Listings", "標準化房源資料", LISTING_SCHEMA)),
    ("listings", "source_metadata", SOURCE_METADATA, list_schema("listings/source_metadata", "Source Metadata", "房源來源與資料日期",
        obj({"source_id": {"type": "string"}, "source_type": enum(SOURCE, ""), "name": {"type": "string"}, "url": str_or_null(""),
             "retrieved_at": DATE, "retrieved_by": {"type": "string"}, "terms_note": {"type": "string"}, "listing_ids": arr(LISTING_ID, "")},
            ["source_id", "source_type", "name", "url", "retrieved_at", "retrieved_by", "terms_note", "listing_ids"], ""))),
    ("costs", "cost_cases", COST_CASES, list_schema("costs/cost_cases", "Cost Cases", "成本計算題目", COST_CASE_SCHEMA)),
    ("costs", "cost_ground_truth", COST_GT, list_schema("costs/cost_ground_truth", "Cost Ground Truth", "成本計算標準答案", COST_GT_SCHEMA)),
    ("commute", "commute_cases", COMMUTE_CASES, list_schema("commute/commute_cases", "Commute Cases", "通勤測試題目", COMMUTE_CASE_SCHEMA)),
    ("commute", "test_routes", TEST_ROUTES, list_schema("commute/test_routes", "Test Routes", "通勤測試紀錄", ROUTE_SCHEMA)),
    ("risks", "risk_cases", RISK_CASES, list_schema("risks/risk_cases", "Risk Cases", "風險測試題目", RISK_CASE_SCHEMA)),
    ("risks", "risk_ground_truth", RISK_GT, list_schema("risks/risk_ground_truth", "Risk Ground Truth", "風險標準答案", RISK_GT_SCHEMA)),
    ("risks", "risk_rules", RISK_RULES, schema("risks/risk_rules", "Risk Rules", "資訊風險規則", RISK_RULES_SCHEMA)),
    ("comparison", "comparison_cases", COMPARISON_CASES, list_schema("comparison/comparison_cases", "Comparison Cases", "比較測試情境", COMPARISON_CASE_SCHEMA)),
    ("comparison", "comparison_ground_truth", COMPARISON_GT, list_schema("comparison/comparison_ground_truth", "Comparison Ground Truth", "分類與排名標準答案", COMPARISON_GT_SCHEMA)),
    ("comparison", "scoring_config", SCORING_CONFIG, schema("comparison/scoring_config", "Scoring Config", "MCDA 權重與評分設定", SCORING_CONFIG_SCHEMA)),
]

def dump(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

for folder, name, data, sch in FILES:
    dump(os.path.join(DATA, folder, f"{name}.json"), data)
    dump(os.path.join(SCH, folder, f"{name}.schema.json"), sch)
print(f"wrote {len(FILES)} data files and {len(FILES)} schemas")
