"""Employer-platform (ATS) connectors. One connector per recruitment platform, reused for every employer on
that platform; employers themselves are listed in employers.json, never in code.
Kind: ats. Terms: public career-site endpoints made for embedding; vendors' developer terms still unread (read 2026-11-18, gap:
BUILD-PLAN-MASTER open item 4). Rate: 1 request per second per host (jf/polite.py), 429 -> Retry-After cooldown saved to
state/source_state.json for every host. Cache: none (employer lists are read fresh each search). Attribution: greenhouse, lever,
recruitee and personio are read by files BORROWED from kalil0321/ats-scrapers (MIT), see jf/sources/ats/readers.py and THIRD-PARTY-LICENSES.md.
Fixtures: tests/recorded/ats_greenhouse/, ats_lever/, ats_recruitee/, ats_personio/ (recorded pages).

Each connector takes a site id and returns (vacancies, adverts_listed). Connectors do NOT judge relevance:
they return what the employer lists (or what its search returns for the configured places) in the common
format, with a `detail` function when the full advert needs a second request.

Only public, unauthenticated interfaces are used. Tested live: greenhouse, lever, ashby, smartrecruiters,
teamtailor, workable, workday, eightfold, successfactors, jobylon.  Not implemented: iCIMS (no public
interface was found or tested)."""
import re
from concurrent.futures import ThreadPoolExecutor

import requests                                                                    # noqa: F401  (tests reach ats.requests)

from jf import polite
from jf.profile import countries
from jf.core import paths                                                  # noqa: F401  (tests patch ats.polite.request)
from ...core import Result, load_json, short_err, vacancy                                      # noqa: F401
from ...polite import http_json, http_text                                         # noqa: F401  (the names tests patch: ats.http_json, ats.http_text)
from . import readers as ats_readers
from ._common import PAGE_CAP, nice                                                # noqa: F401
from .ashby import ashby                                                           # noqa: F401
from .eightfold import eightfold                                                   # noqa: F401
from .jobylon import jobylon                                                       # noqa: F401
from .smartrecruiters import smartrecruiters, sr_countries, sr_detail, sr_vacancy  # noqa: F401
from .successfactors import SF_DESC, _text_retry, sf_detail, successfactors        # noqa: F401
from .jobadder import jobadder
from .teamtailor import teamtailor                                                 # noqa: F401
from .workable import workable                                                     # noqa: F401
from .workday import workday                                                       # noqa: F401
from jf.core import errlog

