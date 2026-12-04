"""Employer-platform readers BORROWED from kalil0321/ats-scrapers (MIT, files in jf/vendor/ats_scrapers/), seen from Job Finder.
Each reader has the signature of the older ones in jf/sources/ats/__init__.py: read(site, ctx) -> (vacancies, adverts_listed), so ats.PLATFORMS can mix
them. The copied scrapers do the reading; this file only turns their Job records into core.vacancy records and adds the standard's
conformance facts. Kind: ats. Terms: public career-site endpoints made for embedding; each vendor's developer terms are still
unread (BUILD-PLAN-MASTER open item 4), so nothing here is switched on by itself: a platform is read only for an employer the user
added (read 2026-11-18, status unclear, listed as a gap).
Rate: 1 request per second per host through jf.polite; 429 -> Retry-After cooldown saved to state/source_state.json. Cache: none.
Fixtures: tests/recorded/ats_<platform>/ (recorded pages, replayed through a fake session; no live network in tests).
Attribution: none shown to the user; the licence texts are in THIRD-PARTY-LICENSES.md and jf/vendor/ats_scrapers/LICENSE."""
import re

from ...core import vacancy

# platform key (as written in employers.json) -> (module with the copied scraper, class name, label shown on the job card)
PLATFORMS = {
    "greenhouse": ("greenhouse", "GreenhouseScraper", "Greenhouse"),
    "lever": ("lever", "LeverScraper", "Lever"),
    "recruitee": ("recruitee", "RecruiteeScraper", "Recruitee"),
    "personio": ("personio", "PersonioScraper", "Personio"),
    "softgarden": ("softgarden", "SoftgardenScraper", "Softgarden"),
    "varbi": ("varbi", "VarbiScraper", "Varbi"),
    "join_com": ("join_com", "JoinComScraper", "Join.com"),
    "breezy": ("breezy", "BreezyScraper", "Breezy"),
    "onlyfy": ("onlyfy", "OnlyfyScraper", "onlyfy"),
    "pinpoint": ("pinpoint", "PinpointScraper", "Pinpoint"),
    "bamboohr": ("bamboohr", "BambooHRScraper", "BambooHR"),
    "rippling": ("rippling", "RipplingScraper", "Rippling"),
    "icims": ("icims", "iCIMSScraper", "iCIMS"),
    "taleo": ("taleo", "TaleoScraper", "Taleo"),
    "hiringthing": ("hiringthing", "HiringThingScraper", "HiringThing"),
    "manatal": ("manatal", "ManatalScraper", "Manatal"),
    "jobvite": ("jobvite", "JobviteScraper", "Jobvite"),
    "jibe": ("jibe", "JibeScraper", "Jibe"),
    "oracle": ("oracle", "OracleScraper", "Oracle Recruiting"),
    "pageup": ("pageup", "PageUpScraper", "PageUp"),
    "beisen": ("beisen", "BeisenScraper", "Beisen"),
    "beisen_legacy": ("beisen_legacy", "BeisenLegacyScraper", "Beisen (legacy)"),
    "brightermonday": ("brightermonday", "BrighterMondayScraper", "BrighterMonday"),
    "builtin": ("builtin", "BuiltInScraper", "Built In"),
    "bytedance": ("bytedance", "BytedanceScraper", "ByteDance"),
    "careerplug": ("careerplug", "CareerPlugScraper", "CareerPlug"),
    "jobbankca": ("jobbankca", "JobBankCAScraper", "Job Bank Canada"),
    "jobberman": ("jobberman", "JobbermanScraper", "Jobberman"),
    "jobscz": ("jobs_cz", "JobsCzScraper", "jobs.cz"),
    "jobsch": ("jobsch", "JobsChScraper", "jobs.ch"),
    "keka": ("keka", "KekaScraper", "Keka"),
    "manfred": ("manfred", "ManfredScraper", "Manfred"),
    "feishu_hire": ("feishu_hire", "FeishuHireScraper", "Feishu Hire"),
    "gem": ("gem", "GemScraper", "Gem"),
    "getonbrd": ("getonbrd", "GetOnBrdScraper", "Get on Board"),
    "google": ("google", "GoogleScraper", "Google Careers"),
    "greeting": ("greeting", "GreetingScraper", "Greeting"),
    "gupy": ("gupy", "GupyScraper", "Gupy"),
    "adp": ("adp", "ADPWorkforceNowScraper", "ADP Workforce Now"),
    "amazon": ("amazon", "AmazonScraper", "Amazon Jobs"),
    "apple": ("apple", "AppleScraper", "Apple Jobs"),
    "applicantpro": ("applicantpro", "ApplicantProScraper", "ApplicantPro"),
    "applitrack": ("applitrack", "AppliTrackScraper", "AppliTrack"),
    "jobtech_se": ("jobtech_se", "JobtechSeScraper", "JobTech job search"),
    "eu_jobs": ("eu_jobs", "EuJobsScraper", "EU job portal"),
    "jobsuche_de": ("jobsuche_de", "JobsucheDeScraper", "Federal job search"),
    "wintalent": ("wintalent", "WinTalentScraper", "WinTalent"),
    "avature": ("avature", "AvatureScraper", "Avature"),
    "phenom": ("phenom", "PhenomScraper", "Phenom"),
    "hireology": ("hireology", "HireologyScraper", "Hireology"),
    "hrmos": ("hrmos", "HrmosScraper", "HRMOS"),
    "infojobs_es": ("infojobs_es", "InfoJobsSpainScraper", "InfoJobs Spain"),
    "isolved_hire": ("isolved_hire", "IsolvedHireScraper", "isolved Hire"),
    "jazzhr": ("jazzhr", "JazzHRScraper", "JazzHR"),
    "jd": ("jd", "JDScraper", "JD.com"),
    "catsone": ("catsone", "CatsOneScraper", "CATS"),
    "clearcompany": ("clearcompany", "ClearCompanyScraper", "ClearCompany"),
    "cornerstone": ("cornerstone", "CornerstoneScraper", "Cornerstone"),
    "darwinbox": ("darwinbox", "DarwinboxScraper", "Darwinbox"),
    "dayforce": ("dayforce", "DayforceScraper", "Dayforce"),
    "emploitic": ("emploitic", "EmploiticScraper", "Emploitic"),
    "seek": ("seek", "SeekScraper", "SEEK, JobsDB and JobStreet"),
    "talentbrew": ("talentbrew", "TalentBrewScraper", "TalentBrew"),
    "talentio": ("talentio", "TalentioScraper", "Talentio"),
    "talentsoft": ("talentsoft", "TalentsoftScraper", "Talentsoft"),
    "taleo_enterprise": ("taleo_enterprise", "TaleoEnterpriseScraper", "Taleo Enterprise"),
    "tesla": ("tesla", "TeslaScraper", "Tesla Careers"),
    "mercor": ("mercor", "MercorScraper", "Mercor"),
    "moka": ("moka", "MokaScraper", "Moka"),
    "mycareersfuture": ("mycareersfuture", "MyCareersFutureScraper", "MyCareersFuture"),
    "ninehire": ("ninehire", "NinehireScraper", "Ninehire"),
    "pandape": ("pandape", "PandapeScraper", "Pandapé"),
    "paycom": ("paycom", "PaycomScraper", "Paycom"),
    "paylocity": ("paylocity", "PaylocityScraper", "Paylocity"),
    "peopleadmin": ("peopleadmin", "PeopleAdminScraper", "PeopleAdmin"),
    "programathor": ("programathor", "ProgramathorScraper", "Programathor"),
    "recruiterbox": ("recruiterbox", "RecruiterboxScraper", "Recruiterbox"),
    "remoteok": ("remoteok", "RemoteOKScraper", "Remote OK"),
    "welcometothejungle": ("welcometothejungle", "WTTJScraper", "Welcome to the Jungle"),
    "wellfound": ("wellfound", "WellfoundScraper", "Wellfound"),
    "weworkremotely": ("weworkremotely", "WeWorkRemotelyScraper", "We Work Remotely"),
    "workable_marketplace": ("workable_marketplace", "WorkableMarketplaceScraper", "Workable marketplace"),
    "ycombinator": ("ycombinator", "YCombinatorScraper", "Y Combinator jobs"),
    "zoho_recruit": ("zoho_recruit", "ZohoRecruitScraper", "Zoho Recruit"),
    "thehub": ("thehub", "TheHubScraper", "The Hub"),
    "tiktok": ("tiktok", "TikTokScraper", "TikTok Careers"),
    "uber": ("uber", "UberScraper", "Uber Careers"),
    "ukg": ("ukg", "UKGProScraper", "UKG Pro Recruiting"),
    "wanted": ("wanted", "WantedScraper", "Wanted"),
    "wantedly": ("wantedly", "WantedlyScraper", "Wantedly"),
}


