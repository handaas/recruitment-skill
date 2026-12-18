"""Stable report style profile identifiers from the report's business scope.

Identifiers correspond to the approved Word scenarios. Keep assignments stable
when adding or reordering scenarios in the delivery specification. Runtime
selection uses the report contract and does not need access to the repository.
"""
from collections.abc import Mapping


# Report types with their own business scope.
_REPORT_PROFILES = {
    "building_footprint_analysis": 6,
    "cloudmigration_analysis": 10,
    "enterprise_conflict_check": 24,
    "enterprise_portfolio_audit": 25,
    "estore_compare_analysis": 26,
    "estore_crossborder_audit": 27,
    "estore_analysis": 28,
    "news_compare": 47,
    "news_analysis": 48,
    "news_risk_verify": 49,
    "patent_peer_compare": 51,
    "patent_ip_audit": 52,
    "policy_analysis": 54,
    "policy_peer_compare": 55,
    "policy_grant_match": 56,
    "policy_region_panorama": 57,
    "store_market_stratification": 67,
    "store_supply_chain_audit": 68,
    "supply_analysis": 69,
    "supply_material_compare": 70,
    "supply_export_buyers": 71,
    "due_diligence_ma_compare": 77,
    "business_opportunity_batch_leads": 79,
    "business_opportunity_direct": 80,
}

# Explicitly named business modes and the standard mode used by legacy reports.
_MODE_PROFILES = {
    "bidding": {"compare": 1, "compliance": 2, "": 3, "standard": 3, "enterprise": 3, "market": 4},
    "building_analysis": {"building_compare": 5, "footprint": 6, "enterprise": 7, "building": 8, "region_scan": 9},
    "customs_analysis": {"targeted_buyers": 11, "": 12, "enterprise": 12, "compare": 13, "overseas_buyers": 14},
    "enterprise_operation_analysis": {"compare": 15, "growth": 16, "": 17, "enterprise": 17},
    "enterprise_risk_analysis": {"compare": 18, "contagion": 19, "dual": 20, "": 21, "enterprise": 21},
    "exhibition_analysis": {"active_exhibitors": 29, "compare": 30, "fair_leads": 31, "": 32, "enterprise": 32},
    "factory_channel_analysis": {"supply_audit": 33, "": 34, "enterprise": 34, "compare": 35, "search": 36},
    "factory_insight_analysis": {"compare": 37, "": 38, "enterprise": 38, "sourcing": 39},
    "goods_analysis": {"compare": 40, "": 41, "enterprise": 41, "market_category": 42, "overseas_market": 43},
    "information_analysis": {"": 44, "enterprise": 44, "compare": 45, "track": 46},
    "patent_analysis": {"": 50, "enterprise": 50, "compare": 51, "ip_audit": 52, "topic_landscape": 53},
    "recruitment_analysis": {"compare": 62, "": 63, "enterprise": 63, "pulse": 64},
    "store_analysis": {"brand_compare": 65, "": 66, "enterprise": 66, "market": 67, "supply_chain": 68},
    "trademark_analysis": {"compare": 72, "brand_conflict": 73, "": 74, "enterprise": 74, "lifecycle": 75},
}


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def _section_keys(items):
    return {str(_mapping(item).get("key")) for item in items if _mapping(item).get("key")} if isinstance(items, list) else set()


def scenario_id(payload, *, title="", subtitle="", category="", scope="") -> int:
    """Return the Word style profile, or 0 for an unrecognized report scope."""
    report = _mapping(payload)
    subject = _mapping(report.get("subject"))
    core = _mapping(report.get("core_analysis"))
    source = _mapping(report.get("data_source"))
    enabled = _mapping(source.get("enabled_modules"))
    report_type = str(report.get("report_type") or report.get("domain") or "").strip().lower()
    # Use the declared scope before inspecting optional result sets. data_source.mode
    # describes the collection method and must never select a business design.
    modes = (
        source.get("scenario_mode"), report.get("scenario_mode"), core.get("scenario_mode"),
        subject.get("analysis_mode"), subject.get("scenario_mode"), core.get("analysis_mode"), subject.get("mode"),
    )
    mode = next((item.strip().lower() for item in modes if isinstance(item, str) and item.strip()), "")

    if report_type in _REPORT_PROFILES:
        return _REPORT_PROFILES[report_type]
    if report_type in _MODE_PROFILES:
        profiles = _MODE_PROFILES[report_type]
        if mode in ("", "standard"):
            return profiles.get("", profiles.get("enterprise", 0))
        return profiles.get(mode, 0)
    if report_type == "enterprise_analysis":
        return 23 if subject.get("partner") else 22
    if report_type == "qualification_analysis":
        if mode == "compare":
            return 58
        if mode == "compliance":
            return 59
        included = enabled.get("include_subsidiaries", "subsidiary_aggregation" in core)
        return 61 if enabled.get("subsidiaries_requested", included) else 60
    if report_type == "due_diligence_direct":
        if mode == "ma_compare":
            return 77
        focus = str(source.get("report_focus") or "").strip().lower()
        if focus:
            return {"transaction": 76, "debt": 78}.get(focus, 0)
        # Older snapshots did not record the author's focus.
        enforcement_items = {"dd_restrictions", "dd_penalties", "dd_tax_arrears"}
        sections = _section_keys(core.get("sections"))
        return 78 if enforcement_items.intersection(sections or core) else 76
    if report_type == "supplier_evaluation_direct":
        peers = subject.get("peer_suppliers") or enabled.get("peer_comparison_enabled", core.get("peer_comparison"))
        return 82 if peers else 81
    if report_type == "customer_cohort_profile_analysis":
        selections = _mapping(core.get("confirmed_scope")).get("selections")
        if isinstance(selections, list):
            topics = [item.get("topic") for item in selections if isinstance(item, Mapping) and item.get("topic")]
            if topics:
                return 83 if "risk" in topics else 84
        chapters = _section_keys(core.get("portfolio_chapters"))
        if chapters.intersection({"compliance-risk-dual", "board-modeling"}):
            return 83 if "compliance-risk-dual" in chapters else 84
        return 83 if "risk_dual_track" in core else 84
    if report_type == "prospect_mining_analysis":
        composite = str(core.get("composite_mode") or "weighted_overlap").strip().lower()
        return {"weighted_overlap": 85, "union": 85, "intersection": 85,
                "anchor_weighted": 86, "anchor_intersection": 86}.get(composite, 0)

    # The direct bidding cover API can be used before its report data is bound.
    caption = " ".join((title, subtitle, category, scope))
    if "竞品中标横向对标" in caption or ("招投标竞争格局" in caption and "终端客群" in caption):
        return 1
    return 0
