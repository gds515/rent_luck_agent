

def apply_all_rules(
    listing: dict[str, Any], rules: list[RiskRulesRecord] | None = None
) -> list[RiskFinding]:
    """用所有規則檢查一筆房源，回傳去重後的風險清單。"""
    if rules is None:
        rules = load_rules()

    best_by_field: dict[str, RiskFinding] = {}
    for rule in rules:
        finding = apply_rule(rule, listing)
        if finding is None:
            continue
        current = best_by_field.get(finding.field)
        if current is None or TYPE_PRIORITY[finding.type] > TYPE_PRIORITY[current.type]:
            best_by_field[finding.field] = finding

    return list(best_by_field.values())


# ---------------------------------------------------------------------------
# 6. 歷史租金行情比較（E3）
# ---------------------------------------------------------------------------
DEFAULT_MARKET_PATH = Path(__file__).resolve().parents[1] / "data/listings/market_reference.json"


def load_market_references(path: Path | str = DEFAULT_MARKET_PATH) -> list[MarketReferenceRecord]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("行情 JSON 最外層必須為陣列")
    records = [MarketReferenceRecord.model_validate(item) for item in data]
    ids = set()
    groups = {}
    for record in records:
        if record.reference_id in ids:
            raise ValueError(f"行情 reference_id 重複：{record.reference_id}")
        ids.add(record.reference_id)
        if record.size_min is None:
            continue  # 舊版未分組資料僅供讀取，不參與價格判斷。
        key = (record.city.replace("台北", "臺北"), record.district,
               record.room_type, record.period, record.source_id)
        groups.setdefault(key, []).append(record)
    for group in groups.values():
        ordered = sorted(group, key=lambda r: r.size_min)
        for previous, current in zip(ordered, ordered[1:]):
            if previous.size_max is None or previous.size_max > current.size_min:
                raise ValueError(f"行情坪數區間重疊：{previous.reference_id} / {current.reference_id}")
    return records


def assess_price(
    listing: Listing, references: list[MarketReferenceRecord],
    policy: PriceAnomalyPolicy | None = None,
) -> RiskResult:
    policy = policy or PriceAnomalyPolicy()
    result = RiskResult(listing_id=listing.listing_id, risk_level="low", risk_score=0)

    def pending(field: str, message: str) -> RiskResult:
        result.findings.append(RiskFinding(
            type="needs_confirmation", severity="low", field=field, message=message,
            evidence=f"listing_id={listing.listing_id}",
        ))
        result.verification_questions.append(message)
        result.risk_score = 1
        return result

    if listing.size_ping is None or not isfinite(listing.size_ping) or listing.size_ping <= 0:
        return pending("size_ping", "請確認房源的有效坪數，補齊後才能比較行情。")
    if listing.rent is None or listing.rent <= 0:
        return pending("rent", "請確認房源的實際月租金，補齊後才能比較行情。")
    location = listing.location
    if not location or not location.city or not location.district:
        return pending("location", "請確認房源縣市與行政區，才能選擇對應行情。")
    if (not listing.source_date or not listing.source_id or listing.room_type == "unknown"
            or listing.source_type != "open_dataset"):
        return pending("market_reference", "請確認房源期間、來源與房型，才能選擇對應行情。")
    matches = [r for r in references if (
        r.city.replace("台北", "臺北") == location.city.replace("台北", "臺北")
        and r.district == location.district and r.room_type == listing.room_type
        and r.period == listing.source_date[:7] and r.source_id == listing.source_id
        and r.size_min is not None and r.size_min <= listing.size_ping
        and (r.size_max is None or listing.size_ping < r.size_max)
    )]
    if len(matches) != 1:
        return pending("market_reference", "缺少唯一且同來源、期間、地區、房型與坪數的行情，請補充可比較資料。")
    reference = matches[0]
    if (reference.sample_size < policy.min_sample_size
            or reference.median_rent is None or reference.median_rent <= 0):
        return pending("market_reference", f"行情 {reference.reference_id} 樣本不足或參考租金無效；"
                       f"樣本 {reference.sample_size} 筆，至少需要 {policy.min_sample_size} 筆，請補充行情。")
    ratio = listing.rent / reference.median_rent
    if ratio < policy.low_ratio or ratio > policy.high_ratio:
        direction = "偏低" if ratio < policy.low_ratio else "偏高"
        result.findings.append(RiskFinding(
            type="price_anomaly", severity="medium", field="rent",
            message=f"月租金相較同組歷史行情{direction}，需確認費用與承租條件。",
            evidence=(f"reference_id={reference.reference_id}; source_id={reference.source_id}; "
                      f"period={reference.period}; city={reference.city}; district={reference.district}; "
                      f"room_type={reference.room_type}; size_range=[{reference.size_min}, {reference.size_max}); "
                      f"size_ping={listing.size_ping}; rent={listing.rent}; median_rent={reference.median_rent}; "
                      f"sample_size={reference.sample_size}; ratio={ratio:.4f}; "
                      f"low_ratio={policy.low_ratio}; high_ratio={policy.high_ratio}"),
        ))
        result.verification_questions.append("請確認租金是否另計管理費、其他費用，或有特殊承租條件？")
        result.risk_score = 2
    return result