def _scraper(platform, site, **kwargs):
    import importlib
    module, cls, _ = PLATFORMS[platform]
    return getattr(importlib.import_module(f"jf.vendor.ats_scrapers.scrapers.{module}"), cls)(site, **kwargs)


def nice(token):
    name = re.sub(r"[-_]+", " ", token)
    return name.upper() if len(name) <= 3 else name.title()


EU_PLACE = re.compile(r"^\s*([A-Za-z]{2})\s*(?:\(([^)]*)\))?\s*$")       # the borrowed EU portal reader's place: 'DE (DE12, DE34)' or 'DE'
EU_CODES = re.compile(r"^\s*[A-Za-z]{2}(\s*,\s*[A-Za-z]{2})+\s*$")         # or a list of country codes: 'DE, AT'


def _eu_place(location):
    """(place in words, [region codes]) for the EU job portal reader's 'DE (DE12, DE34)', 'DE' or 'DE, AT': the same countries in words as the
    EURES board reader (jf/sources/boards/eures._place), so the place check keeps it; an unexpected text is left as it was."""
    from ..boards import eures
    text = location or ""
    if EU_CODES.match(text):
        return eures._place({"locationMap": {c.strip().upper(): [] for c in text.split(",")}})
    m = EU_PLACE.match(text)
    if not m:
        return text, []
    regions = [r.strip().upper() for r in (m.group(2) or "").split(",") if r.strip()]
    return eures._place({"locationMap": {m.group(1).upper(): regions}})


