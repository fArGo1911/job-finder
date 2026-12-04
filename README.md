# Job Finder

**A private job search that runs on your own Windows PC. It finds the jobs, tells you why each one fits, helps you build the CV and letter, and keeps track after you apply. You decide, and you do the sending.**

Job Finder reads your CV, searches free job sources (and paid ones if you choose), and shows why a vacancy matches what you
are looking for. One dashboard in your browser, on this PC only, takes you from the first search to the follow-up.

- **For people looking for work** who want a tool they own: no Job Finder account or subscription.
- **Local first.** Your CV, history and settings are files on your PC. Searches send your role and location terms to the sources you use.
- **It never applies for you.** It does not log in to LinkedIn as you, send your CV or contact anyone.

<p align="center">
<img width="880" alt="Job Finder 1.0 in dark mode, with the Decide page and example jobs" src="docs/images/hero-v1-dark.png">
</p>

> The pictures show an invented person, invented employers and invented jobs.

## Quick start

1. Download **JobFinder.zip** from [Releases](https://github.com/fArGo1911/job-finder/releases).
2. In File Explorer, choose **Extract All** and run `Install.bat` from the extracted folder.
3. Open **Job Finder**. In the setup wizard, choose your roles and locations and run your first free search.

See [Install](#install) for the Windows setup prompts and the [first-run guide](README-FIRST-RUN.md) for search and CV export.

## Install

These instructions are for Job Finder 1.0.

1. Use a PC running 64-bit Windows 10 or 11 with an internet connection.
2. **Get the files.** Download **JobFinder.zip** from [Releases](https://github.com/fArGo1911/job-finder/releases). In File Explorer, right-click the ZIP, choose **Extract All**, and open the extracted folder.
3. Double-click `Install.bat`. Choose **Just for me** and follow the prompts. The installer asks before downloading the components it needs.
4. Open **Job Finder** from the desktop or Start menu. You can also run `Open Job Finder.bat` from the installed folder.

If Windows shows SmartScreen, check that you downloaded the release asset before using **More info** and **Run anyway**. If your browser opens its own welcome page, close that tab or choose **Start without your data**. Follow the [first-run guide](README-FIRST-RUN.md) to start your first search and export a CV.

## Find and apply for jobs

| Where | What you can do |
| --- | --- |
| **Decide** | Run a free search using the roles and places you chose, filter the results, open adverts and save jobs. |
| **Apply** | Review saved jobs, prepare a CV and cover letter, check your files and record an application you sent. |
| **Follow up** | Review your application history and update stages, interview dates and follow-ups. |
| **Employers and recruiters (weekly)** | Review the weekly list of employer and recruiter sites. |
| **Settings** (header) | Change what you’re looking for, where the app searches, which sources it uses and how it stores your data. |

## Features

| Group | What you can do |
| --- | --- |
| **Find** | Search free job sources in many countries. Add paid searches when you want them. Add a job by pasting its link or text. Check that a saved job is still open. Run free searches at times you choose. |
| **Your CV** | Build a CV for each job from your own words. Every line shows where it came from. Keep several CVs and choose one per job. Get a Word file and a PDF. |
| **Decide** | See the match score and the reasons where a score is available. Save it, put it aside or reject it with a reason, and take it back with Undo. |
| **Apply** | A check of your CV against the advert. Check before sending. A cover letter built from your own sentences. Record that you applied. |
| **Inbox** | Read job e-mails in Gmail (read-only). Turn LinkedIn alert e-mails and saved pages into job cards. |
| **Follow up** | Stages, interview dates, reminders, and Undo on most actions. |
| **Your choice of AI** | Search and track applications without AI. Use an AI on your own PC, your own Claude or OpenAI key, or the Claude or ChatGPT app you already have. |
| **Privacy** | A list of what left your PC. A switch to never send your CV. Keys in Windows. Backups. Delete all my data. |
| **For developers** | See the connector contract, supported Actor configuration and the plugin development guide. |

### Highlights

<p align="center">
<img alt="Job Finder shows match scores and reasons" src="docs/screenshots/02-score-reasons-dark.png" width="880">
</p>

<p align="center">
<img alt="A CV for each job, every line with its source" src="docs/images/feature-02-cv-dark.png" width="880">
</p>

<p align="center">
<img alt="Follow up after you apply" src="docs/images/feature-03-followup-dark.png" width="880">
</p>

## Free and paid searches

Free searches are on from the start. Paid searches stay off until you switch them on. Availability varies by location and by source. In **Settings > Search sources**, **Where Job Finder looks** lists the sources for the places in your profile.

| Source | Tier | Covers | What you need |
| --- | --- | --- | --- |
| EURES, the European job portal | Free | Participating European markets | Nothing |
| JobTech and JobTech Links | Free | Sweden | Nothing |
| Arbeitnow | Free | Germany and the UK | Nothing |
| Adzuna | Free, with a key | The UK and Germany | A free key from Adzuna |
| Reed | Free, with a key | The UK | A free key from Reed |
| Jooble | Free, with a key | Many countries | A free key from Jooble |
| Employer career pages (including Greenhouse, Lever and Workday) | Free | Supported employer careers pages | The employers you add |
| Workable and SmartRecruiters search, RSS feeds | Free | Varies by source | Nothing |
| LinkedIn alert e-mails and saved pages | Free | From your imports | Your own e-mails and files |
| Indeed and Glassdoor through Apify | **Paid** | Varies by board and Actor | Your own Apify token |

### Connect paid search (optional)

Paid LinkedIn search is unavailable in this test build. Built-in search is available without an Apify account, and LinkedIn job imports are still available.

1. To set up optional Indeed or Glassdoor searches, open **Settings > Search sources**. On the **Apify (paid searches)** card, enter your **Apify API key** and choose **Test and save**.
2. Under **Choose your paid searches**, accept the paid-search terms, choose the boards and set your spending limit.
3. Use the search menu to choose a paid board and review the cost and cap before approving. Apify bills your account for approved paid runs.

## Your CV

<p align="center">
<img width="880" alt="Tailor CV: questions that need no AI, and your own words go into the CV" src="docs/screenshots/03-tailor-cv-dark.png">
</p>

- **Build a CV for the job.** Answer the questions the advert raises, in your own words, and get a Word CV for that job. Every line shows where it came from, and suggested lines without support are flagged.
- **Check your CV against an advert.** Job Finder lists what the advert asks for that your CV does not clearly say, such as a licence or a language, so you can fix it before you send.
- **Made for jobs.** One place that lists every CV and letter you made, by job.

<p align="center">
<img width="880" alt="Check the files: the Word CV and the PDF, both checked" src="docs/screenshots/04-check-before-sending-dark.png">
</p>

- **Check before sending.** CV facts, numbers and job title are checked against your own sources. In **Check the files**, download the selected CV as a Word document or make and download a searchable PDF. The selected-CV PDF exports without Microsoft Word or LibreOffice installed. Job Finder lets you check the text extracted from the PDF.

## Letters from your own sentences

<p align="center">
<img alt="Cover letter: where each sentence came from" src="docs/screenshots/05-letter-dark.png" width="480">
</p>

Each sentence says whether it came from your CV or is a fixed line such as the greeting. Review the draft before sending it.

## Inbox and Follow up

<p align="center">
<img width="880" alt="Follow up: your applications and their stages" src="docs/screenshots/06-follow-up-dark.png">
</p>

- **Connect your Gmail, read-only.** Job Finder reads your job mail with an app password. It cannot send, move or delete anything. Replies such as rejections and interview invitations show up as suggestions with a quote, and you confirm them.
- **Follow up.** Each application has a stage, interview dates and reminders. Most changes can be undone.
- **LinkedIn alerts and saved pages.** Alert e-mails and pages you saved become job cards, and Job Finder never visits LinkedIn as you.

## Your choice of AI

<p align="center">
<img alt="Your choice of AI: on your PC, Claude or OpenAI" src="docs/images/feature-05-ai-dark.png" width="880">
</p>

Job search and tracking work without AI. You choose whether to enable AI in **Settings > Connections**.

- **On your own PC.** A local AI (through Ollama) can read adverts, ask the CV questions and draft letters. The model runs on your PC.
- **Claude, OpenAI or another service.** Add your own key and choose the service. Job Finder shows what the task will send and lets you choose how it handles your CV.
- **The Claude or ChatGPT app you already have.** Copy a request in, paste the answer back. No key is needed.

## Privacy

- **Local.** The app opens on a local address and keeps your CV, jobs and settings on this PC. Searches send role and location terms to the selected sources.
- **What left your PC** is listed: what, to whom, how big and when. Never the text, and never a key.
- Choose **Never send my CV** for a cloud provider to allow advert-only requests. Choose **Ask me every time** to approve tasks that use your CV or your answers.
- **Keys** go into Windows Credential Manager and are never shown again, logged or written to a file.
- **Backups and delete.** Use **Settings > Your data** to make a backup, restore a backup, or choose **Download my data**. **Delete all my data** offers a recoverable deletion or confirmed permanent deletion.
- **Advert language.** The app shows the advert in its original language.

## Coming and in progress

| What | Status |
| --- | --- |
| Add a source from Settings | The connector format and developer checks exist. A Settings screen for adding an Actor by ID and running its sample check is future work. |
| Search with source plugins | The plugin runner exists. Using plugins in the regular search is future work. |

## For developers

Job Finder has a connector contract for Apify Actors and source plugins. See the [connector standard](docs/CONNECTOR-STANDARD.md) for the input and result formats and the [plugin developer guide](docs/PLUGIN-DEVELOPER-GUIDE.md) for current integration limits.

### Connect your Actor

Contributors can propose an Actor that follows the connector standard. For compatible Actors with different field names, the Actor configuration supports an input template and field map in `packs/apify_actors.json`. The developer test checks up to five adverts. A paid search using a supported Actor shows its estimated cost and spending limit before asking for approval.

If you have a job Actor, open an issue with its listing, input fields and an example result that contains no personal data. [Connect your Actor](https://github.com/fArGo1911/job-finder/issues/new?template=connect-actor.yml)

## Remove Job Finder

1. Choose **Quit** in the Job Finder menu.
2. Run `Remove Job Finder.bat` from the installed folder to remove the private environment and shortcuts. You can then remove the program folder. Your local profile and Python installation stay on your PC.

If you also want to remove profile data, use **Settings > Your data > Delete all my data** from inside the app before you uninstall it.

## Help

Open **Health check** from the Job Finder menu to see the last search and reported problems. The [first-run guide](README-FIRST-RUN.md) walks through the first free search, paid-search setup and CV export.

## Licence

The public Job Finder source is distributed under the [PolyForm Noncommercial License 1.0.0](LICENSE).
