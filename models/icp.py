from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ICP(BaseModel):
    # Company criteria
    industries: List[str] = Field(default_factory=list)
    countries: List[str] = Field(default_factory=list)
    company_sizes: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    excluded_keywords: List[str] = Field(default_factory=list)
    buying_signals: List[str] = Field(default_factory=list)

    # Person criteria
    target_job_titles: List[str] = Field(default_factory=list)
    target_seniority: List[str] = Field(
        default_factory=lambda: ["Senior", "Director", "C-level"]
    )

    # Scoring weights
    weight_industry: int = 25
    weight_country: int = 20
    weight_size: int = 15
    weight_keywords: int = 20
    weight_signals: int = 20

    # Metadata
    name: str = "Default ICP"
    description: str = ""
    language: str = "french"
    created_at: datetime = Field(default_factory=datetime.now)

    def total_weights(self) -> int:
        return (
            self.weight_industry
            + self.weight_country
            + self.weight_size
            + self.weight_keywords
            + self.weight_signals
        )
