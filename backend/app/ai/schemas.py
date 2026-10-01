from pydantic import BaseModel, Field


class ContentIn(BaseModel):
    text: str
    title: str | None = None


class ChatIn(BaseModel):
    message: str
    conversation_id: str | None = None
    node_ids: list[str] | None = None
    group_id: str | None = None


class PrivacyIn(BaseModel):
    ai_excluded: bool | None = None
    block_domains: list[str] | None = None


class ReasonItem(BaseModel):
    a: str
    b: str
    reason: str


class SuggestionReasons(BaseModel):
    items: list[ReasonItem] = Field(default_factory=list)


class ClusterLabel(BaseModel):
    label: str
    description: str


class EvidenceItem(BaseModel):
    quote: str
    node_id: str


class GeneratedNotes(BaseModel):
    summary: str
    key_points: list[str]
    evidence: list[EvidenceItem]
    related_topics: list[str]
    open_questions: list[str]


class InsightsNarrative(BaseModel):
    key_clusters: list[str]
    hub_sources: list[str]
    isolated_sources: list[str]
    potential_gaps: list[str]


class SectionBody(BaseModel):
    text: str


class ReportSynthesis(BaseModel):
    executive_summary: str
    key_findings: str
    open_questions: list[str]
    conclusion: str
