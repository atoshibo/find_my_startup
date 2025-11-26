from sqlmodel import SQLModel, Field, Relationship
from typing import Optional, List
from datetime import datetime
from enum import Enum


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Run(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    status: RunStatus = Field(default=RunStatus.PENDING)
    current_stage: str = Field(default="pending")
    progress_percent: int = Field(default=0)
    stage_timings: str = Field(default="{}")
    last_heartbeat_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    seed_topics: str = Field(default="[]")  # JSON array of topics
    max_pages_per_query: int = Field(default=10)
    languages: str = Field(default="[]")  # legacy JSON array of language codes
    languages_core: str = Field(default="[]")
    languages_explore: str = Field(default="[]")
    strict_robots: bool = Field(default=True)
    continuous_auto: bool = Field(default=False)
    auto_seed_snapshot: Optional[str] = None
    auto_seed_sources: Optional[str] = None
    
    # Progress tracking
    queries_generated: int = Field(default=0)
    pages_fetched: int = Field(default=0)
    pages_blocked: int = Field(default=0)
    pages_parsed: int = Field(default=0)
    startups_extracted: int = Field(default=0)
    clusters_formed: int = Field(default=0)
    
    # Relationships
    search_queries: List["SearchQuery"] = Relationship(back_populates="run")
    startups: List["StartupExtracted"] = Relationship(back_populates="run")
    concepts: List["ConceptCluster"] = Relationship(back_populates="run")
    manual_reviews: List["ManualReviewItem"] = Relationship(
        back_populates="run",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )
    canonicals: List["StartupCanonical"] = Relationship(back_populates="run")
    leads: List["StartupLead"] = Relationship(
        back_populates="run",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )


class SearchQuery(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="run.id")
    query_text: str
    language: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    # Relationships
    run: Run = Relationship(back_populates="search_queries")
    results: List["SearchResult"] = Relationship(back_populates="query")


class SearchResultStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILED = "failed"


class SearchResult(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    query_id: int = Field(foreign_key="searchquery.id")
    url: str
    title: str
    snippet: Optional[str] = None
    rank: int
    provider: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    content_hash: Optional[str] = None
    status: SearchResultStatus = Field(default=SearchResultStatus.PENDING)
    last_error: Optional[str] = None
    
    # Relationships
    query: SearchQuery = Relationship(back_populates="results")
    page_raw: Optional["PageRaw"] = Relationship(back_populates="search_result", sa_relationship_kwargs={"uselist": False})


class PageRaw(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    search_result_id: int = Field(foreign_key="searchresult.id", unique=True)
    url: str
    html_content: str
    fetch_status: str  # "success", "blocked", "error", "paywall", "auth_required"
    fetch_error: Optional[str] = None
    robots_allowed: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    # Relationships
    search_result: SearchResult = Relationship(back_populates="page_raw")
    page_clean: Optional["PageClean"] = Relationship(back_populates="page_raw", sa_relationship_kwargs={"uselist": False})


class PageCleanStatus(str, Enum):
    READY_FOR_EXTRACTION = "ready_for_extraction"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class PageClean(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    page_raw_id: int = Field(foreign_key="pageraw.id", unique=True)
    title: str
    meta_description: Optional[str] = None
    main_text: str
    headings: str  # JSON array
    company_name_candidates: str  # JSON array
    keywords: str  # JSON array
    created_at: datetime = Field(default_factory=datetime.utcnow)
    extraction_status: PageCleanStatus = Field(default=PageCleanStatus.READY_FOR_EXTRACTION)
    
    # Relationships
    page_raw: PageRaw = Relationship(back_populates="page_clean")
    startups: List["StartupExtracted"] = Relationship(back_populates="source_page")


class StartupExtracted(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="run.id")
    page_clean_id: int = Field(foreign_key="pageclean.id")
    canonical_id: Optional[int] = Field(default=None, foreign_key="startupcanonical.id")
    startup_name: str
    concept_label: Optional[str] = None
    sector: Optional[str] = None
    short_description: str
    traction_signals: str  # JSON object
    funding_signals: str  # JSON object
    price_or_business_model: Optional[str] = None
    geo: Optional[str] = None
    source_urls: str  # JSON array
    confidence_score: float = Field(default=0.0)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    # Relationships
    run: Run = Relationship(back_populates="startups")
    source_page: PageClean = Relationship(back_populates="startups")
    canonical: Optional["StartupCanonical"] = Relationship(back_populates="extractions")


class ConceptCluster(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="run.id")
    concept_name: str
    domain: Optional[str] = None
    business_model: Optional[str] = None
    description: str
    market_size_proxy: Optional[float] = None
    competition_difficulty: Optional[str] = None
    competitor_examples: str  # JSON array
    traction_confidence: float = Field(default=0.0)
    replicability_score: float = Field(default=0.0)  # 0-1, higher = easier to replicate under €100k
    momentum_score: float = Field(default=0.0)
    startup_ids: str  # JSON array of startup IDs
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    # Relationships
    run: Run = Relationship(back_populates="concepts")


class StartupCanonical(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="run.id")
    canonical_name: str
    aliases: str = Field(default="[]")  # JSON array
    primary_language: Optional[str] = None
    homepage: Optional[str] = None
    summary: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    run: Run = Relationship(back_populates="canonicals")
    extractions: List[StartupExtracted] = Relationship(back_populates="canonical")
    signals: List["StartupSignal"] = Relationship(back_populates="canonical")
    momentum: Optional["MomentumScore"] = Relationship(
        back_populates="canonical", sa_relationship_kwargs={"uselist": False}
    )
    replicability: Optional["ReplicabilityScore"] = Relationship(
        back_populates="canonical", sa_relationship_kwargs={"uselist": False}
    )


class SignalProvider(str, Enum):
    GITHUB = "github"
    PRODUCT_HUNT = "product_hunt"
    HACKER_NEWS = "hacker_news"
    APP_STORE = "app_store"
    NEWS = "news"
    CORPORATE = "corporate"


class StartupSignal(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    canonical_id: int = Field(foreign_key="startupcanonical.id")
    provider: SignalProvider
    payload: str  # JSON blob
    collected_at: datetime = Field(default_factory=datetime.utcnow)

    canonical: StartupCanonical = Relationship(back_populates="signals")


class MomentumScore(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    canonical_id: int = Field(foreign_key="startupcanonical.id", unique=True)
    run_id: int = Field(foreign_key="run.id")
    total_score: float
    breakdown: str  # JSON dict
    created_at: datetime = Field(default_factory=datetime.utcnow)

    canonical: StartupCanonical = Relationship(back_populates="momentum")


class ReplicabilityScore(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    canonical_id: int = Field(foreign_key="startupcanonical.id", unique=True)
    run_id: int = Field(foreign_key="run.id")
    score: float
    can_build_under_100k: bool = Field(default=False)
    reasoning: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    canonical: StartupCanonical = Relationship(back_populates="replicability")


class ManualReviewStatus(str, Enum):
    PENDING = "pending"
    RESOLVED = "resolved"


class ManualReviewItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="run.id")
    search_result_id: Optional[int] = Field(foreign_key="searchresult.id")
    url: str
    reason: str
    status: ManualReviewStatus = Field(default=ManualReviewStatus.PENDING)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    run: Run = Relationship(back_populates="manual_reviews")


class LeadReason(str, Enum):
    SERP_ONLY = "serp_only"
    ARTICLE_MENTION = "article_mention"
    SECONDARY_SOURCE = "secondary_source"


class StartupLead(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="run.id")
    name: str
    language: Optional[str] = None
    source_url: Optional[str] = None
    snippet: Optional[str] = None
    reason: LeadReason = Field(default=LeadReason.SERP_ONLY)
    confidence_score: float = Field(default=0.2)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    run: Run = Relationship(back_populates="leads")

