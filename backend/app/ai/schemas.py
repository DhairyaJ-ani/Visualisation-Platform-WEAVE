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
    relation: str = "related"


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


class PageAnalysis(BaseModel):
    main_topic: str
    keywords: list[str] = Field(default_factory=list)
    page_type: str = "article"
    summary: str = ""
    concepts: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)


class PlanStep(BaseModel):
    agent: str
    reason: str = ""


class AgentPlan(BaseModel):
    steps: list[PlanStep] = Field(default_factory=list)


class AgentIn(BaseModel):
    message: str
    conversation_id: str | None = None
    node_ids: list[str] | None = None


class NotePatch(BaseModel):
    content: str


class WorkspaceNoteIn(BaseModel):
    group_id: str | None = None
    node_ids: list[str] | None = None


class RelevanceCheck(BaseModel):
    relevant: bool
    reason: str = ""
