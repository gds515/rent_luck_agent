"""Registry for every JSON data file, used by Pydantic fixture validation."""
from schemas.common import AgentEnvelopeExampleConfig, E2eCasesRecord, EvaluationReportConfig, ExpectedResultsRecord, SharedStateExampleConfig
from schemas.comparison import ComparisonCasesRecord, ComparisonGroundTruthRecord, ScoringConfigConfig, SampleComparisonItem
from schemas.cost_commute import CostCasesRecord, CostGroundTruthRecord, CommuteCasesRecord, TestRoutesRecord
from schemas.listing import ListingLocationHint, MarketReferenceRecord, SampleListingsRecord, SourceMetadataRecord
from schemas.requirement import RequirementCasesRecord, RequirementGroundTruthRecord
from schemas.risk import RiskCasesRecord, RiskGroundTruthRecord, RiskRulesRecord

FIXTURE_MODELS = {
    'sample_comparison_cases.json': SampleComparisonItem,
    'requirements/requirement_cases.json': RequirementCasesRecord,
    'requirements/requirement_ground_truth.json': RequirementGroundTruthRecord,
    'listings/market_reference.json': MarketReferenceRecord,
    'listings/sample_listings.json': SampleListingsRecord,
    # E3 的 2026-09 真實房源樣本，沿用既有格式驗證。
    'listings/processed/sample_listings_202609.json': SampleListingsRecord,
    'listings/synthetic_text_listings.json': SampleListingsRecord,
    'listings/synthetic_text_sources.json': SourceMetadataRecord,
    'listings/location_hints.json': ListingLocationHint,
    'listings/source_metadata.json': SourceMetadataRecord,
    'costs/cost_cases.json': CostCasesRecord,
    'costs/cost_ground_truth.json': CostGroundTruthRecord,
    'commute/commute_cases.json': CommuteCasesRecord,
    'commute/test_routes.json': TestRoutesRecord,
    'risks/risk_cases.json': RiskCasesRecord,
    'risks/risk_ground_truth.json': RiskGroundTruthRecord,
    'risks/risk_rules.json': RiskRulesRecord,
    'comparison/comparison_cases.json': ComparisonCasesRecord,
    'comparison/comparison_ground_truth.json': ComparisonGroundTruthRecord,
    'comparison/scoring_config.json': ScoringConfigConfig,
    'evaluation/agent_envelope_example.json': AgentEnvelopeExampleConfig,
    'evaluation/e2e_cases.json': E2eCasesRecord,
    'evaluation/evaluation_report.json': EvaluationReportConfig,
    'evaluation/expected_results.json': ExpectedResultsRecord,
    'evaluation/shared_state_example.json': SharedStateExampleConfig,
}
