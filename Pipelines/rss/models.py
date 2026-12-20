"""
Structured output of the article analyzer.

Interim, generic extraction: named companies and people in public roles.
The full PRD extraction (Buyer, Tender, Project, Commune, Sector, Event with
source and confidence on every fact) replaces this once seed data and matching exist.
"""

from pydantic import BaseModel, Field

from common.names import normalize_name


class CompanyMention(BaseModel):
    name: str = Field(description="Company or organization name as written in the article.")
    confidence: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="How sure you are this is a real, named company or organization (0 to 1).",
    )

    @property
    def normalized_name(self) -> str:
        return normalize_name(self.name)


class PersonMention(BaseModel):
    name: str = Field(description="Full name as it appears in the article.")
    role: str = Field(
        description=(
            "Public business or government role, e.g. PDG, Directeur Général, Ministre, Wali. "
            "Empty if the person holds no such role."
        ),
    )

    @property
    def normalized_name(self) -> str:
        return normalize_name(self.name)


class ArticleExtraction(BaseModel):
    companies: list[CompanyMention] = Field(
        default_factory=list,
        description="Companies and organizations explicitly named in the article.",
    )
    people: list[PersonMention] = Field(
        default_factory=list,
        description="Named people who hold a public business or government role.",
    )

    def public_people(self) -> list[PersonMention]:
        """People with a stated role; private individuals are never stored (PRD privacy rule)."""
        return [p for p in self.people if p.role.strip() and p.normalized_name]
