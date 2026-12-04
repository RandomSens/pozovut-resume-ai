"""кредиты: тарифы Pro/Premium, баланс подписки, проверки резюме, учёт расхода LLM

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-30
"""
import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("sub_credits", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("sub_period_start", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("free_checks_used", sa.Integer(), server_default="0", nullable=False))
    # старые пользователи получают стартовые кредиты, как новые
    op.execute("UPDATE users SET credits = credits + 5 WHERE plan = 'free'")
    op.create_table(
        "llm_usage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("client_key", sa.String(length=64), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.Column("cost_rub", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_llm_usage_user_id", "llm_usage", ["user_id"])
    op.create_index("ix_llm_usage_client_key", "llm_usage", ["client_key"])
    op.create_index("ix_llm_usage_created_at", "llm_usage", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_llm_usage_created_at", table_name="llm_usage")
    op.drop_index("ix_llm_usage_client_key", table_name="llm_usage")
    op.drop_index("ix_llm_usage_user_id", table_name="llm_usage")
    op.drop_table("llm_usage")
    op.drop_column("users", "free_checks_used")
    op.drop_column("users", "sub_period_start")
    op.drop_column("users", "sub_credits")