def to_vacancy(job, label, site="", platform=""):
    """A copied scraper's Job -> the common vacancy record (title, employer, place and url always filled when the scraper had them).
    The employer is the company's own name when the scraper had one; a bare tenant name or a host name is tidied as the older readers did.
    Lever's extra places (allLocations) and its commitment ('Permanent', 'Heltid') are kept, as they were before the borrow. The EU job portal's
    place ('DE (DE12, DE34)') becomes the country in words with the region codes kept as data, as the EURES board reader does."""
    published = job.posted_at.isoformat() if getattr(job, "posted_at", None) else ""
    employer = job.company or ""
    if site and (not employer or employer.lower() == site.lower() or (" " not in employer and "." in employer)):
        employer = nice(site)
    regions = None
    places = [job.location or ""]
    if platform == "eu_jobs":
        places[0], regions = _eu_place(job.location)
    cats = (job.raw or {}).get("categories") or {}
    places += [x for x in (cats.get("allLocations") or []) if isinstance(x, str)]
    location = "; ".join(dict.fromkeys(x for x in places if x))
    kind = (job.commitment or "").strip() or (job.employment_type or "").replace("_", " ").lower()
    v = vacancy(job.title, employer, location, label, job.url, job.apply_url or job.url, published,
                job.description or "", kind, source_id=job.ats_id or "", remote=job.is_remote)
    if getattr(job, "requisition_id", None):
        v["requisition_id"] = str(job.requisition_id)
    if deadline := getattr(job, "application_deadline", None):
        v["application_deadline"] = deadline.isoformat()
    if regions is not None:
        v["regions"] = regions
    return v


def read(platform, site, ctx=None):
    """Read one employer on one platform. Raises what the scraper raises (a failing employer is the caller's problem, as before)."""
    label = PLATFORMS[platform][2]
    board = str(site)
    if platform == "lever" and board.startswith("eu:"):        # a board on jobs.eu.lever.co (ats.discover): the copied scraper reads the region from its address
        board = board[3:]
        site = f"https://jobs.eu.lever.co/{board}"
    defer_details = platform == "jobvite" and bool((ctx or {}).get("roles"))
    opts = {"include_descriptions": False} if defer_details else {}
    scraper = _scraper(platform, site, **opts)
    jobs = scraper.fetch()
    vacancies = [to_vacancy(j, label, board, platform) for j in jobs]
    if defer_details:
        def details(job):
            full = scraper.get_job_detail(job)
            if full is None:
                return {"closed": True}
            advert = to_vacancy(full, label, board, platform)
            return {"raw": advert["description"], "location": advert["location"], "published": advert["published"],
                    "apply_url": advert["apply_url"], "requisition_id": advert.get("requisition_id"),
                    "employer": advert["employer"], "employment_type": advert["employment_type"],
                    "remote": advert["remote"], "original_listing": bool(advert["description"])}

        for job, advert in zip(jobs, vacancies):
            advert["_detail"] = lambda job=job: details(job)
            advert["geo_pending"] = True
    return vacancies, len(jobs)


def make_reader(platform):
    def reader(site, ctx):
        return read(platform, site, ctx)
    reader.__name__ = platform
    return reader
