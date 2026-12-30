"""From a plain-language request to a route in knowledge/intents. The work is done in `route/`; these are the names others use.

    words      language, translation, slang            names    `t20` is a vehicle
    reading    what a request says                     cards    what a route needs to be chosen
    ranking    which routes fit                        jobs     several wishes in one request
    decide     sure, choose, ask, or no tool for it    lookups  what a table answers by itself
"""
from __future__ import annotations

from .route.jobs import STAGE, jobs, rank, several
from .route.lookups import lookups
from .route.ranking import SURE
from .route.ranking import meant as understand

__all__ = ["STAGE", "SURE", "jobs", "lookups", "rank", "several", "understand"]
