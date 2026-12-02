from enum import Enum


class ResearchStudyStatus(str, Enum):
    """ResearchStudy.status (ResearchStudyStatus, required) - stored by value."""

    active = "active"
    administratively_completed = "administratively-completed"
    approved = "approved"
    closed_to_accrual = "closed-to-accrual"
    closed_to_accrual_and_intervention = "closed-to-accrual-and-intervention"
    completed = "completed"
    disapproved = "disapproved"
    in_review = "in-review"
    temporarily_closed_to_accrual = "temporarily-closed-to-accrual"
    temporarily_closed_to_accrual_and_intervention = (
        "temporarily-closed-to-accrual-and-intervention"
    )
    withdrawn = "withdrawn"
