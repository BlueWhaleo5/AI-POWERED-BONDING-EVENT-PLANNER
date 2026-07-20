"""
Pydantic Schemas for BondAI API
"""
import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


# ─────────────────────────────── Auth ────

class UserRegister(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: Optional[str] = None
    org_name: str  # Creates a new org on register


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    org_id: str
    role: str
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: Optional[str] = None
    role: str
    org_id: uuid.UUID
    phone: Optional[str] = None
    city: Optional[str] = None
    avatar_url: Optional[str] = None
    id_card_number: Optional[str] = None
    id_card_front_url: Optional[str] = None
    id_card_back_url: Optional[str] = None
    settings: dict = {}
    export_count: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    avatar_url: Optional[str] = None
    id_card_number: Optional[str] = None
    id_card_front_url: Optional[str] = None
    id_card_back_url: Optional[str] = None
    settings: Optional[dict] = None


# ─────────────────────────────── Venues ────

class VenueBase(BaseModel):
    name: str
    name_en: Optional[str] = None
    city: str
    district: Optional[str] = None
    address: str
    capacity_min: int = 10
    capacity_max: int = 500
    price_per_person: Optional[float] = None
    avg_rating: Optional[float] = None
    venue_types: list[str] = []
    amenities: list[str] = []
    suitable_activities: list[str] = []
    image_urls: list[str] = []


class VenueCreate(VenueBase):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    data_sources: dict = {}


class VenueResponse(VenueBase):
    id: uuid.UUID
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    spatial_model_url: Optional[str] = None
    data_quality_score: float
    is_partner: bool
    data_sources: dict = {}
    created_at: datetime

    class Config:
        from_attributes = True


class VenueSearchRequest(BaseModel):
    query: str = Field(description="Natural language query, e.g. 'Không gian ngoài trời 50 người HCM'")
    # Required: search is always scoped to one province/city — this is also
    # the Qdrant custom shard key, so it routes the query straight to that
    # province's shard instead of scanning the whole collection.
    city: str = Field(description="Province/city to search within, e.g. 'Hồ Chí Minh'")
    capacity: Optional[int] = None
    max_price_per_person: Optional[float] = None
    venue_types: list[str] = []
    amenities: list[str] = []
    limit: int = Field(default=20, le=100)
    # Cohere Rerank is a Pro-plan perk for AI proposal generation (better
    # semantic ordering of candidates). Defaults True so public/anonymous
    # search (e.g. /explore) keeps its current behavior unless a caller that
    # knows the org's plan explicitly opts a free org out.
    use_rerank: bool = True


class VenueSearchResult(BaseModel):
    venue: VenueResponse
    relevance_score: float


# ─────────────────────────────── Proposals ────

class InputMatrix(BaseModel):
    budget_total: float = Field(description="Tổng ngân sách (VNĐ)")
    team_size: int = Field(ge=1, le=10000, description="Số lượng người tham gia")
    event_date: Optional[str] = None  # ISO date string
    check_in_date: Optional[str] = None  # ISO: "2025-09-15"
    check_out_date: Optional[str] = None # ISO: "2025-09-17"
    duration_days: int = Field(default=1, ge=1, le=7)
    city: str = "Ho Chi Minh City"
    event_type: str = Field(default="teambuilding", description="Loại sự kiện (teambuilding, conference, gala, etc.)")
    objectives: list[str] = Field(
        description="Mục tiêu sự kiện",
        examples=[["team_bonding", "celebration", "kickoff", "training"]]
    )
    soft_requirements: Optional[str] = Field(
        default=None,
        description="Yêu cầu mềm bằng ngôn ngữ tự nhiên",
        examples=["Muốn không gian xanh, view đẹp, có bể bơi"]
    )
    excluded_activities: list[str] = []
    vendors_required: list[str] = Field(default=[], description="Các nhà cung cấp yêu cầu: transport, mc, catering, av_equipment")


class ProposalCreate(BaseModel):
    input_matrix: InputMatrix


class ProposalStatusResponse(BaseModel):
    id: uuid.UUID
    status: str
    created_at: datetime
    updated_at: datetime


class ProposalResponse(BaseModel):
    id: uuid.UUID
    status: str
    input_matrix: dict
    content: Optional[dict] = None
    share_token: Optional[str] = None
    created_by: uuid.UUID
    co_editor_id: Optional[uuid.UUID] = None
    co_editor_email: Optional[str] = None
    error_message: Optional[str] = None
    generation_time_seconds: Optional[float] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProposalListItem(BaseModel):
    id: uuid.UUID
    status: str
    input_matrix: dict
    title: str | None = None
    budget_total: float | None = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ─────────────────────────────── Voting ────

class VoteSessionCreate(BaseModel):
    expires_hours: int = Field(default=72, ge=1, le=168)


class VoteSessionResponse(BaseModel):
    id: uuid.UUID
    public_token: str
    voting_url: str
    expires_at: Optional[datetime]


class ProposalUpdate(BaseModel):
    content: dict


class ChecklistProgressUpdate(BaseModel):
    section_index: int = Field(ge=0)
    task_index: int = Field(ge=0)
    done: bool


class VoteSubmit(BaseModel):
    voter_name: str = Field(min_length=1, max_length=101)
    venue_id: Optional[uuid.UUID] = None
    # rating: None is allowed (voter may skip rating); validate range only when provided
    rating: Optional[int] = None
    voted_date: Optional[str] = None
    feedback: Optional[str] = None
    is_attending: bool = True
    gender: Optional[str] = None
    dietary_restrictions: Optional[str] = None
    shirt_size: Optional[str] = None
    plus_ones: int = 0
    flight_required: bool = False
    accommodation_required: bool = False


# ─────────────────────── Co-editor ────

class CoEditorSet(BaseModel):
    email: EmailStr


# ─────────────────────── Venue Suggestions (member-proposed, via vote link) ────

class VenueSuggestionCreate(BaseModel):
    suggested_by_name: str = Field(min_length=1, max_length=255)
    venue_name: str = Field(min_length=1, max_length=255)
    venue_id: Optional[uuid.UUID] = None
    note: Optional[str] = None


class VenueSuggestionVoteToggle(BaseModel):
    voter_name: str = Field(min_length=1, max_length=255)


class VenueSuggestionItem(BaseModel):
    id: uuid.UUID
    venue_id: Optional[uuid.UUID] = None
    venue_name: str
    note: Optional[str] = None
    suggested_by_name: str
    vote_count: int
    voter_names: list[str] = []
    created_at: datetime


class VoteSessionNotificationResponse(BaseModel):
    id: uuid.UUID
    notification_type: str
    message: str
    meta_data: dict
    created_at: datetime


# ─────────────────────── Comments ────

class CommentCreate(BaseModel):
    item_ref: str = Field(default="general", max_length=100)
    content: str = Field(min_length=1)


class PublicCommentCreate(CommentCreate):
    guest_name: str = Field(min_length=1, max_length=255)


class CommentResponse(BaseModel):
    id: uuid.UUID
    item_ref: str
    content: str
    author_name: str
    created_at: datetime


# ─────────────────────────────── Generic ────

class TaskStatusResponse(BaseModel):
    task_id: str
    status: str
    result: Optional[dict] = None
    error: Optional[str] = None


class PaginatedResponse(BaseModel):
    items: list
    total: int
    page: int
    page_size: int
    total_pages: int


# ─────────────────────────────── Admin ────

class DynamicSettingsUpdate(BaseModel):
    """Partial update schema: chỉ cần gửi các field muốn thay đổi."""
    gemini_model: Optional[str] = None
    groq_model: Optional[str] = None
    llm_temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_venues_per_proposal: Optional[int] = Field(default=None, ge=1, le=20)
    use_mock_llm: Optional[bool] = None
    system_prompt: Optional[str] = None
    enable_ai_enrichment: Optional[bool] = None
    google_places_max_enrich_per_run: Optional[int] = Field(default=None, ge=0, le=500)
