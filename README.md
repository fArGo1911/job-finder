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

## Install

Job Finder is a real program on your own PC, not a website.

> **Releases: coming soon.** The Windows installer is being finished and tested on a clean PC, so there is nothing to download yet. This page will link to it as soon as it is ready.

What to expect when it is ready: Windows 10 or 11, 64-bit; a guided install with a welcome screen that says what will be downloaded; a Job Finder shortcut on your desktop and in the Start menu; and a setup wizard in your browser that takes you from your CV to a first free search. You can skip any wizard step and redo it later in Settings. There is no Mac or Linux version yet.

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

## Countries supported

Job Finder works for people in the Americas and in Europe, and it is strongest in Europe. Job sources are national, so no source covers every job in the world, and Job Finder says plainly which route covers which country.

| Region | How you search | Tier |
| --- | --- | --- |
| **The Americas**: the United States, Canada and other countries | **LinkedIn and Indeed** (and Glassdoor) through paid, opt-in searches with your own Apify token. Jooble with a free key. Employer career pages and the links, pages and employers you add yourself. There is no free national job service for the Americas in Job Finder yet. | Broad |
| **Europe**: national services plus Europe-wide ones | Sweden and the United Kingdom have their own free sources built in and tested. Germany, the Nordic countries and other European countries are covered by the Europe-wide job portal EURES (31 countries) and employer career pages, with Germany also on Arbeitnow, Adzuna (free key) and an official feed. LinkedIn and Indeed can be added in the same opt-in way. | Full for Sweden and the UK; Broad elsewhere, and moving up |
| **Everywhere else** | LinkedIn and Indeed where they run, Jooble with a free key, and what you add yourself. | Do it yourself |

A country moves up a tier only when its sources are built, tested and walked. The services behind each place, smaller print:

| Place | Free services | Paid, if you opt in |
| --- | --- | --- |
| United States, Canada, other Americas | Jooble (free key), employer career pages | LinkedIn, Indeed, Glassdoor |
| Sweden | JobTech, JobTech Links, EURES | LinkedIn, Indeed, Glassdoor |
| United Kingdom | Adzuna (free key), Reed (free key), Arbeitnow | LinkedIn, Indeed, Glassdoor |
| Germany | Arbeitnow, Adzuna (free key), EURES, an official feed | LinkedIn, Indeed, Glassdoor |
| Other European countries (EURES covers 31) | EURES | LinkedIn, Indeed, Glassdoor |
| Everywhere else | Jooble (free key), sources that work in any country | LinkedIn, Indeed, Glassdoor |

LinkedIn, Indeed and Glassdoor searches are paid and off until you switch them on. The Settings page lists exactly what is searched for each of your places. Check it before you rely on a search.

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
| Workable and SmartRecruiters search, RSS feeds, official feeds | Free | Any country (official feeds: Germany so far) | Nothing |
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
- **More countries for Adzuna.** Today it covers the UK and Germany.
- **The author's own Apify Actor** as the preferred paid source.
- **New pictures** of Decide, Statistics and Health after their rebuilds.

## For developers

Job Finder takes job sources from other developers. You can connect your own Apify Actor or write a plugin, and Job Finder checks what it returns before showing it. An Actor you connect goes through the same paid-search route: Job Finder shows its price and your cap first. The developer guide and the connector standard will be published with the first release.

## Licence

Job Finder is free for personal use under the [PolyForm Noncommercial License 1.0.0](LICENSE). You may use it, and change it for your own use, but not for commercial purposes.
