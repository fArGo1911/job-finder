# Job Finder Search

Job Finder Search looks for jobs on LinkedIn, Indeed and Glassdoor, plus Europe's EURES and Sweden's JobTech (Arbetsförmedlingen), and gives you one clean list. A job found on two boards comes back once. You can use it on its own page in the Apify Store, or from inside the free Job Finder app, which scores every job against your CV.

**Coverage in one line:** LinkedIn in every country, Indeed in 62, Glassdoor in 20, EURES across 31 European countries, JobTech for Sweden.

## What it does

- You give one or more roles or keywords, a town or city, and its country.
- It searches the boards you pick in that country and leaves out a board that does not cover it (the summary says so).
- It removes duplicates across boards and keeps the full advert text when the board gives it.
- A summary shows how each board did: how many jobs it found, how many were duplicates, and whether it finished.

## Where it looks

The lists below come straight from the search's own code, so this page, the Apify Store page and the Job Finder app always say the same.

| Board | Countries |
|---|---|
| LinkedIn | Every country (250 countries and territories) |
| Indeed | 62 countries |
| Glassdoor | 20 countries |
| EURES | 31 European countries |
| JobTech (Arbetsförmedlingen) | Sweden |

**LinkedIn** searches every country: give a town or city and its country.

**Indeed (62 countries):** Argentina, Australia, Austria, Bahrain, Belgium, Brazil, Canada, Chile, China, Colombia, Costa Rica, Czechia, Denmark, Ecuador, Egypt, Finland, France, Germany, Greece, Hong Kong, Hungary, India, Indonesia, Ireland, Israel, Italy, Japan, Kuwait, Luxembourg, Malaysia, Mexico, Morocco, Netherlands, New Zealand, Nigeria, Norway, Oman, Pakistan, Panama, Peru, Philippines, Poland, Portugal, Qatar, Romania, Saudi Arabia, Singapore, South Africa, South Korea, Spain, Sweden, Switzerland, Taiwan, Thailand, Türkiye, Ukraine, United Arab Emirates, United Kingdom, United States, Uruguay, Venezuela, Vietnam.

**Glassdoor (20 countries):** Argentina, Australia, Austria, Belgium, Brazil, Canada, France, Germany, Hong Kong, India, Ireland, Italy, Mexico, Netherlands, New Zealand, Singapore, Spain, Switzerland, United Kingdom, United States.

**EURES (31 European countries):** Austria, Belgium, Bulgaria, Croatia, Cyprus, Czechia, Denmark, Estonia, Finland, France, Germany, Greece, Hungary, Iceland, Ireland, Italy, Latvia, Liechtenstein, Lithuania, Luxembourg, Malta, Netherlands, Norway, Poland, Portugal, Romania, Slovakia, Slovenia, Spain, Sweden, Switzerland.

**JobTech (Arbetsförmedlingen):** Sweden.

A board that does not cover a country you pick leaves it out and says so in the summary.

## What you get for each job

Every job has a title and a link to the advert. These are included when the board gives them:

- employer, employer page and logo
- country, place, town and region, and whether the job is remote
- the full advert text
- date posted and closing date
- type of work (full time, part time, contract, temporary, internship) and whether it is permanent or fixed term
- salary (lowest, highest, currency and period, or the board's own words). Salary is never guessed.
- apply link
- level (for example "Mid-Senior level" on LinkedIn), the employer's Glassdoor rating, and how many have applied
- the other boards the same job was found on, and the keyword that found it

No personal data about people is copied: recruiter names, e-mails and phone numbers are always left out.

## Price

You pay per job delivered, never for duplicates, with Apify's platform costs included. The price is on the **Pricing** tab of the Store page. Set a maximum charge before you start. In the Job Finder app, the cost is shown and the app waits for your OK before each paid search.

## Links

- [Job Finder Search in the Apify Store](https://apify.com/fargo/job-finder-search)
- [Get the free Job Finder app](https://github.com/fArGo1911/job-finder/releases/latest)
- [Where Job Finder looks, free and paid, country by country](COUNTRIES.md)
