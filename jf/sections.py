"""Every section Job Finder draws must give you something to DO (the owner, 18 Nov 2026: "every function needs an action ... I want
to avoid dumping grounds").

This is the register: each heading the page draws, with the action it offers in plain words. tests/test_sections_act.py
finds the headings in the page code and fails when one is missing here, so a new section cannot be added without saying
what you can do with it. Nothing is checked by looking at the screen; what the test cannot see is whether the action
works - the section's own tests do that.

SECTIONS: heading (start of it) -> the action(s) it offers.
LABEL_ONLY: headings that are labels for text you read and edit yourself, not a display of numbers (each says why).
DEBT: sections that still only show information, with the step that will fix each. It is EMPTY since step 5 (18 Nov 2026) and
the test keeps it from growing: a new display-only section is not allowed; give it an action, or say why it is a label."""

SECTIONS = {
    "Add a job": "paste a link or text to add a job",
    "Add a search": "type the words of a new search and Add it; Make them again from my profile (HEALTH step 12)",
    "Outside your search area": "Change the rule (places) for adverts left out by place (HEALTH step 11)",
    "Why you didn't see these": "per reason Show them and Change the rule (leave-out words, places) (HEALTH step 11)",
    "Teach Job Finder": "judge each advert with one press (Suitable, a reject reason or Skip), Undo, Stop for now (SEARCH-QUALITY-01 labelling round)",
    "Advanced": "Delete all my data (asks first; Keep my data is the default)",
    "Data from an earlier Job Finder": "Save what only your browser knows; Undo upgrade for a few days",
    "Delete all your data?": "Delete all my data or Keep my data",
    "Advanced: how a title is judged": "edit the word lists, preview and save",
    "All problems in this search": "Copy details and Switch off on each source; Open on each advert that could not be opened",
    "Assessment": "each count opens the jobs behind it; Check the local AI",
    "Cloud AI": "Connect a cloud AI key (service, your yes, key, what to send), Replace or Remove it; saying No changes nothing",
    "Made for jobs": "Open or Open folder on each CV and letter, Check before sending, Remove from this list with Undo, Make another",
    "Search sources": "switch a source on or off, give it a key (Test and save) or a limit, choose the paid searches and their cap (P1.1 Search sources tab)",
    "Job-site keys": "Test and save a free job-site key (stored only after a passing test); Disconnect with a 10-second Undo",
    "Automatic backup": "Back up now; change how often",
    "Tailor CV": "answer one question at a time (Yes / Similar / No / Skip), pick the base CV, Build my CV and download it",
    "Recruiters you know": "Not a recruiter on a row, pick a follow-up date, Find someone else and mark them a recruiter (RECRUITER-01)",
    "The words used": "Add a word the recruiter titles are read by; the words are listed and editable (RECRUITER-01)",
    "Not recruiters": "Put back on each person you said is not a recruiter (RECRUITER-01)",
    "Your saved answers": "Delete one (you are asked again); Export to Excel (CSV)",
    "Answers saved": "Done closes the panel; the answers are kept for every later advert",
    "Question": "the Tailor CV question: Yes, Similar, No or Skip (keys 1-4); Use it for a saved answer",
    "Carry on where you stopped?": "Carry on with the answers kept in this tab, or Start again",
    "Your CV already matches this job": "Use my CV as it is, or Change my answers (no new CV is built)",
    "Your answers add nothing to your CV": "Use my CV as it is, or Change my answers (no new CV is built)",
    "Your CV is ready": "Download the new CV; read what was changed",
    "Check my setup": "run the check, check again",
    "Employers to watch": "Paste a careers page and Watch it; Pause, Stop watching (Undo); tick suggestions; Mark a page-only employer as checked",
    "Add a firm": "Paste a firm's vacancies page, check it, then Add the firm (Undo); give it a name and a place",
    "Where Job Finder looks": "see which sources cover your places; open Connections to add the free key a source needs",
    "Check before sending": "pick a CV you made and check every line (and, with its PDF, what an applicant system reads)",
    "Make it better": "open the place each optional extra is set up; Not now hides one row (Undo); Not for me puts the card away (Undo)",
    "LinkedIn features": "Switch on or off (Undo): LinkedIn is off unless you switch it on; paid searches still need your Apify account",
    "Trash": "Put back, Delete for good or Empty Trash: what you deleted waits 30 days",
    "Restore from a backup": "Look inside a backup (writes nothing), then Add what is missing or Replace everything (a safety copy first)",
    "Company websites":"Look up now (up to 12 employers, slow, never during a search); switch the lookup on or off; see whether LinkedIn paused it",
    "Cities and international responsibility": "edit the places and the international rule",
    "E-mails already dealt with": "undo a confirmation",
    "Employers I never want to see": "Show again",
    "Errors": "Copy details",
    "Exports": "download the CSV files",
    "Failing several searches running": "Try again now and Stop watching on a failing site; Copy details; Switch off a whole source that keeps failing",
    "Filtered out after reading the advert": "Open the advert; Save it to your Apply list if it was rejected wrongly",
    "Finished": "Show them (finished applications)",
    "From your e-mail": "confirm an application, rejection or interview",
    "Imported by you": "Open Settings for the places; Show them in Decide; Save it on a job the rules dropped; Open the advert",
    "Job e-mails to confirm": "confirm, set the stage or dismiss each e-mail",
    "LinkedIn Search Automation": "an On/Off switch on every search; Switch it off on a suggestion; check the cost",
    "LinkedIn searches (manual fallback)": "open each search on LinkedIn",
    "Help": "what to press and where things are (Close)",
    "About Job Finder": "what Job Finder is and where your data stays (Close)",
    "Paid LinkedIn searches": "check the cost, then spend it or not",
    "Choose your paid searches": "tick the paid sites and set the most one search may cost, then Save (needs a tested Apify key)",
    "Problems Job Finder noted": "Try again now, Stop watching, Copy details, Dismiss on each problem",
    "Recruiters in your network": "open a recruiter's profile, draft an introduction",
    "Rejection reasons": "Download the rejected list; Why wasn't a job shown?",
    "Report for": "copy for the form, download for Excel, print",
    "Scoring: how many points each thing is worth": "change the points, preview, save",
    "Search details": "Search again now (free); Check everything; every part below has its own actions",
    "Search queries that produced kept roles": "click a term to find the jobs it produced",
    "Searches": "an On/Off switch on every search, with Undo",
    "Settings": "switch tab and level; preview, save or discard the list changes",
    "What I'm looking for": "choose a direction, answer six questions, draft from your CV, show what would match, save",
    "Sources": "Switch off / Switch on a source, Copy details, Search again now (free)",
    "Statistics": "city and period buttons; every number opens the jobs behind it",
    "Suggestions (never applied automatically)": "Switch it off on a search that finds nothing; Open the job titles",
    "This search:": "every number opens the jobs behind it",
    "Titles and places": "edit the lists",
    "What Job Finder learned from you": "switch a learned rule off",
    "Words I never want in a job title": "add or remove a word",
    "Your CVs": "Read the CVs again after adding or replacing one; the card's row chooses the version to send",
    "Your cities": "Add a city with its spellings and commuter towns; Change names; Remove",
    "Removed or replaced CVs": "Bring a removed or replaced CV back",
    "How do I get one?": "open the steps for getting the key or password",
    "Words only each version has": "read what makes each CV different; Read the CVs again",
    "Your evidence": "Add it on a requirement with none yet (the counts rise at once); Show details; Confirm an imported entry so it counts",
    "Your applications": "change the stage, follow-up date and note; Done, Dismiss",
    "Where your marks and contacts live": "type another folder or file for your marks and contacts; Undo puts the old place back",
    "Show details": "open the details of this row; Hide details closes them",
    "Ask my Claude or ChatGPT app": "Copy the request, paste the answer back and Use it; Cancel",
    "My own Claude or ChatGPT app": "Use my own app or Stop using my own app",
    "What is in this request": "open the list of what the copied request holds and what it never holds",
    "Language": "choose the language Job Finder speaks (saved at once, Undo in both languages)",
    "Appearance": "choose Dark or Light (saved with your marks)",
    "Hints": "Show the hints or Hide the hints",
}

LABEL_ONLY = {
    "Notes": "a recruiter's own note, shown with the firm it belongs to",
    "Credits": "the credit lines the role-name data licences ask for, text to read (the route's own words)",
}

DEBT = {}
# the most the debt may ever be again: it is zero, and the test keeps it zero
MAX_DEBT = 0