greenhouse = ats_readers.make_reader("greenhouse")      # BORROWED (ats-scrapers, MIT)
lever = ats_readers.make_reader("lever")                # BORROWED (ats-scrapers, MIT)
recruitee = ats_readers.make_reader("recruitee")        # BORROWED (ats-scrapers, MIT)
personio = ats_readers.make_reader("personio")          # BORROWED (ats-scrapers, MIT)
softgarden = ats_readers.make_reader("softgarden")      # BORROWED (ats-scrapers, MIT)
varbi = ats_readers.make_reader("varbi")                # BORROWED (ats-scrapers, MIT)
join_com = ats_readers.make_reader("join_com")          # BORROWED (ats-scrapers, MIT)
breezy = ats_readers.make_reader("breezy")              # BORROWED (ats-scrapers, MIT)
onlyfy = ats_readers.make_reader("onlyfy")              # BORROWED (ats-scrapers, MIT)
pinpoint = ats_readers.make_reader("pinpoint")          # BORROWED (ats-scrapers, MIT)
bamboohr = ats_readers.make_reader("bamboohr")          # BORROWED (ats-scrapers, MIT)
rippling = ats_readers.make_reader("rippling")          # BORROWED (ats-scrapers, MIT)
icims = ats_readers.make_reader("icims")                # BORROWED (ats-scrapers, MIT)
taleo = ats_readers.make_reader("taleo")                # BORROWED (ats-scrapers, MIT)
hiringthing = ats_readers.make_reader("hiringthing")    # BORROWED (ats-scrapers, MIT)
manatal = ats_readers.make_reader("manatal")            # BORROWED (ats-scrapers, MIT)
jobvite = ats_readers.make_reader("jobvite")            # BORROWED (ats-scrapers, MIT; needs beautifulsoup4)
jibe = ats_readers.make_reader("jibe")                  # BORROWED (ats-scrapers, MIT); site = the career-site host, e.g. careers.example.com
oracle = ats_readers.make_reader("oracle")              # BORROWED (ats-scrapers, MIT); site = the full careers URL (https://<host>.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1)
beisen = ats_readers.make_reader("beisen")              # BORROWED (ats-scrapers, MIT); site = the zhiye.com subdomain (a current Beisen career site)
beisen_legacy = ats_readers.make_reader("beisen_legacy")  # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the zhiye.com subdomain of a pre-2022 Beisen site
brightermonday = ats_readers.make_reader("brightermonday")  # BORROWED (ats-scrapers, MIT); a whole job board: site = ke, ug or all
builtin = ats_readers.make_reader("builtin")            # BORROWED (ats-scrapers, MIT); a whole job board (US tech jobs): the site value is ignored
bytedance = ats_readers.make_reader("bytedance")        # BORROWED (ats-scrapers, MIT); ByteDance's own careers: the site value is ignored
careerplug = ats_readers.make_reader("careerplug")      # BORROWED (ats-scrapers, MIT); site = the account name of <account>.careerplug.com
jobbankca = ats_readers.make_reader("jobbankca")        # BORROWED (ats-scrapers, MIT); Canada's Job Bank (federal job board): the site value is ignored (write "ca")
jobberman = ats_readers.make_reader("jobberman")        # BORROWED (ats-scrapers, MIT); a whole job board: site = ng, gh or all
jobscz = ats_readers.make_reader("jobscz")              # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); a whole job board (Czech Republic): the site value is ignored (write "cz")
jobsch = ats_readers.make_reader("jobsch")              # BORROWED (ats-scrapers, MIT); a whole job board (Switzerland): the site value is ignored (write "ch")
keka = ats_readers.make_reader("keka")                  # BORROWED (ats-scrapers, MIT); site = the career-page address of a Keka tenant (<tenant>.keka.com/careers)
manfred = ats_readers.make_reader("manfred")            # BORROWED (ats-scrapers, MIT); a whole job board (Spanish-speaking developer jobs): the site value is ignored (write "es")
pageup = ats_readers.make_reader("pageup")            # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = <client id>/<channel>/<locale>, e.g. 123/main/en
feishu_hire = ats_readers.make_reader("feishu_hire")    # BORROWED (ats-scrapers, MIT); site = the tenant label (e.g. nio)
gem = ats_readers.make_reader("gem")                    # BORROWED (ats-scrapers, MIT); site = the board id on jobs.gem.com
getonbrd = ats_readers.make_reader("getonbrd")          # BORROWED (ats-scrapers, MIT); a whole job board: the site value is ignored (write "latam")
google = ats_readers.make_reader("google")              # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); Google's own careers pages: the site value is ignored (write "google")
greeting = ats_readers.make_reader("greeting")          # BORROWED (ats-scrapers, MIT); site = the tenant label of <tenant>.career.greetinghr.com
gupy = ats_readers.make_reader("gupy")                  # BORROWED (ats-scrapers, MIT); site = the tenant subdomain of <tenant>.gupy.io
adp = ats_readers.make_reader("adp")                    # BORROWED (ats-scrapers, MIT); site = the public ADP Workforce Now recruitment link (https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=...&ccId=...)
amazon = ats_readers.make_reader("amazon")              # BORROWED (ats-scrapers, MIT); Amazon's own careers (amazon.jobs): the site value is ignored (write "amazon")
apple = ats_readers.make_reader("apple")                # BORROWED (ats-scrapers, MIT); Apple's own careers (jobs.apple.com): the site value is ignored (write "apple")
applicantpro = ats_readers.make_reader("applicantpro")  # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the tenant label of <tenant>.applicantpro.com
applitrack = ats_readers.make_reader("applitrack")      # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the tenant name of www.applitrack.com/<tenant>/onlineapp
hireology = ats_readers.make_reader("hireology")        # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the tenant name of careers.hireology.com/<tenant>
hrmos = ats_readers.make_reader("hrmos")                # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the tenant of hrmos.co/pages/<tenant>/jobs
infojobs_es = ats_readers.make_reader("infojobs_es")    # BORROWED (ats-scrapers, MIT); a whole job board (Spain): the site value is ignored (write "es"); behind a bot wall, a stopped read is an error
isolved_hire = ats_readers.make_reader("isolved_hire")  # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the tenant label of <tenant>.isolvedhire.com
jazzhr = ats_readers.make_reader("jazzhr")              # BORROWED (ats-scrapers, MIT; needs beautifulsoup4 for old themes); site = the tenant label of <tenant>.applytojob.com
jd = ats_readers.make_reader("jd")                      # BORROWED (ats-scrapers, MIT); JD.com's own careers (zhaopin.jd.com): the site value is ignored (write "jd")
jobtech_se = ats_readers.make_reader("jobtech_se")  # BORROWED (ats-scrapers, MIT); the national public job board: the site value is ignored (write "se")
eu_jobs = ats_readers.make_reader("eu_jobs")            # BORROWED (ats-scrapers, MIT); the EU job portal: site = an optional search word (write "eu" for none); a read stops after 20,000 vacancies
wintalent = ats_readers.make_reader("wintalent")        # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the employer's portal link on hotjob.cn (https://<tenant>.hotjob.cn/SU<24 hex>, or .../wt/<tenant> for an older portal)
avature = ats_readers.make_reader("avature")            # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the tenant label of <tenant>.avature.net, or the full careers link of a custom domain; a board that refuses plain requests stops with an error
phenom = ats_readers.make_reader("phenom")              # BORROWED (ats-scrapers, MIT); site = the careers site link (https://<host>, or https://<host>/<country>/<lang> for a non-default tenant); a bot-check page stops the read with an error
jobsuche_de = ats_readers.make_reader("jobsuche_de")    # BORROWED (ats-scrapers, MIT); a federal job-search service: site = an optional search word (write "de" for none); a read stops after 500 postings (one detail request each)
catsone = ats_readers.make_reader("catsone")            # BORROWED (ats-scrapers, MIT); site = the tenant label of <tenant>.catsone.com, or tenant/portal number
clearcompany = ats_readers.make_reader("clearcompany")  # BORROWED (ats-scrapers, MIT); site = the career-site name of apply.clearcompany.com/<site>
cornerstone = ats_readers.make_reader("cornerstone")    # BORROWED (ats-scrapers, MIT); site = the tenant label of <tenant>.csod.com, or the full career-site link
darwinbox = ats_readers.make_reader("darwinbox")        # BORROWED (ats-scrapers, MIT); site = <tenant> or <tenant>.in / <tenant>.com of <tenant>.darwinbox.in/.com
dayforce = ats_readers.make_reader("dayforce")          # BORROWED (ats-scrapers, MIT); site = <tenant>/<board code> of jobs.dayforcehcm.com
emploitic = ats_readers.make_reader("emploitic")        # BORROWED (ats-scrapers, MIT); a whole job board (Algeria): the site value is ignored (write "dz")
mercor = ats_readers.make_reader("mercor")              # BORROWED (ats-scrapers, MIT); Mercor's contract listings (work.mercor.com): the site value is ignored (write "mercor")
moka = ats_readers.make_reader("moka")                  # BORROWED (ats-scrapers, MIT); site = <tenant>/<site id> of app.mokahr.com (optional leading hire-r1/, optional trailing /campus); an encrypted list needs the cryptography package
mycareersfuture = ats_readers.make_reader("mycareersfuture")  # BORROWED (ats-scrapers, MIT); Singapore's public job portal: the site value is ignored (write "sg"); a full read takes about 25 minutes
ninehire = ats_readers.make_reader("ninehire")          # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the tenant label of <tenant>.ninehire.site
pandape = ats_readers.make_reader("pandape")            # BORROWED (ats-scrapers, MIT); site = the company label of <company>.pandape.infojobs.com.br
paycom = ats_readers.make_reader("paycom")              # BORROWED (ats-scrapers, MIT); site = the 32-character portal token of the public Paycom career page (or its link)
paylocity = ats_readers.make_reader("paylocity")        # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the board id (a UUID) of recruiting.paylocity.com/Recruiting/Jobs/All/<id>, or that link
peopleadmin = ats_readers.make_reader("peopleadmin")    # BORROWED (ats-scrapers, MIT); site = the tenant label of <tenant>.peopleadmin.com, or a link of that portal
programathor = ats_readers.make_reader("programathor")  # BORROWED (ats-scrapers, MIT); a whole job board: the site value is ignored; the site answers 403 to addresses outside its home country
recruiterbox = ats_readers.make_reader("recruiterbox")  # BORROWED (ats-scrapers, MIT); site = the client name of Recruiterbox / Trakstar Hire (<client>.hire.trakstar.com)
remoteok = ats_readers.make_reader("remoteok")          # BORROWED (ats-scrapers, MIT); a whole job board (remote tech jobs): the site value is ignored
seek = ats_readers.make_reader("seek")                  # BORROWED (ats-scrapers, MIT); the SEEK, JobsDB and JobStreet job boards: site = a two-letter region code from the scraper's table, or all
talentbrew = ats_readers.make_reader("talentbrew")      # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the Radancy TalentBrew career-site host, e.g. jobs.example.com
talentio = ats_readers.make_reader("talentio")          # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the full portal link (https://open.talentio.com/r/1/c/<namespace>/homes/<id>)
talentsoft = ats_readers.make_reader("talentsoft")      # BORROWED (ats-scrapers, MIT); site = the site label of <site>.talent-soft.com, or any link of that career site
taleo_enterprise = ats_readers.make_reader("taleo_enterprise")  # BORROWED (ats-scrapers, MIT); site = <zone>.taleo.net/<career section>, or a link of the section
tesla = ats_readers.make_reader("tesla")                # BORROWED (ats-scrapers, MIT); Tesla's own careers: the site value is ignored (write "tesla")
welcometothejungle = ats_readers.make_reader("welcometothejungle")  # BORROWED (ats-scrapers, MIT); site = the company slug of a Welcome to the Jungle page (companies/<slug>), or * for the whole board
wellfound = ats_readers.make_reader("wellfound")        # BORROWED (ats-scrapers, MIT); a whole job board (startup jobs, read through its role pages): the site value is ignored
weworkremotely = ats_readers.make_reader("weworkremotely")  # BORROWED (ats-scrapers, MIT); a whole job board (remote jobs): the site value is ignored
workable_marketplace = ats_readers.make_reader("workable_marketplace")  # BORROWED (ats-scrapers, MIT); the whole Workable job marketplace: the site value is ignored; a full read is very long
ycombinator = ats_readers.make_reader("ycombinator")    # BORROWED (ats-scrapers, MIT); Y Combinator startup jobs: the site value is ignored; a full read takes about half an hour
zoho_recruit = ats_readers.make_reader("zoho_recruit")  # BORROWED (ats-scrapers, MIT); site = the career-site host <tenant>.zohorecruit.<tld>, or its /jobs/<portal> link
thehub = ats_readers.make_reader("thehub")              # BORROWED (ats-scrapers, MIT); a whole job board (Nordic startup jobs): the site value is ignored
tiktok = ats_readers.make_reader("tiktok")              # BORROWED (ats-scrapers, MIT); TikTok's own careers: the site value is ignored (write "global")
uber = ats_readers.make_reader("uber")                  # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); Uber's own careers: the site value is ignored
ukg = ats_readers.make_reader("ukg")                    # BORROWED (ats-scrapers, MIT; needs beautifulsoup4); site = the board link https://<host>/<tenant>/JobBoard/<board id> of a UKG Pro recruiting host
wanted = ats_readers.make_reader("wanted")              # BORROWED (ats-scrapers, MIT); a whole job board (tech jobs, two country sites): the site value is ignored
wantedly = ats_readers.make_reader("wantedly")          # BORROWED (ats-scrapers, MIT); site = the company slug of its Wantedly page (case matters)


