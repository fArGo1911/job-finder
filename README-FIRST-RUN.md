# Job Finder v1.0 first-run guide

## Install and open Job Finder

1. On [Releases](https://github.com/fArGo1911/job-finder/releases), download the **JobFinder.zip** release asset. In File Explorer, right-click it, choose **Extract All**, and open the extracted folder.
2. Double-click `Install.bat`. Choose **Just for me** for an install that does not require administrator rights. Type **Y** when asked to download and install the components. If Python is missing, `Install.bat` installs it for you. The app’s packages go in a private environment.
3. Open **Job Finder** from the desktop or Start menu after installation finishes. If the shortcut is missing, double-click `Open Job Finder.bat` in the installed folder.
4. Job Finder opens in your default browser. If the browser shows its own welcome page, close that tab or choose **Start without your data**. Keep the launcher window open while you use the app.

Use 64-bit Windows 10 or 11. Keep the PC online during installation and when you search. If Windows shows SmartScreen, check that you downloaded the release asset before using **More info** and **Run anyway**.

## Run your first search

1. In setup, add your CV or choose to continue without one. Enter the places you would work and the roles you want. Setup offers optional AI help.
2. In **Your first free search**, choose **Start the free search**. Job Finder searches free sources with the roles and places you entered. The wizard shows the results or how the search ended.
3. Open **Decide** to review and filter the job list. Save a job to move it to **Apply**. To search again, choose **Free search**. You can change roles and locations in **Settings > What I'm looking for** and **Settings > Places**.

The main tabs are **Decide**, **Apply**, **Follow up** and **Employers and recruiters (weekly)**. Open **Settings** with the gear in the header.

## Export a CV and track an application

1. Open a saved job in **Apply** and choose **Make a CV for this job**. Select the CV you want to use.
2. Open **Check the files**. Confirm that it shows the CV you selected. Use **Download Word** to save a `.docx`. To export a PDF, choose **Make the PDF**, then **Download PDF**. Job Finder generates this searchable PDF without Microsoft Word or LibreOffice installed.
3. After sending your application, choose **I applied**. Check the job and CV in **Review application**, then choose **Record as sent**. Use **Follow up** to update the application stage or interview date.

## Optional paid search

Paid LinkedIn search is unavailable in this test build. Built-in search is available without an Apify account, and LinkedIn job imports are still available.

1. To set up optional Indeed or Glassdoor searches, open **Settings > Search sources**. On the **Apify (paid searches)** card, enter your **Apify API key** and choose **Test and save**.
2. Under **Choose your paid searches**, accept the paid-search terms, choose the boards and set your spending limit.
3. Use the search menu to choose a paid board and review the cost and cap before approving. Apify bills your account for approved paid runs.

## Back up or get help

In **Settings > Your data**, choose **Back up now** or **Restore from a backup**. Use **Download my data** if you want to keep a copy before clearing your profile. Use **Quit** in the Job Finder menu to close the app and reopen it from the shortcut when needed.

If a search or connection fails, open **Health check** from the Job Finder menu. If installation fails, keep the installer window open and copy its last few lines. When reporting an issue, include your Windows version, the step that failed and the exact message. Keep CVs, API tokens and personal details out of the report.
