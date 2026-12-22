# For developers

## Connect your Actor

Do you have an Apify Actor that finds jobs? [Ask to have it included in Job Finder](https://github.com/fArGo1911/job-finder/issues/new?template=connect-actor.yml). The form is public, so leave out private details.

## Add a job site

Job Finder can load a job site from one Python file in the `plugins/` folder of your profile. The file needs:

- **`NAME`.** What the site is called.
- **`MARKETS`.** The country codes it covers.
- **`search(query, location, country, posted_within_days, max_items)`.** Returns a list of adverts.

Only switch on code you trust. If the file changes, Job Finder asks you to approve it again.

## Use the search from code

The search runs through the Apify API, with the same input as its form. See [The search on Apify](job-finder-search.md).

## Licence

Job Finder is under the [PolyForm Noncommercial License 1.0.0](../LICENSE).

[Back to the main page](../README.md)