PLATFORMS = {"seek": seek, "talentbrew": talentbrew, "talentio": talentio, "talentsoft": talentsoft, "taleo_enterprise": taleo_enterprise, "tesla": tesla,
             "thehub": thehub, "tiktok": tiktok, "uber": uber, "ukg": ukg, "wanted": wanted, "wantedly": wantedly,
             "greenhouse": greenhouse, "lever": lever, "recruitee": recruitee, "personio": personio, "softgarden": softgarden, "varbi": varbi, "join_com": join_com, "breezy": breezy, "onlyfy": onlyfy, "pinpoint": pinpoint, "bamboohr": bamboohr, "rippling": rippling, "icims": icims, "taleo": taleo, "hiringthing": hiringthing, "manatal": manatal, "jobvite": jobvite, "jibe": jibe, "oracle": oracle, "pageup": pageup, "feishu_hire": feishu_hire, "gem": gem, "getonbrd": getonbrd, "google": google, "greeting": greeting, "gupy": gupy,"catsone": catsone, "clearcompany": clearcompany, "cornerstone": cornerstone, "darwinbox": darwinbox, "dayforce": dayforce, "emploitic": emploitic,
             "ashby": ashby, "smartrecruiters": smartrecruiters,
             "jobadder": jobadder, "teamtailor": teamtailor, "workable": workable, "workday": workday, "eightfold": eightfold,
             "successfactors": successfactors, "jobylon": jobylon,
             "welcometothejungle": welcometothejungle, "wellfound": wellfound, "weworkremotely": weworkremotely,
             "workable_marketplace": workable_marketplace, "ycombinator": ycombinator, "zoho_recruit": zoho_recruit,
             "hireology": hireology, "hrmos": hrmos, "infojobs_es": infojobs_es, "isolved_hire": isolved_hire, "jazzhr": jazzhr, "jd": jd,
             "adp": adp, "amazon": amazon, "apple": apple, "applicantpro": applicantpro, "applitrack": applitrack, "jobtech_se": jobtech_se, "eu_jobs": eu_jobs, "jobsuche_de": jobsuche_de, "wintalent": wintalent, "avature": avature, "phenom": phenom,
             "beisen": beisen, "beisen_legacy": beisen_legacy, "brightermonday": brightermonday, "builtin": builtin, "bytedance": bytedance, "careerplug": careerplug,
             "jobbankca": jobbankca, "jobberman": jobberman, "jobscz": jobscz, "jobsch": jobsch, "keka": keka, "manfred": manfred,
             "mercor": mercor, "moka": moka, "mycareersfuture": mycareersfuture, "ninehire": ninehire, "pandape": pandape,
             "paycom": paycom, "paylocity": paylocity, "peopleadmin": peopleadmin, "programathor": programathor, "recruiterbox": recruiterbox, "remoteok": remoteok}


