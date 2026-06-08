"""Enable PostGIS, add geography column, and index venues for province-scoped
queries at scale (composite city/district, array GIN, geo GiST, time BRIN).

This is the first Alembic revision in the project — base tables were
previously created ad hoc via `Base.metadata.create_all` in dev. This
migration is additive only: it assumes `venues` (and friends) already exist
and layers PostGIS support + indexes on top, matching the updated `Venue`
model in app/models/models.py.

Revision ID: 0001_postgis_geo_scaling
Revises:
Create Date: 2026-06-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geography

# revision identifiers, used by Alembic.
revision: str = "0001_postgis_geo_scaling"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. PostGIS — required for the `geography` column type and ST_* functions
    #    (ST_DWithin in the duplicate-detection query, future radius search...)
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    # 2. Geography point column, kept in sync with latitude/longitude by the
    #    SQLAlchemy before_insert/before_update listener in models.py.
    op.add_column(
        "venues",
        sa.Column("location", Geography(geometry_type="POINT", srid=4326), nullable=True),
    )
    # Backfill existing rows from their lat/lon so ST_DWithin works immediately.
    op.execute(
        """
        UPDATE venues
        SET location = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
        """
    )
    # NOTE: no explicit GiST index here — GeoAlchemy2's DDL events already
    # auto-create one (`idx_venues_location`) the moment the `Geography`
    # column is added (and drop it automatically if the column is removed).
    # Adding our own would just be a byte-for-byte duplicate.

    # 3. Composite index matching the access pattern: every query is scoped to
    #    a province/city first, then (optionally) narrowed by district.
    op.create_index(
        "ix_venues_city_district",
        "venues",
        ["city", "district"],
    )

    # 4. GIN indexes for the array columns used in filters
    #    (venue_types, amenities, suitable_activities).
    for col in ("venue_types", "amenities", "suitable_activities"):
        op.create_index(
            f"ix_venues_{col}_gin",
            "venues",
            [col],
            postgresql_using="gin",
        )

    # 5. BRIN indexes for append-mostly time columns — orders of magnitude
    #    smaller than btree on a table with hundreds of millions of rows,
    #    and well-suited to "recently scraped/created" range queries.
    op.create_index(
        "ix_venues_last_scraped_at_brin",
        "venues",
        ["last_scraped_at"],
        postgresql_using="brin",
    )
    op.create_index(
        "ix_venues_created_at_brin",
        "venues",
        ["created_at"],
        postgresql_using="brin",
    )


def downgrade() -> None:
    op.drop_index("ix_venues_created_at_brin", table_name="venues")
    op.drop_index("ix_venues_last_scraped_at_brin", table_name="venues")
    for col in ("suitable_activities", "amenities", "venue_types"):
        op.drop_index(f"ix_venues_{col}_gin", table_name="venues")
    op.drop_index("ix_venues_city_district", table_name="venues")
    # `idx_venues_location` (GeoAlchemy2-managed GiST index) is dropped
    # automatically by its DDL events when the column itself is dropped.
    op.drop_column("venues", "location")
    # Intentionally not dropping the postgis extension — other objects may
    # depend on it, and re-creating it is cheap/idempotent if needed again.
