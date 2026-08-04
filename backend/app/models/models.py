"""
SQLAlchemy ORM Models for BondAI
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    String, Integer, Float, Text, DateTime, ForeignKey,
    ARRAY, Enum as SAEnum, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
from sqlalchemy import event
from geoalchemy2 import Geography
from app.db.session import Base
import enum


# ──────────────────────────────────────────── Enums ────

class OrgPlan(str, enum.Enum):
    free = "free"
    pay_per_use = "pay_per_use"
    pro = "pro"
    enterprise = "enterprise"


class UserRole(str, enum.Enum):
    admin = "admin"
    hr = "hr"
    viewer = "viewer"


class PlatformRole(str, enum.Enum):
    """Platform-wide staff tier — separate from `UserRole` (org-scoped).

    member    = ordinary user, no /admin access (default for everyone)
    moderator = /admin dashboard access, read/support actions only
    smod      = /admin dashboard access, elevated but still not destructive
    admin     = full platform admin — the only tier allowed to delete venues,
                ban/delete user accounts, or promote/demote other staff
    """
    member = "member"
    moderator = "moderator"
    smod = "smod"
    admin = "admin"


class ProposalStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    done = "done"
    failed = "failed"


class TicketStatus(str, enum.Enum):
    open = "open"
    in_progress = "in_progress"
    resolved = "resolved"


# ──────────────────────────────────────── Organizations ────

class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    plan: Mapped[OrgPlan] = mapped_column(SAEnum(OrgPlan), default=OrgPlan.free)
    monthly_credits: Mapped[int] = mapped_column(Integer, default=3)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # ── Stripe Subscription Fields ──────────────────────────────────────────
    # Populated on first checkout, stays stable across re-subscriptions
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    # "active" | "past_due" | "canceled" | "trialing" | None (free)
    subscription_status: Mapped[str | None] = mapped_column(String(50))
    # Stripe subscription ID, e.g. sub_xxx — needed to portal/cancel
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(255))
    # When the current billing period ends (UTC). Used to gate Pro features.
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Last MoMo transId successfully applied to this org (see payments.py:
    # momo_ipn). MoMo retries IPN delivery when it doesn't get a fast 200, so
    # this guards against a replayed/duplicate delivery of the same payment
    # extending current_period_end twice.
    last_momo_trans_id: Mapped[str | None] = mapped_column(String(64))

    users: Mapped[list["User"]] = relationship("User", back_populates="organization")
    proposals: Mapped[list["Proposal"]] = relationship("Proposal", back_populates="organization")


# ─────────────────────────────────────────────── Users ────

class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(SAEnum(UserRole), default=UserRole.hr)
    # Platform-wide superadmin (Admin Dashboard: /admin/*). Distinct from `role`,
    # which is an org-scoped permission (e.g. UserRole.admin = owner of THEIR
    # org, can manage co-editors) — it must never be treated as platform access.
    # Defaults to False; grant manually in the DB for trusted operators only.
    is_platform_admin: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Granular staff tier for /admin access. Kept in sync with `is_platform_admin`
    # (True whenever platform_role != member) so existing gates on that flag
    # keep working; only `platform_role == admin` may delete venues, ban/delete
    # accounts, or change other users' platform_role.
    platform_role: Mapped[PlatformRole] = mapped_column(SAEnum(PlatformRole), default=PlatformRole.member, server_default="member")
    is_banned: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Single-use claim token for placeholder accounts (role=viewer,
    # full_name==email) created by set_co_editor when inviting someone by
    # email who doesn't have an account yet. Registering as that email only
    # upgrades the placeholder if the request presents this exact token —
    # without it, anyone who learns/guesses an invited email could otherwise
    # register first and hijack the invite. Cleared (set to None) once used.
    invite_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Extended profile
    phone: Mapped[str | None] = mapped_column(String(20))
    city: Mapped[str | None] = mapped_column(String(100))
    avatar_url: Mapped[str | None] = mapped_column(Text)
    id_card_number: Mapped[str | None] = mapped_column(String(20))
    id_card_front_url: Mapped[str | None] = mapped_column(Text)
    id_card_back_url: Mapped[str | None] = mapped_column(Text)
    # UI Preferences: {"theme": "dark", "language": "vi", "font_size": "medium"}
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    export_count: Mapped[int] = mapped_column(Integer, default=0)
    last_export_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    organization: Mapped["Organization"] = relationship("Organization", back_populates="users")
    proposals: Mapped[list["Proposal"]] = relationship("Proposal", back_populates="creator", foreign_keys="Proposal.created_by")
    favorites: Mapped[list["UserFavorite"]] = relationship("UserFavorite", back_populates="user", cascade="all, delete-orphan")


# ─────────────────────────────────────────────── Venues ────

class Venue(Base):
    __tablename__ = "venues"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    district: Mapped[str | None] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(Text, nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    # PostGIS geography point, kept in sync with latitude/longitude via the
    # before_insert/before_update listener below. Enables accurate spatial
    # queries (ST_DWithin, distance sort, radius search) backed by a GiST index,
    # while latitude/longitude stay around for simple API responses.
    location: Mapped[object | None] = mapped_column(Geography(geometry_type="POINT", srid=4326))

    capacity_min: Mapped[int] = mapped_column(Integer, default=10)
    capacity_max: Mapped[int] = mapped_column(Integer, default=500)
    price_per_person: Mapped[float | None] = mapped_column(Float)
    avg_rating: Mapped[float | None] = mapped_column(Float)
    review_count: Mapped[int] = mapped_column(Integer, default=0)

    # Categorization for BondAI use cases
    venue_types: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    # e.g. ["restaurant", "outdoor", "conference", "resort", "homestay"]
    amenities: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    # e.g. ["pool", "projector", "wifi", "parking", "catering"]
    suitable_activities: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    # e.g. ["teambuilding", "gala_dinner", "workshop", "offsite"]

    # Media
    image_urls: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    spatial_model_url: Mapped[str | None] = mapped_column(Text)  # 3DGS file URL

    # Source tracking (important for data quality)
    data_sources: Mapped[dict] = mapped_column(JSONB, default=dict)
    # e.g. {"google_place_id": "xxx", "foody_url": "yyy"}
    data_quality_score: Mapped[float] = mapped_column(Float, default=0.5)
    last_scraped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_partner: Mapped[bool] = mapped_column(default=False)  # verified partner venues

    # OTA Mapping (populated lazily on first venue→hotel match via LiteAPI)
    liteapi_hotel_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    ota_last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


@event.listens_for(Venue, "before_insert")
@event.listens_for(Venue, "before_update")
def _sync_venue_location(mapper, connection, target: "Venue") -> None:
    """Keep `location` (PostGIS geography) in sync with latitude/longitude.

    Lets the rest of the app keep reading/writing plain floats while spatial
    queries (ST_DWithin, distance ordering, radius search) can use `location`
    with its GiST index.
    """
    if target.latitude is not None and target.longitude is not None:
        target.location = f"SRID=4326;POINT({target.longitude} {target.latitude})"
    else:
        target.location = None


# ───────────────────────────────────────────── Proposals ────

class Proposal(Base):
    __tablename__ = "proposals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # Second person allowed to edit this plan (content, share, allocate, delete).
    # Only the creator can set/unset this.
    co_editor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    co_editor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)


    # Input from HR
    input_matrix: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # {
    #   "budget_total": 50000000,
    #   "team_size": 50,
    #   "event_date": "2025-09-15",
    #   "duration_days": 2,
    #   "city": "Ho Chi Minh City",
    #   "objectives": ["team_bonding", "celebration"],
    #   "soft_requirements": "Muốn không gian xanh, view đẹp, có bể bơi",
    #   "excluded_activities": ["karaoke"]
    # }

    # AI-generated output
    content: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[ProposalStatus] = mapped_column(SAEnum(ProposalStatus), default=ProposalStatus.pending)
    error_message: Mapped[str | None] = mapped_column(Text)
    generation_time_seconds: Mapped[float | None] = mapped_column(Float)

    # Sharing
    share_token: Mapped[str | None] = mapped_column(String(64), unique=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    organization: Mapped["Organization"] = relationship("Organization", back_populates="proposals")
    creator: Mapped["User"] = relationship("User", back_populates="proposals", foreign_keys=[created_by])
    co_editor: Mapped["User | None"] = relationship("User", foreign_keys=[co_editor_id])
    proposal_venues: Mapped[list["ProposalVenue"]] = relationship("ProposalVenue", back_populates="proposal", cascade="all, delete-orphan", passive_deletes=True)
    workspace: Mapped["Workspace | None"] = relationship("Workspace", back_populates="proposal", uselist=False, cascade="all, delete-orphan", passive_deletes=True)
    vote_sessions: Mapped[list["VoteSession"]] = relationship("VoteSession", back_populates="proposal", cascade="all, delete-orphan", passive_deletes=True)


class ProposalVenue(Base):
    __tablename__ = "proposal_venues"

    proposal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proposals.id", ondelete="CASCADE"), primary_key=True)
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer, default=1)
    relevance_score: Mapped[float] = mapped_column(Float, default=0.0)
    customization: Mapped[dict] = mapped_column(JSONB, default=dict)
    # {"specific_notes": "Tầng 2 view hồ bơi phù hợp cho gala dinner"}

    proposal: Mapped["Proposal"] = relationship("Proposal", back_populates="proposal_venues")


# ─────────────────────────────────────────── Workspaces ────

class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("proposals.id", ondelete="CASCADE"), unique=True
    )
    editor_state: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    proposal: Mapped["Proposal"] = relationship("Proposal", back_populates="workspace")
    comments: Mapped[list["Comment"]] = relationship("Comment", back_populates="workspace", cascade="all, delete-orphan", passive_deletes=True)


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    # Authenticated commenter (creator/co-editor/org member). Null when posted by a guest via share link.
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    guest_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Anchors the comment to a plan section: "venues" | "timeline" | "budget" | "checklist" | "general"
    item_ref: Mapped[str] = mapped_column(String(100), default="general", server_default="general")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="comments")


# ──────────────────────────────────────────── Voting ────

class VoteSession(Base):
    __tablename__ = "vote_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    proposal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proposals.id", ondelete="CASCADE"))
    public_token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    proposal: Mapped["Proposal"] = relationship("Proposal", back_populates="vote_sessions")
    responses: Mapped[list["VoteResponse"]] = relationship("VoteResponse", back_populates="session", cascade="all, delete-orphan", passive_deletes=True)
    suggestions: Mapped[list["VenueSuggestion"]] = relationship("VenueSuggestion", back_populates="session", cascade="all, delete-orphan", passive_deletes=True)
    notifications: Mapped[list["VoteSessionNotification"]] = relationship("VoteSessionNotification", back_populates="session", cascade="all, delete-orphan", passive_deletes=True)


class VoteResponse(Base):
    __tablename__ = "vote_responses"
    __table_args__ = (
        UniqueConstraint("session_id", "voter_name", name="uq_vote_response_session_voter"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vote_sessions.id", ondelete="CASCADE"))
    venue_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("venues.id"), nullable=True)
    voter_name: Mapped[str] = mapped_column(String(255), nullable=False)
    
    # Voting fields
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1-5 for the venue
    voted_date: Mapped[str | None] = mapped_column(String(100), nullable=True) # e.g. "2025-09-15"
    feedback: Mapped[str | None] = mapped_column(Text)
    
    # RSVP fields
    is_attending: Mapped[bool] = mapped_column(default=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    dietary_restrictions: Mapped[str | None] = mapped_column(String(255), nullable=True)
    shirt_size: Mapped[str | None] = mapped_column(String(10), nullable=True)
    plus_ones: Mapped[int] = mapped_column(Integer, default=0)
    flight_required: Mapped[bool] = mapped_column(default=False)
    accommodation_required: Mapped[bool] = mapped_column(default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped["VoteSession"] = relationship("VoteSession", back_populates="responses")


# ────────────────────────────────── Venue Suggestions ────
# Members propose venues through the public vote link (anonymous, identified
# by name only — same convention as VoteResponse.voter_name) and vote on them.

class VenueSuggestion(Base):
    __tablename__ = "venue_suggestions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vote_sessions.id", ondelete="CASCADE"))
    # Only set when it references a real venue row; AI-recommended venues can
    # carry synthetic ids that aren't valid UUIDs (see VoteResponse.venue_id).
    venue_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("venues.id"), nullable=True)
    venue_name: Mapped[str] = mapped_column(String(255), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_by_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped["VoteSession"] = relationship("VoteSession", back_populates="suggestions")
    votes: Mapped[list["VenueSuggestionVote"]] = relationship("VenueSuggestionVote", back_populates="suggestion", cascade="all, delete-orphan", passive_deletes=True)


class VenueSuggestionVote(Base):
    __tablename__ = "venue_suggestion_votes"
    __table_args__ = (
        UniqueConstraint("suggestion_id", "voter_name", name="uq_suggestion_voter"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    suggestion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venue_suggestions.id", ondelete="CASCADE"))
    voter_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    suggestion: Mapped["VenueSuggestion"] = relationship("VenueSuggestion", back_populates="votes")


class VoteSessionNotification(Base):
    __tablename__ = "vote_session_notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vote_sessions.id", ondelete="CASCADE"))
    
    # "new_comment" | "new_suggestion" | "new_vote"
    notification_type: Mapped[str] = mapped_column(String(50), nullable=False)
    
    # Text to display, e.g. "Nguyen A vừa đề xuất một địa điểm mới"
    message: Mapped[str] = mapped_column(Text, nullable=False)
    
    # Optional metadata (e.g. {"comment_id": "...", "author_name": "Nguyen A"})
    meta_data: Mapped[dict] = mapped_column(JSONB, default=dict)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped["VoteSession"] = relationship("VoteSession", back_populates="notifications")


# ─────────────────────────────────────── User Favorites ────

class UserFavorite(Base):
    __tablename__ = "user_favorites"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship("User", back_populates="favorites")


# ─────────────────────────────────────── Support Tickets ────
# Auto-created by Bondy (the support chatbot) once it has gathered enough
# detail about a reported technical issue — see backend/app/api/v1/routers/chat.py.

class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    summary: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    page_context: Mapped[str | None] = mapped_column(String(255))
    browser_info: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[TicketStatus] = mapped_column(SAEnum(TicketStatus), default=TicketStatus.open, server_default="open")
    # Best-effort reporter identity — chat works for anonymous visitors too,
    # so both may be null (user_id if logged in, reporter_email if the user
    # mentioned an email in conversation; neither is required).
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reporter_email: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