# How an employer's platform and site id are recognised from any vacancy link seen in the market-wide
# sources. This is what lets the watch list grow by itself instead of being typed in.
DISCOVER = [("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_(?:board|app)(?:/js)?/?\?(?:[\w=&-]*&)?for=)?([\w-]+)")),
            ("lever", re.compile(r"jobs\.(eu\.)?lever\.co/([\w-]+)")),     # an EU board is read on Lever's EU host: site 'eu:<board>' (30 Nov 2026)
            ("ashby", re.compile(r"jobs\.ashbyhq\.com/([\w.-]+)")),
            ("jobadder", re.compile(r"https://clientapps[.]jobadder[.]com/([0-9]+/[a-z0-9][a-z0-9-]*)(?:[/?#]|$)", re.I)),
            ("teamtailor", re.compile(r"https?://([\w-]+)\.teamtailor\.com")),
            ("recruitee", re.compile(r"https?://([\w-]+)\.recruitee\.com")),
            ("personio", re.compile(r"https?://([\w-]+)\.jobs\.personio\.(?:de|com)")),
            ("softgarden", re.compile(r"https?://([\w-]+)\.career\.softgarden\.de")),
            ("varbi", re.compile(r"https?://([\w-]+)\.varbi\.com")),
            ("join_com", re.compile(r"https?://join\.com/companies/([\w-]+)")),
            ("breezy", re.compile(r"https?://([\w-]+)\.breezy\.hr")),
            ("onlyfy", re.compile(r"https?://([\w-]+)\.onlyfy\.jobs")),
            ("pinpoint", re.compile(r"https?://([\w-]+)\.pinpointhq\.com")),
            ("bamboohr", re.compile(r"https?://([\w-]+)\.bamboohr\.com")),
            ("rippling", re.compile(r"https?://ats\.rippling\.com/([\w-]+)")),
            ("icims", re.compile(r"https?://(?:us)?careers-([\w-]+)\.icims\.com")),
            ("taleo", re.compile(r"(https://[\w-]+\.tbe\.taleo\.net/[\w-]+/ats/careers/v2/searchResults\?[\w=&%.-]+)")),
            ("hiringthing", re.compile(r"https?://([\w-]+)\.hiringthing\.com")),
            ("manatal", re.compile(r"https?://www\.careers-page\.com/([\w.~-]+)")),
            ("jobvite", re.compile(r"https?://jobs\.jobvite\.com/((?:careers/)?[\w-]+)")),
            ("pageup", re.compile(r"https?://careers\.pageuppeople\.com/(\d+)/([\w-]+)/([A-Za-z]{2}(?:-[A-Za-z]{2})?)(?:/|$)")),
            ("feishu_hire", re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.jobs\.feishu\.cn")),
            ("gem", re.compile(r"https?://jobs\.gem\.com/([\w-]+)")),
            ("greeting", re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.career\.greetinghr\.com")),
            ("gupy", re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.gupy\.io")),
            ("moka", re.compile(r"https?://app\.mokahr\.com/social-recruitment/([\w.-]+)/(\d+)")),   # site '<tenant>/<site id>'
            ("ninehire", re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.ninehire\.site")),
            ("pandape", re.compile(r"https?://(?!(?:www|empregos)\.)([a-z0-9][a-z0-9-]*)\.pandape\.infojobs\.com\.br")),
            ("paycom", re.compile(r"https?://www\.paycomonline\.net/v4/ats/web\.php/portal/([0-9a-f]{32})", re.I)),
            ("paylocity", re.compile(r"https?://recruiting\.paylocity\.com/Recruiting/Jobs/All/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", re.I)),
            ("peopleadmin", re.compile(r"https?://(?!www\.)([a-z0-9][a-z0-9-]*)\.peopleadmin\.com")),
            ("recruiterbox", re.compile(r"https?://(?!www\.)([a-z0-9][a-z0-9-]*)\.hire\.trakstar\.com")),
            ("beisen", re.compile(r"https?://([\w-]+)\.zhiye\.com")),                            # a legacy Beisen site is not told apart by its address
            ("careerplug", re.compile(r"https?://(?!(?:app|www)\.)([\w-]+)\.careerplug\.com")),
            ("catsone", re.compile(r"https?://(?!www\.)([\w-]+)\.catsone\.com/careers/(\d+)")),     # site 'tenant/portal number'
            ("catsone", re.compile(r"https?://(?!www\.)([\w-]+)\.catsone\.com")),
            ("clearcompany", re.compile(r"https?://apply\.clearcompany\.com/([A-Za-z0-9][\w-]*)")),
            ("darwinbox", re.compile(r"https?://([\w-]+\.darwinbox\.(?:in|com))")),                # site '<tenant>.in' or '<tenant>.com'
            ("dayforce", re.compile(r"https?://jobs\.dayforcehcm\.com/(?:[a-z]{2}-[A-Za-z]{2}/)?([A-Za-z0-9][\w-]*)/([A-Za-z0-9][\w-]*)")),
            ("applicantpro", re.compile(r"https?://(?!(?:www|app)\.)([a-z0-9][a-z0-9-]*)\.applicantpro\.com")),
            ("hireology", re.compile(r"https?://careers\.hireology\.com/([\w.~-]+)")),
            ("hrmos", re.compile(r"https?://hrmos\.co/pages/([a-z0-9][a-z0-9-]*)", re.I)),
            ("wantedly", re.compile(r"https?://(?:www\.)?wantedly\.com/companies/([A-Za-z0-9][A-Za-z0-9_-]*)")),   # the slug is case-sensitive
            ("isolved_hire", re.compile(r"https?://(?!(?:www|app)\.)([a-z0-9][a-z0-9-]*)\.isolvedhire\.com")),
            ("jazzhr", re.compile(r"https?://(?!(?:www|app)\.)([a-z0-9][a-z0-9-]*)\.applytojob\.com")),
            ("applitrack", re.compile(r"https?://(?:www\.)?applitrack\.com/([\w-]+)/onlineapp", re.I)),
            ("avature", re.compile(r"https?://(?!(?:www|app)\.)([a-z0-9][a-z0-9-]*)\.avature\.net", re.I)),
            ("workable", re.compile(r"apply\.workable\.com/([\w-]+)/")),
            ("welcometothejungle", re.compile(r"https?://www\.welcometothejungle\.com/(?:[a-z]{2}/)?companies/([\w-]+)")),
            ("smartrecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)/")),
            ("workday", re.compile(r"https?://([\w-]+\.wd\d+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)")),
            ("eightfold", re.compile(r"https?://(([\w-]+)\.eightfold\.ai)")),                     # site '<host>|<employer>.com' (S25.1)
            ("successfactors", re.compile(r"https?://((?:career|jobs|performancemanager)[\w-]*\.successfactors\.(?:com|eu))")),
            ("jobylon", re.compile(r"(?:emp\.jobylon\.com/(?:[a-z]{2}/)?companies/|feed\.jobylon\.com/feeds/)([\w-]+)"))]



def _site_of(platform, m):
    """The site id one DISCOVER match names, or None for a word that is part of the platform's own addresses ('embed', 'jobs')."""
    if platform == "lever":                       # jobs.eu.lever.co answers 404 on the US host (30 Nov 2026), so the region is part of the id
        return None if m.group(2).lower() in ("embed", "job", "jobs", "www") else ("eu:" if m.group(1) else "") + m.group(2)
    if m.group(1).lower() in ("embed", "job", "jobs", "www"):
        return None
    if platform == "eightfold":
        return f"{m.group(1)}|{m.group(2)}.com"
    return "/".join(m.groups())


def discover(url):
    for platform, rx in DISCOVER:
        m = rx.search(url or "")
        site = _site_of(platform, m) if m else None
        if site:
            return platform, site
    return None


def discover_in_page(html):
    """(platform, site) of the one employer board a careers page embeds or links to (a Greenhouse script, a Lever or Ashby link ...), so a
    company's own careers address is enough to find its platform. Two or more different boards on one page are unclear: None, never a guess.
    Only the platforms whose board address cannot be a vendor's own page are looked for (PAGE_PLATFORMS): on a page, a link to a vendor's
    site, login or files (www.<vendor>.com, app.<vendor>.com, static.<vendor>.ai) would otherwise read as a board (Opus review, 30 Nov 2026)."""
    from html import unescape
    from urllib.parse import unquote
    text = unquote(unescape(html or ""))          # '&amp;for=acme' and 'b=https%3A%2F%2Fjobs.lever.co%2Facme' are links too
    found = {}
    for platform, rx in DISCOVER:
        if platform not in PAGE_PLATFORMS:
            continue
        for m in rx.finditer(text):
            site = _site_of(platform, m)
            if site and site.split(":")[-1].lower() not in NOT_A_BOARD:
                found.setdefault((platform, site.lower()), (platform, site))
    return next(iter(found.values())) if len(found) == 1 else None


PAGE_PLATFORMS = ("greenhouse", "lever", "ashby")
NOT_A_BOARD = {"api", "app", "apps", "assets", "cdn", "static", "embed", "job", "jobs", "www", "login", "signin", "careers", "help", "support", "docs"}



# AZ-AUDIT 1.4 (Opus review 1 of MATCH-TRUST2): every platform of the watch list is one of the two. EMPLOYER_PAGE_SYSTEMS are the systems an employer
# runs its own job page on (an applicant tracking system, or one company's own careers site): a job read there is listed while it is open, so it is
# marked employer_page. BOARDS are job boards and public job services read through the same list: their adverts keep the 30-day rule. A new platform
# must be put in one of them (tests/test_match_trust_open_on_employer_page.py fails otherwise).
EMPLOYER_PAGE_SYSTEMS = frozenset("""adp amazon apple applicantpro applitrack ashby avature bamboohr beisen beisen_legacy breezy bytedance careerplug catsone
    clearcompany cornerstone darwinbox dayforce eightfold feishu_hire gem google greenhouse gupy hireology hiringthing hrmos icims isolved_hire jazzhr jd jibe
    jobadder jobvite jobylon join_com keka lever manatal moka ninehire onlyfy oracle pageup pandape paycom paylocity peopleadmin personio phenom pinpoint recruitee
    recruiterbox rippling smartrecruiters softgarden successfactors talentbrew talentio talentsoft taleo taleo_enterprise teamtailor tesla tiktok uber ukg
    varbi wintalent workable workable_marketplace workday zoho_recruit""".split())     # workable_marketplace: every job open on employers' Workable pages,
#   read live, the same class as the Workable job search (jf/sources/boards/workable_search.py; Opus review 2 of MATCH-TRUST2, item 3)
BOARDS = frozenset("""brightermonday builtin emploitic eu_jobs getonbrd greeting infojobs_es jobbankca jobberman jobsch jobscz jobsuche_de jobtech_se manfred
    mercor mycareersfuture programathor remoteok seek thehub wanted wantedly welcometothejungle wellfound weworkremotely ycombinator""".split())


def read_all(sites, ctx):
    """sites: {platform: [site id, ...]}. Reads every employer site in parallel; one failing never stops the rest. An advert read from an employer's
    own job page is marked employer_page: it is open there now, so job_finder.too_old does not judge it by its first-posted date."""
    tasks = [(p, s) for p, ids in sites.items() for s in ids if p in PLATFORMS]
    unknown = [p for p in sites if p not in PLATFORMS and sites[p]]

    def run(task):
        platform, site = task
        try:
            jobs, listed = PLATFORMS[platform](site, ctx)
            for v in jobs:
                v["found_by"].add(f"Career site: {v['employer'] or site}")
                if platform in EMPLOYER_PAGE_SYSTEMS:
                    v["employer_page"] = True
            return jobs, listed, ""
        except Exception as e:
            return [], 0, f"{site} ({platform}): {short_err(e)}"

    res = Result()
    with ThreadPoolExecutor(8) as pool:
        for jobs, listed, err in pool.map(run, tasks):
            res.jobs.extend(jobs)
            res.read += listed
            if err:
                res.problems.append(err)
    res.problems += [f"unknown platform '{p}' in your employer list" for p in unknown]
    res.note = f"{len(tasks) - len([p for p in res.problems if '(' in p])} of {len(tasks)} employer career sites read"
    return res


def shipped_example():
    """The invented boards of the shipped example list (packs/employers_example.json), as {(platform, id)}: a new profile's employers.json starts as a copy of it
    (D-26), and they are placeholders, not employers the user watches (walk R38-6, jf-res15 R41-2). Here, in sources, so checkup and watchlist both may use it."""
    try:
        example = load_json(paths.program_dir() / "packs" / "employers_example.json", {}).get("career_sites") or {}
    except Exception as e:       # noqa: BLE001
        errlog.warn("__init__.shipped_example", e, "The program carried on with a default.")
        return set()
    return {(p, str(i)) for p, ids in example.items() for i in ids or []}
