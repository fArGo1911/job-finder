# Job Finder

**A private job search that runs on your own Windows PC. It finds the jobs, tells you why each one fits, helps you build the CV and letter, and keeps track after you apply. You decide, and you do the sending.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/02-score-reasons-dark.png">
  <img alt="A job card in Job Finder: a score, why it fits, and what to check before applying" src="docs/screenshots/02-score-reasons-light.png">
</picture>

Job Finder reads your CV, searches free job sources (and paid ones if you choose), and judges every vacancy against what you
are looking for. One dashboard in your browser, on this PC only, takes you from the first search to the follow-up.

- **For people looking for work** who want a tool they own: no account, no subscription, no data sold.
- **Local first.** Your CV, history and settings are files on your PC. Nothing leaves it without your yes.
- **It never applies for you.** It does not log in to LinkedIn as you, send your CV or contact anyone.

> The pictures show an invented person, invented employers and invented jobs.

## Features

Everything below works in the program today. What is still being built is listed under [Coming](#coming), and nothing there is promised until it is finished.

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

## Install (coming soon)

Job Finder is a real program on your own PC, not a website.

> **Releases: coming soon.** The Windows installer is being finished and tested on a clean PC, so there is nothing to download yet. This page will link to it as soon as it is ready.

What to expect when it is ready: Windows 10 or 11, 64-bit; a guided install with a welcome screen that says what will be downloaded; a Job Finder shortcut on your desktop and in the Start menu; and a setup wizard in your browser that takes you from your CV to a first free search. You can skip any wizard step and redo it later in Settings. There is no Mac or Linux version yet.

## Countries supported

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/countries-supported-dark.png">
  <img alt="Countries supported: strong in the United States, Canada, the UK, Germany and 13 more countries" src="docs/screenshots/countries-supported-light.png">
</picture>

**Strong in the United States, Canada, the UK, Germany and 13 more countries**: 17 countries rated Strong, 19 Good and 10 Thin.

**Works worldwide.** LinkedIn, Indeed and Glassdoor are international boards that work in most countries; national job boards add depth where we have them.

- LinkedIn in every country, Indeed in 30 countries and Glassdoor in 16, through your own Apify account (paid, your choice), plus its free national sources below.

How the rating works (only what runs today counts):
- **Strong:** LinkedIn, Indeed and Glassdoor all run there, through Job Finder's paid searches you switch on; or it is one of Job Finder's home markets (Sweden, the UK, Germany), where its own national sources are built and tested.
- **Good:** LinkedIn and Indeed run there, through Job Finder's paid searches you switch on.
- **Thin:** LinkedIn only, plus the country's national sources where it has them.
- National services add depth on top of any tier. Indeed and Glassdoor through Job Finder carry a small **beta** tag: they work, and are still being tested.
- **Landing now:** finished and in the last checks before it reaches Job Finder.
- **Coming:** on Job Finder's build plan, not built or not switched on yet. Tiers count only what runs today or is landing now.

No service has every job in a country, and Job Finder does not claim to.

**In every country**, Job Finder also reads: employer career sites in **98 hiring systems** (Workday, SmartRecruiters, Teamtailor, Workable, Ashby, Eightfold, SuccessFactors, Jobylon, Greenhouse, Lever and more) for the employers you add; Workable and SmartRecruiters job search; Jooble (free key); job-board RSS feeds; recruiters and executive search firms; LinkedIn alert e-mails and saved pages. Paid, through your own Apify account and only when you choose: LinkedIn in every country, Indeed in 30 countries, Glassdoor in 16, and any Apify Actor you add in Settings. Coming, paid: readers for more hiring systems, and the full text of promising LinkedIn alerts.

**JobSpy** (opt-in, landing now) adds Indeed in the countries it knows and LinkedIn lightly, one page per run.

### Worldwide

| Country | Coverage | <sub>Worldwide boards (paid, opt-in)</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🌍 Most countries | **International boards** | <sub>LinkedIn in every country, Indeed in 30, Glassdoor in 16</sub> | <sub>–</sub> | <sub>Jooble (free key), Workable and SmartRecruiters search</sub> |

### Americas

| Country | Coverage | <sub>Worldwide boards (paid, opt-in)</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇧🇷 Brazil | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇨🇦 Canada | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>Job Bank Canada · coming</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇲🇽 Mexico | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇺🇸 United States | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇦🇷 Argentina | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |

### Europe: the most national depth

| Country | Coverage | <sub>Worldwide boards (paid, opt-in)</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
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
| 🇨🇿 Czechia | **Good** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇩🇰 Denmark | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES, Jobnet (STAR) · coming</sub> | <sub>Jobindex · paid, coming</sub> |
| 🇪🇪 Estonia | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇫🇮 Finland | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES, Työmarkkinatori · coming</sub> | <sub>Duunitori · paid, coming</sub> |
| 🇬🇷 Greece | **Good** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇭🇺 Hungary | **Good** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇮🇸 Iceland | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇮🇪 Ireland | **Good** | <sub>LinkedIn</sub> | <sub>EURES, JobsIreland (Intreo) · coming</sub> | <sub>IrishJobs · paid, coming, Jobs.ie · paid, coming</sub> |
| 🇱🇻 Latvia | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇱🇹 Lithuania | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇱🇺 Luxembourg | **Good** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇳🇴 Norway | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES, NAV Arbeidsplassen (free token) · coming</sub> | <sub>FINN.no · paid, coming</sub> |
| 🇵🇱 Poland | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>Adzuna (free key) · landing now, Pracuj.pl · paid, coming, JustJoin.it · paid, coming, No Fluff Jobs · coming, Bulldogjob · coming</sub> |
| 🇵🇹 Portugal | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>EURES</sub> | <sub>Net-Empregos · paid, coming, Emprego SAPO · paid, coming</sub> |
| 🇷🇴 Romania | **Good** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇧🇬 Bulgaria | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇭🇷 Croatia | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇨🇾 Cyprus | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇱🇮 Liechtenstein | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇲🇹 Malta | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇸🇰 Slovakia | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |
| 🇸🇮 Slovenia | **Thin** | <sub>LinkedIn</sub> | <sub>EURES</sub> | <sub>–</sub> |

### Asia-Pacific

| Country | Coverage | <sub>Worldwide boards (paid, opt-in)</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇦🇺 Australia | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now, SEEK · coming</sub> |
| 🇮🇳 India | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now, Naukri · coming</sub> |
| 🇸🇬 Singapore | **Strong** | <sub>LinkedIn, Indeed (beta), Glassdoor (beta)</sub> | <sub>MyCareersFuture · coming</sub> | <sub>Adzuna (free key) · landing now</sub> |
| 🇯🇵 Japan | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇭🇰 Hong Kong | **Thin** | <sub>LinkedIn</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇳🇿 New Zealand | **Thin** | <sub>LinkedIn; Indeed and Glassdoor landing now</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now, SEEK · coming</sub> |

### Middle East

| Country | Coverage | <sub>Worldwide boards (paid, opt-in)</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇸🇦 Saudi Arabia | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>–</sub> |
| 🇦🇪 United Arab Emirates | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>–</sub> |

### Africa

| Country | Coverage | <sub>Worldwide boards (paid, opt-in)</sub> | <sub>Job Finder: national and official</sub> | <sub>Job Finder: job boards</sub> |
|---|---|---|---|---|
| 🇿🇦 South Africa | **Good** | <sub>LinkedIn, Indeed (beta)</sub> | <sub>–</sub> | <sub>Adzuna (free key) · landing now</sub> |

Every other country: the sources that work in every country (above), and the employers and recruiters you add yourself.

## Free and paid searches

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/09-where-it-looks-dark.png">
  <img alt="Settings: where Job Finder looks, per country, with EURES and the free-key sources" src="docs/screenshots/09-where-it-looks-light.png">
</picture>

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

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/10-paid-search-dark.png">
  <img alt="Settings > Connections: choose your paid searches and the most one click may cost" src="docs/screenshots/10-paid-search-light.png">
</picture>

### Connect paid search (optional)

Paid search needs your own Apify account. Apify has a free plan, and you pay Apify directly for what you run.

1. In Job Finder open **Settings > Connections**. On the Apify card press **How do I get one?** It points to the Apify console, where you create an account and copy your API token.
2. Paste the token into **Apify API token** and press **Test and save**. Testing is free.
3. Under **Choose your paid searches** tick the sites you want (LinkedIn, Indeed, Glassdoor) and set the most one click may cost.
4. Every paid search shows its cost first. Nothing is spent until you press Spend on the cost screen.

## Your CV

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/03-tailor-cv-dark.png">
  <img alt="Tailor CV: questions that need no AI, and your own words go into the CV" src="docs/screenshots/03-tailor-cv-light.png">
</picture>

- **Build a CV for the job.** Answer the questions the advert raises, in your own words, and get a Word CV for that job. Every line shows where it came from, and a line with no source is refused.
- **Check your CV against an advert.** Job Finder lists what the advert asks for that your CV does not clearly say, such as a licence or a language, so you can fix it before you send.
- **Made for jobs.** One place that lists every CV and letter you made, by job.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/04-check-before-sending-dark.png">
  <img alt="Check the files: the Word CV and the PDF, both checked" src="docs/screenshots/04-check-before-sending-light.png">
</picture>

- **Check before sending.** CV facts, numbers and job title are checked against your own sources. The PDF is read back the way an applicant system would read it.

## Letters from your own sentences

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/05-letter-dark.png">
  <img alt="Cover letter: where each sentence came from" src="docs/screenshots/05-letter-light.png" width="480">
</picture>

Each sentence says whether it came from your CV or is a fixed line such as the greeting. Nothing is made up.

## Inbox and Follow up

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/06-follow-up-dark.png">
  <img alt="Follow up: your applications and their stages" src="docs/screenshots/06-follow-up-light.png">
</picture>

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

## Coming

These are not in the program today.

- **One-click install, set up for you.** The installer is partly done. It still asks you to go through steps, and a clean-machine test is still to repeat.
- **Learns from your reasons.** Quick buttons for why you reject a job, so the next search improves. Today a rejected word is remembered and left out.
- **Search with your CV in one step.** Job Finder would read your CV and search with the kinds of job it finds there. Today your CV suggests roles and level in the setup.
- **An editor for your CV** with a live preview and approval of each change.
- **A screen for connecting your own Apify Actor.** Today it is done with an entry in the settings file (see below).
- **Landing now** (finished, in the last checks): Adzuna in 19 countries, the German Federal Employment Agency, France Travail, Norway's NAV, and reading Indeed and LinkedIn from your own PC as an opt-in.
- **More national services**, such as Job Bank Canada and services in the Netherlands, Belgium, Austria, Denmark, Finland and Spain.
- **The author's own Apify Actor** as the preferred paid source.
- **New pictures** of Decide, Statistics and Health after their rebuilds.

## For developers

Job Finder takes job sources from other developers. You can connect your own Apify Actor or write a plugin, and Job Finder checks what it returns before showing it. An Actor you connect goes through the same paid-search route: Job Finder shows its price and your cap first. The developer guide and the connector standard will be published with the first release.

### Connect your Actor

Any Apify Actor can be added with no code of your own: an entry in Job Finder's Actor settings file gives Job Finder two things, an input template (what to send the Actor) and a field map (which of the Actor's output names are the title, company, place, date and link). Job Finder then checks five adverts from a test run before it uses the Actor, and a paid search through it shows its price and your cap first, like the built-in ones. A settings screen for this is Coming; today it is a settings entry.

Details on how Actors and developers work with Job Finder, including a possible partnership, are available on request.

## Licence

Job Finder is free for personal use under the [PolyForm Noncommercial License 1.0.0](LICENSE). You may use it, and change it for your own use, but not for commercial purposes.
