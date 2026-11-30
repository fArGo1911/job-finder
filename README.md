# Job Finder

**A private job search that runs on your own Windows PC. It finds the jobs, tells you why each one fits, helps you build the CV and letter, and keeps track after you apply. You decide, and you do the sending.**

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
  <img alt="Job Finder: works worldwide, strong in the United States, Canada, the UK, Germany and more" src="docs/images/hero-light.png" width="880">
</picture>
</p>

Job Finder reads your CV, searches free job sources (and paid ones if you choose), and judges every vacancy against what you
are looking for. One dashboard in your browser, on this PC only, takes you from the first search to the follow-up.

- **For people looking for work** who want a tool they own: no account, no subscription, no data sold.
- **Local first.** Your CV, history and settings are files on your PC. Nothing leaves it without your yes.
- **It never applies for you.** It does not log in to LinkedIn as you, send your CV or contact anyone.

> The pictures show an invented person, invented employers and invented jobs.

## Quick start

> **Coming:** the Windows installer is being tested on a clean PC, so there is nothing to download yet. These are the three steps once it is out. Details are under [Install](#install-coming-soon).

1. **Download** the installer from **Releases** on this page.
2. **Run it.** It sets up everything Job Finder needs and opens it in your browser.
3. **Add your CV** and say where and what you want to work with, then press search for your first free search.

## Features

Everything below works in the program today. What is still being built is listed under [Coming](#coming-and-in-progress), and nothing there is promised until it is finished.

| Group | What you can do |
| --- | --- |
| **Find** | Search free job sources in many countries. Add paid searches when you want them. Add a job by pasting its link or text. Check that a saved job is still open. Run free searches at times you choose. |
| **Your CV** | Build a CV for each job from your own words. Every line shows where it came from. Keep several CVs and choose one per job. Get a Word file and a PDF. |
| **Decide** | A score and a plain reason for every job. Save it, put it aside or reject it with a reason, and take it back with Undo. |
| **Apply** | A check of your CV against the advert. Check before sending. A cover letter built from your own sentences. Record that you applied. |
| **Inbox** | Read job e-mails in Gmail (read-only). Turn LinkedIn alert e-mails and saved pages into job cards. |
| **Follow up** | Stages, interview dates, reminders, and Undo on most actions. |
| **Your choice of AI** | Everything works without AI. Use an AI on your own PC, your own Claude or OpenAI key, or the Claude or ChatGPT app you already have. |
| **Privacy** | A list of what left your PC. A switch to never send your CV. Keys in Windows. Backups. Delete all my data. |
| **For developers** | Connect an Apify Actor or write a plugin, and Job Finder shows its adverts next to the built-in ones. |

### Highlights

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/feature-01-scores-dark.png">
  <img alt="Every job gets a score and a plain reason" src="docs/images/feature-01-scores-light.png" width="880">
</picture>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/feature-02-cv-dark.png">
  <img alt="A CV for each job, every line with its source" src="docs/images/feature-02-cv-light.png" width="880">
</picture>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/feature-03-followup-dark.png">
  <img alt="Follow up after you apply" src="docs/images/feature-03-followup-light.png" width="880">
</picture>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/feature-04-sources-dark.png">
  <img alt="Works worldwide: LinkedIn, Indeed and Glassdoor, plus national services" src="docs/images/feature-04-sources-light.png" width="880">
</picture>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/feature-05-ai-dark.png">
  <img alt="Your choice of AI: on your PC, Claude or OpenAI" src="docs/images/feature-05-ai-light.png" width="880">
</picture>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/feature-06-private-dark.png">
  <img alt="Private: local first, nothing sent without your yes" src="docs/images/feature-06-private-light.png" width="880">
</picture>
</p>


## Install (coming soon)

> **Coming: the Windows installer is being tested on a clean PC.** There is nothing to download yet. This page will link to it as soon as it is ready.

**What you need:** Windows 10 or 11, 64-bit, and an internet connection. There is no Mac or Linux version yet.

**How it will work** (the steps below are planned; the installer is in progress):

1. Download the installer from **Releases** on this page.
2. Run it. A welcome screen says what will be downloaded and where it goes (just for you, for everyone on the PC, or another folder). Nothing is downloaded until you agree.
3. It sets up what Job Finder needs, adds a **Job Finder** shortcut to your desktop and Start menu, and opens Job Finder in your browser.

**First run:** a setup wizard opens in your browser. Add your CV, say where you want to work and which roles, then press the search button for your first free search. You can skip any step and redo it later in Settings.

**Update:** download the new installer and run it over the old one. Your data stays where it is.

**Uninstall:** in Job Finder open Settings > Your data and press Delete all my data if you want your files and keys removed, then remove the program with the uninstall file in the program folder. Python stays on your PC.

## Countries supported

**Strong in the United States, Canada, the UK, Germany and 13 more countries**: 17 countries rated Strong, 13 Good and 43 Thin.

**Works worldwide.** LinkedIn, Indeed and Glassdoor are international boards that work in most countries; national job boards add depth where we have them. One set of numbers per board:

| Board | Job Finder: paid searches you switch on |
|---|---|
| LinkedIn | Every country |
| Indeed | 30 countries (beta) |
| Glassdoor | 16 countries (beta) |

- **Job Finder** runs its paid searches through your own Apify account (paid, your choice), and adds its free national sources below.

How the rating works (only what runs in Job Finder today counts):
- **Strong:** LinkedIn, Indeed and Glassdoor all run there, through Job Finder's paid searches you switch on; or it is one of Job Finder's home markets (Sweden, the UK, Germany), where its own national sources are built and tested.
- **Good:** LinkedIn and Indeed run there, through Job Finder's paid searches you switch on.
- **Thin:** LinkedIn only, plus the country's national sources where it has them.
- National services add depth on top of any tier. Indeed and Glassdoor through Job Finder carry a small **beta** tag: they work, and are still being tested.
- **Landing now:** finished and in the last checks before it reaches Job Finder.
- **Coming:** on Job Finder's build plan, not built or not switched on yet. Tiers count only what runs today; landing items are shown with their tag and raise a tier only once they have landed.

No service has every job in a country, and Job Finder does not claim to.

**Job Finder also reads these sources, which are not bound to one country** (from its source list; the per-country tables below add national sources):

| Job Finder, not bound to one country | Sources |
|---|---|
| **Worldwide job boards** | <sub>LinkedIn search through Apify (every country; paid, your Apify account); Workable job search (every country); SmartRecruiters job search (every country); Arbeitnow (aggregator) (2 countries); EURES, the EU job portal (European Labour Authority) (31 countries); Official job feeds of a country's authorities (Germany's Bundesagentur, landing now; more countries coming); Adzuna (2 countries, 19 countries in all landing now; free key); Jooble (every country; free key); JobSpy: Indeed and LinkedIn (every country, landing now); Indeed search through Apify (30 countries; paid, your Apify account; beta); Glassdoor search through Apify (16 countries; paid, your Apify account; beta)</sub> |
| **Employer career sites** | <sub>any employer you add, read through 98 hiring systems and job sites: ADP, Amazon Jobs, Apple Jobs, ApplicantPro, AppliTrack, Ashby, Avature, BambooHR, Beisen, Beisen (older sites), Breezy, BrighterMonday, Built In, ByteDance, CareerPlug, CATS, ClearCompany, Cornerstone, Darwinbox, Dayforce, Eightfold, Emploitic, EU job portal (EURES), Feishu Hire, Gem, Get on Board, Google Careers, Greenhouse, Greeting, Gupy, Hireology, HiringThing, HRMOS, iCIMS, InfoJobs Spain, isolved Hire, JazzHR, JD.com, Jibe, Job Bank Canada, Jobberman, jobs.ch, jobs.cz, Jobsuche (Germany), JobTech (Sweden), Jobvite, Jobylon, JOIN, Keka, Lever, Manatal, Manfred, Mercor, Moka, MyCareersFuture, Ninehire, onlyfy, Oracle Recruiting, PageUp, Pandapé, Paycom, Paylocity, PeopleAdmin, Personio, Phenom, Pinpoint, Programathor, Recruitee, Recruiterbox, Remote OK, Rippling, SAP SuccessFactors, SEEK, JobsDB and JobStreet, SmartRecruiters, Softgarden, TalentBrew, Talentio, Talentsoft, Taleo, Taleo Enterprise, Teamtailor, Tesla Careers, The Hub, TikTok, Uber Careers, UKG, Varbi, Wanted, Wantedly, We Work Remotely, Welcome to the Jungle, Wellfound, WinTalent, Workable, Workable marketplace, Workday, Y Combinator, Zoho Recruit</sub> |
| **Your own lists** | <sub>LinkedIn alerts and imports (every country); Job-board RSS feeds (every country); Recruiters and executive search firms (every country); any Apify Actor you add in Settings (paid, your Apify account)</sub> |

### Americas

| Country | Coverage | <sub>Worldwide boards: Job Finder's paid searches you switch on</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇧🇷 Brazil | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇨🇦 Canada | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>Job Bank Canada · coming</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇲🇽 Mexico | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇺🇸 United States | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇦🇷 Argentina | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇨🇱 Chile | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇨🇴 Colombia | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇨🇷 Costa Rica | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇪🇨 Ecuador | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇵🇦 Panama | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇵🇪 Peru | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇺🇾 Uruguay | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇻🇪 Venezuela | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |

### Europe: the most national depth

| Country | Coverage | <sub>Worldwide boards: Job Finder's paid searches you switch on</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇦🇹 Austria | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES, AMS (jobs.ams.at) · coming</sub> | <sub>Adzuna (free key) · landing now, StepStone · paid, coming, karriere.at · paid, coming</sub> |
| 🇧🇪 Belgium | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES, Le Forem · coming, VDAB · coming, Actiris · coming</sub> | <sub>Adzuna (free key) · landing now, StepStone · paid, coming</sub> |
| 🇫🇷 France | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES, France Travail (free key) · landing now</sub> | <sub>Adzuna (free key) · landing now, HelloWork · paid, coming, APEC · paid, coming</sub> |
| 🇩🇪 Germany | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES, Bundesagentur für Arbeit · landing now, off until you switch it on</sub> | <sub>Arbeitnow, Adzuna (free key), StepStone · paid, coming</sub> |
| 🇮🇹 Italy | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇳🇱 Netherlands | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES, Werk.nl (UWV) · coming</sub> | <sub>Adzuna (free key) · landing now, StepStone · paid, coming, Nationale Vacaturebank · paid, coming</sub> |
| 🇪🇸 Spain | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES, SEPE Empléate · coming</sub> | <sub>Adzuna (free key) · landing now, InfoJobs · paid, coming</sub> |
| 🇸🇪 Sweden | **Strong** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>Arbetsförmedlingen (JobTech), EURES</sub> | <sub>JobTech Links</sub> |
| 🇨🇭 Switzerland | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>EURES</sub> | <sub>Adzuna (free key) · landing now, jobs.ch · paid, coming, jobup.ch · paid, coming</sub> |
| 🇬🇧 United Kingdom | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Arbeitnow, Adzuna (free key), Reed (free key), Totaljobs · paid, coming, CV-Library · paid, coming</sub> |
| 🇩🇰 Denmark | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES, Jobnet (STAR) · coming</sub> | <sub>Jobindex · paid, coming</sub> |
| 🇪🇪 Estonia | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇫🇮 Finland | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES, Työmarkkinatori · coming</sub> | <sub>Duunitori · paid, coming</sub> |
| 🇮🇸 Iceland | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇱🇻 Latvia | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇱🇹 Lithuania | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇳🇴 Norway | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES, NAV Arbeidsplassen (free token) · coming</sub> | <sub>FINN.no · paid, coming</sub> |
| 🇵🇱 Poland | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>Adzuna (free key) · landing now, Pracuj.pl · paid, coming, JustJoin.it · paid, coming, No Fluff Jobs · coming, Bulldogjob · coming</sub> |
| 🇵🇹 Portugal | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>Net-Empregos · paid, coming, Emprego SAPO · paid, coming</sub> |
| 🇧🇬 Bulgaria | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇭🇷 Croatia | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇨🇾 Cyprus | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇨🇿 Czechia | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇬🇷 Greece | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇭🇺 Hungary | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇮🇪 Ireland | **Thin** | <sub>LinkedIn</sub> | <sub>EURES, JobsIreland (Intreo) · coming</sub> | <sub>IrishJobs · paid, coming, Jobs.ie · paid, coming</sub> |
| 🇱🇮 Liechtenstein | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇱🇺 Luxembourg | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇲🇹 Malta | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇷🇴 Romania | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇸🇰 Slovakia | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇸🇮 Slovenia | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇹🇷 Türkiye | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇺🇦 Ukraine | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |

### Asia-Pacific

| Country | Coverage | <sub>Worldwide boards: Job Finder's paid searches you switch on</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇦🇺 Australia | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now, SEEK · coming</sub> |
| 🇮🇳 India | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now, Naukri · coming</sub> |
| 🇸🇬 Singapore | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>MyCareersFuture · coming</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇯🇵 Japan | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇨🇳 China | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇭🇰 Hong Kong | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇮🇩 Indonesia | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇲🇾 Malaysia | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇳🇿 New Zealand | **Thin** | <sub>LinkedIn; Indeed and Glassdoor landing now</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now, SEEK · coming</sub> |
| 🇵🇰 Pakistan | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇵🇭 Philippines | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇰🇷 South Korea | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇹🇼 Taiwan | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇹🇭 Thailand | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇻🇳 Vietnam | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |

### Middle East

| Country | Coverage | <sub>Worldwide boards: Job Finder's paid searches you switch on</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇸🇦 Saudi Arabia | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇦🇪 United Arab Emirates | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇧🇭 Bahrain | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇮🇱 Israel | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇰🇼 Kuwait | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇴🇲 Oman | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇶🇦 Qatar | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |

### Africa

| Country | Coverage | <sub>Worldwide boards: Job Finder's paid searches you switch on</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇿🇦 South Africa | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇪🇬 Egypt | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇲🇦 Morocco | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇳🇬 Nigeria | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |

Every other country: LinkedIn, the sources that work in every country (above), and the employers and recruiters you add yourself.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/countries-next-dark.png">
  <img alt="Countries coming next" src="docs/images/countries-next-light.png" width="880">
</picture>
</p>

## Free and paid searches

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/09-where-it-looks-dark.png">
  <img width="880" alt="Settings: where Job Finder looks, per country, with EURES and the free-key sources" src="docs/screenshots/09-where-it-looks-light.png">
</picture>
</p>

Job Finder has two tiers. Free searches are on from the start. Paid searches stay off until you switch them on.

| Source | Tier | Covers | What you need |
| --- | --- | --- | --- |
| EURES, the European job portal | Free | 31 European countries | Nothing |
| JobTech and JobTech Links | Free | Sweden | Nothing |
| Arbeitnow | Free | Germany and the UK | Nothing |
| Adzuna | Free, with a key | The UK and Germany | A free key from Adzuna |
| Reed | Free, with a key | The UK | A free key from Reed |
| Jooble | Free, with a key | Many countries | A free key from Jooble |
| Employer career pages (Greenhouse, Lever, Workday and many more hiring systems) | Free | Wherever the employer uses one | The employers you add |
| Workable and SmartRecruiters search, RSS feeds | Free | Any country | Nothing |
| LinkedIn alert e-mails and saved pages | Free | Any | Your own e-mails and files; Job Finder never visits LinkedIn as you |
| LinkedIn, Indeed and Glassdoor through Apify | **Paid** | Where those sites are | Your own Apify token |

**Paid searches show the cost before anything is spent.** You set the most one run may cost (from 5 cents to 5 dollars; the default is 50 cents). Nothing is spent until you press Spend on a cost screen. Apify's list prices per 1,000 jobs, checked on 26 November 2026: LinkedIn 0.70 or 2.00 dollars, Indeed 0.10, Glassdoor 0.40. Prices are Apify's and can change.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/10-paid-search-dark.png">
  <img width="880" alt="Settings > Connections: choose your paid searches and the most one click may cost" src="docs/screenshots/10-paid-search-light.png">
</picture>
</p>

### Connect paid search (optional)

Paid search needs your own Apify account. Apify has a free plan, and you pay Apify directly for what you run.

1. In Job Finder open **Settings > Connections**. On the Apify card press **How do I get one?** It points to the Apify console, where you create an account and copy your API token.
2. Paste the token into **Apify API token** and press **Test and save**. Testing is free.
3. Under **Choose your paid searches** tick the sites you want (LinkedIn, Indeed, Glassdoor) and set the most one click may cost.
4. Every paid search shows its cost first. Nothing is spent until you press Spend on the cost screen.

## Your CV

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/03-tailor-cv-dark.png">
  <img width="880" alt="Tailor CV: questions that need no AI, and your own words go into the CV" src="docs/screenshots/03-tailor-cv-light.png">
</picture>
</p>

- **Build a CV for the job.** Answer the questions the advert raises, in your own words, and get a Word CV for that job. Every line shows where it came from, and a line with no source is refused.
- **Check your CV against an advert.** Job Finder lists what the advert asks for that your CV does not clearly say, such as a licence or a language, so you can fix it before you send.
- **Made for jobs.** One place that lists every CV and letter you made, by job.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/04-check-before-sending-dark.png">
  <img width="880" alt="Check the files: the Word CV and the PDF, both checked" src="docs/screenshots/04-check-before-sending-light.png">
</picture>
</p>

- **Check before sending.** CV facts, numbers and job title are checked against your own sources. The PDF is read back the way an applicant system would read it.

## Letters from your own sentences

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/05-letter-dark.png">
  <img alt="Cover letter: where each sentence came from" src="docs/screenshots/05-letter-light.png" width="480">
</picture>
</p>

Each sentence says whether it came from your CV or is a fixed line such as the greeting. Nothing is made up.

## Inbox and Follow up

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/06-follow-up-dark.png">
  <img width="880" alt="Follow up: your applications and their stages" src="docs/screenshots/06-follow-up-light.png">
</picture>
</p>

- **Connect your Gmail, read-only.** Job Finder reads your job mail with an app password. It cannot send, move or delete anything. Replies such as rejections and interview invitations show up as suggestions with a quote, and you confirm them.
- **Follow up.** Each application has a stage, interview dates and reminders. Most changes can be undone.
- **LinkedIn without LinkedIn.** Alert e-mails and pages you saved become job cards, and Job Finder never visits LinkedIn as you.

Statistics and the Health check are being rebuilt, so their pictures are not shown yet.

> **Screenshot coming:** Statistics, and the Health check. They will be added when the new versions land.

## Your choice of AI

Job Finder works fully without AI. You choose how much AI to add, and you always see what will be sent before it goes.

- **On your own PC.** A local AI (through Ollama) can read adverts, ask the CV questions and draft letters. Nothing leaves the PC.
- **Claude, OpenAI or another service.** Add your own key and choose the service. Today the cloud AI is used for three things only: reading an advert for the CV questions, the cover letter, and a short note to one person. The letter and the note ask for your yes each time.
- **The Claude or ChatGPT app you already have.** Copy a request in, paste the answer back. No key is needed.

## Privacy

- **Local.** The dashboard runs at `http://127.0.0.1:8765/`, which only this PC can reach. There is no account.
- **What left your PC** is listed: what, to whom, how big and when. Never the text, and never a key.
- **Never send my CV** is a switch. A guard also refuses any request that holds your CV lines or name.
- **Keys** go into Windows Credential Manager and are never shown again, logged or written to a file.
- **Backups and delete.** Make a dated backup and restore it later. Delete all my data moves your files to a dated folder you can bring back for a while.
- **Adverts are never translated.** An advert is shown in its own language, and judged against the languages you read.

## Coming and in progress

Job Finder is not launched yet. These are on the build plan. **In progress** means some of the code has landed; **Coming** means queued, not built.

| What | Status | What it will do for you |
| --- | --- | --- |
| One-click Windows installer | In progress | Install with a welcome screen and no separate Python step. The steps are built; a clean-PC test is still to repeat. |
| More countries and national services | In progress | Adzuna in 19 countries, France Travail, Norway's NAV, Germany's Bundesagentur für Arbeit, and reading Indeed and LinkedIn from your own PC as an opt-in. |
| Search by job name across languages | In progress | Type a role in your language and search the standard job names of each country. |
| One local store for every advert | In progress | All adverts in one place in one shape, so every feature reads the same data. |
| What the job is actually about | In progress | Adverts cleaned of buzzwords, so the score reads the real job. |
| Only the right sources per country | Coming | Each source tied to the market it serves. |
| Learns from your reasons | Coming | Quick buttons for why you reject a job; the next search improves, per named search. |
| Search with your CV | Coming | Build your search profile from your CV, then a few smart questions. |
| CV editor | Coming | Live preview, and approve or reject each suggested change. |
| Executive search firms | Coming | Executive roles from private search firms, chosen in one picker per market. |
| Find a recruiter | Coming | Find and follow up with a recruiter even if you start with no contacts. |
| More mail understanding | Coming | More kinds of employer messages, each with the line that decided it; suggested application links, interview events and replies, with the local AI. |
| Record the CV you sent | Coming | The exact CV version you sent is saved. |
| Add a source from Settings | Coming | A screen for plugins and Actors, with safety limits. |
| What the local AI can do | Coming | A plain statement of what the AI on your PC can and cannot do, with a fallback. |

## For developers

Job Finder takes job sources from other developers. You can connect your own Apify Actor or write a plugin, and Job Finder checks what it returns before showing it. An Actor you connect goes through the same paid-search route: Job Finder shows its price and your cap first.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/flow-actor-to-job-finder-dark.png">
  <img alt="How an Actor reaches a Job Finder user" src="docs/images/flow-actor-to-job-finder-light.png" width="880">
</picture>
</p>

### Connect your Actor

Any Apify Actor can be added with no code of your own: an entry in Job Finder's Actor settings file gives Job Finder two things, an input template (what to send the Actor) and a field map (which of the Actor's output names are the title, company, place, date and link). Job Finder checks five adverts from a test run before it uses the Actor, and a paid search through it shows its price and your cap first. A settings screen for this is Coming; today it is a settings entry. Actors follow a written contract and a 28-test kit.

**Why connect your Actor:**

- Your Actor's users get a full desktop interface instead of raw data: search, scores with reasons, CV and letters, and follow-up.
- Job Finder users run your Actor from inside the app, so it gets more searches.

**Have a job Actor? Apply to connect it to Job Finder:** **[open the "Connect your Actor" form](https://github.com/fArGo1911/job-finder/issues/new?template=connect-actor.yml)**.

## Licence

Job Finder is free for personal use under the [PolyForm Noncommercial License 1.0.0](LICENSE). You may use it, and change it for your own use, but not for commercial purposes.
