# Source: https://github.com/kalil0321/ats-scrapers/blob/2dbcf9a51c633057113bc2fb4b3a704dc69ede45/src/ats_scrapers/models.py @ 2dbcf9a51c (18 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2026 Kalil Bouzigues
# Changed: only the field names and the ATSType values of upstream's Job model are kept, as a plain dataclass (no pydantic, so no validation, no global_id); ATSType lists just the platforms copied so far (softgarden and varbi added 25 Nov 2026; workable, join_com, breezy and onlyfy added 25 Nov 2026 with the places/attendance/education/engagement fields the newer upstream scrapers fill, as plain frozen dataclasses with no validation).
"""The job record the copied scrapers fill in. jf/sources/ats/readers.py turns it into Job Finder's own vacancy record."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal


class ATSType(StrEnum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    PERSONIO = "personio"
    RECRUITEE = "recruitee"
    SOFTGARDEN = "softgarden"
    VARBI = "varbi"
    JOIN_COM = "join_com"
    BREEZY = "breezy"
    ONLYFY = "onlyfy"
    PINPOINT = "pinpoint"
    BAMBOOHR = "bamboohr"
    RIPPLING = "rippling"
    ICIMS = "icims"
    TALEO = "taleo"
    HIRINGTHING = "hiringthing"
    MANATAL = "manatal"
    JOBVITE = "jobvite"
    JIBE = "jibe"
    ORACLE = "oracle"
    PAGEUP = "pageup"

    FEISHU_HIRE = "feishu_hire"
    GEM = "gem"
    GETONBRD = "getonbrd"
    GOOGLE = "google"
    GREETING = "greeting"
    GUPY = "gupy"
    BEISEN = "beisen"
    BEISEN_LEGACY = "beisen_legacy"
    BRIGHTERMONDAY = "brightermonday"
    BUILTIN = "builtin"
    BYTEDANCE = "bytedance"
    CAREERPLUG = "careerplug"
    JOBBANKCA = "jobbankca"
    JOBBERMAN = "jobberman"
    JOBSCZ = "jobscz"
    JOBSCH = "jobsch"
    KEKA = "keka"
    MANFRED = "manfred"
    CATSONE = "catsone"
    CLEARCOMPANY = "clearcompany"
    CORNERSTONE = "cornerstone"
    DARWINBOX = "darwinbox"
    DAYFORCE = "dayforce"
    EMPLOITIC = "emploitic"
    MERCOR = "mercor"
    MOKA = "moka"
    MYCAREERSFUTURE = "mycareersfuture"
    NINEHIRE = "ninehire"
    PANDAPE = "pandape"
    ADP = "adp"
    AMAZON = "amazon"
    APPLE = "apple"
    APPLICANTPRO = "applicantpro"
    APPLITRACK = "applitrack"
    JOBTECH_SE = "jobtech_se"
    HIREOLOGY = "hireology"
    HRMOS = "hrmos"
    INFOJOBS_ES = "infojobs_es"
    ISOLVED_HIRE = "isolved_hire"
    JAZZHR = "jazzhr"
    JD = "jd"
    PAYCOM = "paycom"
    PAYLOCITY = "paylocity"
    PEOPLEADMIN = "peopleadmin"
    PROGRAMATHOR = "programathor"
    RECRUITERBOX = "recruiterbox"
    REMOTEOK = "remoteok"
    SEEK = "seek"
    TALENTBREW = "talentbrew"
    TALENTIO = "talentio"
    TALENTSOFT = "talentsoft"
    TALEO_ENTERPRISE = "taleo_enterprise"
    TESLA = "tesla"
    THEHUB = "thehub"
    TIKTOK = "tiktok"
    UBER = "uber"
    UKG = "ukg"
    WANTED = "wanted"
    WANTEDLY = "wantedly"
    WELCOMETOTHEJUNGLE = "welcometothejungle"
    WELLFOUND = "wellfound"
    WEWORKREMOTELY = "weworkremotely"
    WORKABLE_MARKETPLACE = "workable_marketplace"
    YCOMBINATOR = "ycombinator"
    ZOHO_RECRUIT = "zoho_recruit"
    EU_JOBS = "eu_jobs"
    JOBSUCHE_DE = "jobsuche_de"
    WINTALENT = "wintalent"
    AVATURE = "avature"
    PHENOM = "phenom"


WorkplaceType = Literal["onsite", "hybrid", "remote", "onsite_or_remote"]
EmploymentType = Literal["FULL_TIME", "PART_TIME", "CONTRACT", "INTERN", "TEMPORARY"]
SalaryPeriod = Literal["HOUR", "DAY", "WEEK", "MONTH", "YEAR"]
EngagementType = Literal["permanent", "fixed_term", "independent_contractor", "temporary", "apprenticeship", "internship"]


@dataclass(frozen=True)
class JobLocation:
    label: str
    city: str | None = None
    region: str | None = None
    country_iso: str | None = None
    is_primary: bool | None = None


@dataclass(frozen=True)
class EducationRequirement:
    label: str
    requirement: str = "unspecified"


@dataclass
class Job:
    url: str
    title: str
    company: str
    ats_type: ATSType
    ats_id: str | None = None
    location: str | None = None
    country_iso: str | None = None
    region: str | None = None
    lat: float | None = None
    lon: float | None = None
    is_remote: bool | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_summary: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    experience: int | None = None
    employment_type: str | None = None
    department: str | None = None
    team: str | None = None
    requisition_id: str | None = None
    apply_url: str | None = None
    commitment: str | None = None
    description: str | None = None
    posted_at: datetime | None = None
    fetched_at: datetime | None = None
    application_deadline: datetime | None = None
    language: str | None = None
    raw: dict[str, Any] | None = None
    workplace_type: str | None = None
    locations: list | None = None
    job_category: str | None = None
    engagement_type: str | None = None
    education_requirements: list | None = None
    source_created_at: datetime | None = None
    source_updated_at: datetime | None = None
