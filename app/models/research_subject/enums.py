from enum import Enum


class ResearchSubjectStatus(str, Enum):
    """ResearchSubject.status (ResearchSubjectStatus, required) - stored by value."""

    candidate = "candidate"
    eligible = "eligible"
    follow_up = "follow-up"
    ineligible = "ineligible"
    not_registered = "not-registered"
    off_study = "off-study"
    on_study = "on-study"
    on_study_intervention = "on-study-intervention"
    on_study_observation = "on-study-observation"
    pending_on_study = "pending-on-study"
    potential_candidate = "potential-candidate"
    screening = "screening"
    withdrawn = "withdrawn"
