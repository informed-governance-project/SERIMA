<!-- markdownlint-configure-file { "MD024": { "siblings_only": true } } -->

# Changelog

All notable changes to SERIMA are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Self-registration regulator administrators can schedule multilingual update and revision reminders per template and role, including after publication. The dashboard displays deadlines and overdue registrations while preserving register access.

- Self-registration now has a per-procedure **Access Log**. Applicants and regulators each see their own side’s activity across versions.

- Operators and regulators can download a PDF of a Self-registration procedure’s submission history from the dashboard or a single submission from **Version control**.

- Self-registration questionnaires can include a repeatable group inside another repeatable group, with separate minimum and maximum counts for each parent entry.

- New self-registration questionnaires offer reusable answers submitted in other registrations for the active operator, including under the same regulation. Selecting a known value displays its source reference, and the questionnaire highlights required fields that still need an answer.

- **Go to dashboard** on the homepage's Self-registration card opens, for operators, a **Confirm company** dialog asking whether they are working for the operator selected at login or for another company (a new subsidiary or an external company). Procedures for another company are linked to no operator and visible only to the user who started them, as for an account that belongs to no operator, which skips this step. An operator reaching the module without having confirmed during the session is sent back to the dialog.
- Operators can delete an unsubmitted self-registration procedure with no saved answers after confirming in the dashboard, including the draft of a new version, which keeps the submitted versions.
- **Request deregistration**, in the self-registration dashboard's **More options** menu, lets operators ask to leave the register once a procedure's latest version has **Passed**. The dialog asks for a reason, an effective date (today or later) and a justification; sending it sets the procedure to **Deregistration requested** for the regulator to review. The effective date is chosen with the same date picker as in the other modules.
- **Deregister operator**, in the **More options** menu of each row of the self-registration regulator dashboard and **Register data** page, lets a regulator administrator withdraw an operator whose latest procedure version has **Passed**. The dialog asks for the same reason, effective date and justification; confirming sets the procedure to **Deregistered** at once, and its data stay readable in the register.
- Self-registration procedures have a reference shared by all versions, `SR_` followed by eight Crockford base32 characters like incident and security objective references. Operators can start a new version from the dashboard, and operators and regulators can open submitted versions and their feedback from the **Version control** dialog in **More actions**. Closing a submitted version returns to the dashboard.
- Regulators can open an **Under review** self-registration procedure and read the submitted answers in the original questionnaire tabs. **Submit review** saves the decision and optional comment, updates the procedure status, and records the deadline when a revision is required.
- Regulators with access to Self-registration have a dashboard for their procedures and a separate Register data page.
- The Self-registration **Register data** page lists the operators a regulator administrator saved to the register, in columns chosen per procedure template in **Register configurations**: each column shows the answer to one question, in the order set by its position. As in the other lists, the register can be searched, filtered by last update and creation date, sorted by any column, split into pages, and its columns hidden from the gear icon; these choices are saved in the user's account. **Export**, in the Self-registration menu bar, downloads a chosen register and form version as an Excel or CSV file from **Register data**, and the procedures of a chosen regulation and statuses from the dashboard. Choose the register to see, one per edition of each regulation; the heading names the register shown. On a **Passed** procedure, the **Confirmation** tab shows **Register population**, where a regulator administrator checks and corrects the submitted values before **Save to register**; corrections stay for the next version while the operator's answer is unchanged. Regulator users, administrators or not, reach the dashboard, review procedures and keep the register, for every procedure of their regulator whatever its sectors.
- Operators with access to Self-registration open it from the homepage module chooser. **New procedure** lets operators choose a regulation and an available procedure and shows the entity name and registered address from their operator record.
- New self-registration procedures display the selected template’s pages in order, keep answers during navigation, validate required fields and show a confirmation summary. Templates that require signing open a separate signature step.
- The Self-registration dashboard opens a regulation and procedure picker. Starting a procedure creates a versioned draft for the active operator and lists it in the dashboard.
- The Self-registration dashboard filters procedures by regulation, last submission date, status, sector and regulator. Its columns can be sorted and the list is split into pages. Its columns can be hidden from the gear icon beside **Actions**. As in the other modules, the filter, sort order, hidden columns and page size are saved in the user's account and the search is kept until logout; **Reset** clears the filter and the search. The **Actions** column matches the other modules: icons with tooltips, the pencil icon opens a draft or starts a new version of a submitted procedure, and the three-dot **More options** menu holds **Access Log**, **Version control** and, for operators, **Request deregistration**.
- The incidents API and the JSON sent by the webhook and GPG-encrypted JSON observer connectors now give the `public_id` of each incident and of each of its reports: a random identifier that, unlike the incident reference, is unique across SERIMA instances and names each report version, so a receiving system can match a notification with what it already holds. The API still looks incidents up by their reference (#936)
- The security objectives API now gives the `public_id` of each declaration, which stays the same from one version of the declaration to the next, like its reference. The API still looks declarations up by their reference (#936)
- The incident export offers a **Summary** export, with one row per incident and the columns of the incident list, including every report of the workflow with its status (unsubmitted and overdue reports too), beside the **Detailed** export of the report answers (#937)
- A user of an operator can notify an incident for another legal entity with **I want to notify for another legal entity** beside the **Legal Entity Name**, which otherwise holds the operator selected at login and can no longer be changed. Such an incident, like one notified by an account belonging to no operator, is linked to no operator: only the user who notified it and the regulator see it. That user assigns it to one of the operators they are attached to from the dashboard, which flags the incidents awaiting assignment, and a regulator can do it exceptionally: a regulator administrator for any operator, a regulator user within their sectors. Regulators can filter the incidents not assigned to any operator, marked in the list with a yellow bar and a badge (#924)

### Changed

- In the Self-registration questionnaire editor, each page’s question list can be expanded independently. Long column headings wrap to leave more room for question text.
- In the forms of an operator, a regulator and an observer, the control that removes an account from the list now shows a remove-person icon with the tooltip **Remove this account from the operator** (regulator, observer), instead of a bin. The row marked for removal now says the account will be removed when saving and is not deleted, instead of **This item will be deleted.** The **Delete** button of an operator administrator in the form of an account is now **Remove from operator**, which is what it does. Removing the only administrator of an operator now warns on its row that saving will be refused, and a regulator user can save an operator that has no account at all, such as one whose unused accounts were deleted, instead of being told that there must be at least one administrator.
- An operator can no longer update a security objectives declaration while it is **Under review**: it stays read-only until the regulator sends the result of the review, so the regulator no longer reviews answers that change in the meantime. **Update** is offered again once the review is sent, after a **Passed** as well as after a **Revision required**. Planned measures can no longer be changed in a submitted declaration either (#932)

- The text of each module's card on the homepage is the new **Description** of its functionality, which the platform administrator can edit and translate. After the update it holds the text the card showed before
- The homepage no longer requires logging in: visitors see a card for each module a new account can use, with **Access module**, which opens the login form and then that module's dashboard, after choosing the operator and confirming the company where asked, and **Login** and **Create account** in the header. Logged-in users see a card for each module they can use, and a user with a single module goes straight to it. **Log out** now returns to the homepage instead of the login form
- Incident notification is now a functionality like security objectives and reporting: the platform administrator can switch it off for the whole platform and choose the roles that use it. After the update it is active for every role that used it before. It is never switched per regulator. Switching it off while incidents are ongoing asks for confirmation, since their deadlines and reminders keep running
- A functionality has an **Active** switch: unticking it closes the module for everyone and keeps its roles and regulators, so ticking it again reopens it as it was
- A module whose functionality is missing is now closed. Before, its pages could still be opened by address although the menu hid them; create the functionality and choose its roles to open it
- The pencil icon on an operator's **Under review** self-registration procedure opens a prefilled draft for resubmission.
- Operators can submit self-registration procedures that require no signature. Submission saves the questionnaire answers, records the submission date and moves the procedure to **Under review**.
- The Self-registration confirmation step groups answers into expandable, read-only sections and requires an accuracy confirmation before continuing.
- Self-registration procedures use the new procedure statuses, and the dashboard identifies the latest version by creation date.
- The self-registration questionnaire and the submitted-version and review pages use the incident notification layout: the step bar on the edge of the form card, the navigation buttons, and the reference, regulation and status above the form. Operators can revisit reached steps directly from the step bar.
- The self-registration operator dashboard includes a filter dialog for regulation, last submission date, status, sector and regulator, the status legend and icon-based procedure actions.
- The addresses of an incident and of an incident report (download of the PDF, review, edition, access log, deletion) now name it by a random identifier instead of its sequential number in the database, which showed how many incidents the platform holds. Existing incidents and reports get their identifier when the platform is updated. Links to an incident saved before the update, such as bookmarks, no longer work; the incident is still found from the list (#936)
- The addresses of a security objectives declaration (opening, copy, submission, review comment, download of the PDF, access log, deletion) and of a security objectives export now name it by a random identifier instead of its sequential number in the database. Existing declarations get their identifier when the platform is updated. Links to a declaration saved before the update no longer work; the declaration is still found from the list (#936)
- The addresses of a reporting project (dashboard, edition, copy, deletion, report generation and download, access log), of a company in a project and of a recommendation in a report now name it by a random identifier instead of its sequential number in the database. A project keeps the identifier the API already gave it. Links to a project saved before the update no longer work; the project is still found from the list (#936)
- The reporting projects API now names a project's identifier `public_id` instead of `reference`, like the incidents and security objectives APIs. Its value does not change, and `/api/v1/reporting/projects/{reference}/` still takes it; clients that read `reference` from a project must read `public_id` (#936)
- The incident export no longer requires a workflow and a report, and can cover every regulation at once: left empty, each filter includes every option. A detailed export gives one table per workflow and report, as a sheet of the Excel file or as a CSV file in a ZIP archive, each followed by a **Metadata** table recording who exported what. The period is no longer limited to two years. The file is now prepared in the background, like the security objectives export, and dates follow the incident list's format and time zone (#937)
- In the detailed incident export, the free text of a **Single Choice + Free Text** question is now in a column of its own ending in **Details**, instead of following the option ticked in the same cell (#945)
- Approving the account of an incident user as a member of an operator no longer moves the incidents it notified to that operator, which then showed incidents of other legal entities to all its users: the incidents stay with the user who notified them until they assign them. The **Legal Entity Name** typed in the notification is no longer replaced by the operator's name. It is followed by "(Not verified)" until an operator holds the incident, now in the reader's language rather than the notifier's, and always in English in the API and the observer connectors; the mark stored with existing names is removed when the platform is updated. When the platform is updated, the incidents of incident users attached to no operator yet become assignable; the incidents left without operator by a deleted operator stay out of reach of the user who notified them (#924)
- Regulators can no longer import a security objectives declaration from an Excel file: the **Import** link of the security objectives module, the **Import security objectives** link of the reporting module and the import pop-up behind the **Security Objectives** column of a reporting project are removed. Declarations now come from operators only, and the reporting project's **Security Objectives** column only shows whether the operator has a **Passed and sent** declaration for that year
- Only regulator administrators can delete a security objectives declaration; regulator users no longer can. A regulator administrator deletes only the version listed; an update the operator is preparing is kept, and the confirmation warns about it. The confirmation says whether the previous version becomes current again or the declaration is deleted for good, and the deletion is recorded in the access log, seen by regulators only. Operators can still delete a declaration they have not submitted (#952)
- The CSV files of the incident and security objectives exports now carry the names of the corresponding Excel sheets, and the file format is offered as **CSV (.zip)**, as the CSV export has always been a ZIP archive. The incident export file is named `NI_export_<date>-<time>`, like the `SO_export_` of the security objectives

### Fixed

- Long questions, group paths and answers in the self-registration conditional rule editor now wrap within the screen and can be searched on desktop and mobile.

- Admin forms with existing rows could appear blank when the rows used the default deletion message.
- Regulator users can now delete an operator or incident user account created by mistake, within their sectors, and a regulator administrator the operator once it has no account left. Only an account never used can be deleted, by regulator users and regulator administrators alike: never logged in, email address never verified, and no two-factor authentication, API key, change in the console or data in any module. Regulator administrators could previously delete an operator account that had notified incidents, which then lost who notified them. An operator can be deleted only once it has no account and no incident, security objectives declaration or reporting data. The form of an account or operator that cannot be deleted says why. A regulator or platform administrator account never used, such as one created by mistake with **Add User**, is now deleted for good instead of deactivated, and when **Delete** only deactivates a used one, or an operator administrator's **Delete** only removes the account from their operator, the message says so instead of "deleted successfully". Deletions are confirmed and recorded in the administration log (#954)
- A regulator user now only sees the operators in at least one of their sectors, and the accounts of those operators, in the **Operators** and **Users** lists, the operator filter of the users list and the **User** drop-down of an operator. They see the incident users who have notified nothing yet, and those who notified their regulator in one of their sectors. In the form of an operator, the **Sectors** field lists only their sectors: a new operator must have one of them, the sectors that are not theirs are kept when they save, and removing their last sector asks for a confirmation, then warns that the operator has left their lists. Operators with no sector are listed for the regulator administrators only (#944)
- Changing the email address of an account now resets the account: its password, two-factor authentication, open sessions and API keys are reset, the address is marked as not verified, a link to set a new password is sent to the new address and a notice without any link to the previous one, and the change is recorded with both addresses. The form asks for a confirmation before saving, which shows the new address and warns when it is at another domain; the notice to the previous address shows the new one masked. Previously the account kept the password and 2FA of its previous holder and the new address was never verified. An administrator can no longer change the email address of their own account (#888)
- Deleting a version of a security objectives declaration no longer removes what the access log recorded about it: the declaration's log keeps the entries of the deleted version (#952)
- An Excel export no longer holds a cell longer than Excel accepts, which made Excel repair the file when opening it: a free-text answer over 32,767 characters is cut, ending in …. The CSV export keeps it whole
- Opening the download address of an incident or security objectives export that is still running or has failed now returns a not-found page instead of a server error, and a failed export no longer leaves its job and partial file behind
- The multiple-choice drop-down lists (sectors, years, workflows, reports and others) are now announced by screen readers with the name of their field
- The incident export now includes the text entered under **Add details** for **Multiple Choice + Free Text** questions, in a column of its own (#945)
- The column headers of the incident export are all in the language of the interface, instead of the incident columns staying in English while the report columns were translated (#949)
- The **Report Timeline** table of the incident PDF now names each report by its workflow label, in the language of the PDF, like the table of contents and the **Reports** section, instead of the workflow's internal name (#976)
- A new version of an incident report submitted after its deadline is no longer shown as **Late submission** when the report was first submitted on time: a report is on time or late according to its first submission, and its later versions, including a revision asked for by the regulator, keep that status. A report first submitted late stays **Late submission** in its later versions (#946)
- When a report of an incident is reviewed or viewed, the **Impacts** step now shows the impacts selected in that report instead of those of the latest report, and is marked in orange, with a **View previous version** button, when they differ from the impacts of the previous report (#914)
- In the emails of incidents and security objectives declarations, each language version of the content now gives the placeholder values in its own language: the report name no longer stays in the language of the user who triggered the email, and the subject, sent in the default language, no longer mixes in values in that user's language. A template is shown only in the languages it is translated into, even when it contains a status or a report name (#947)
- The access log of an incident no longer shows a **COMMENT** entry when a regulator saves the review of a report without writing a comment or without changing the existing one, nor a **REVIEW STATUS** entry when the status of the report stays the same (#916)
- A security objective with no measure turned on is no longer shown as fully filled when its measures carry a justification and the planned measures are written: it is now partially filled, and the declaration cannot be submitted until at least one measure is on (#970)
- Copying a reporting project no longer fails with an error: the copy gets its own public ID
- The PDF of a whole incident lists its reports in the order of the workflow, instead of the order in which the reports were created in the administration. The JSON sent by the webhook and GPG-encrypted JSON observer connectors gives the reports in the same order (#950)
- The status and the cancellation of a report generation, and the order of a report's recommendations, are now limited to the regulator users who may open the project or the report, as the other reporting actions already were
- Downloading the PDF of an incident with a long free-text answer no longer fails with a server error: the PDF took longer to build than the server allows. Long words and links in answers now wrap within the column instead of being split at any character
- In the PDF of a security objectives declaration, a long word or link with no spaces in a measure, evidence, justification or review comment now wraps within its column, instead of stretching the table past the page and cutting off the rest of the declaration
- A platform administrator asked to accept the Terms of Service now sees them in a dialog styled like the other confirmations of the administration, with the administration's header, instead of an unstyled checkbox and a **Continue** text
- The cookie banner is now also shown on the login page and in the administration, where it never appeared: a platform administrator who reset the accepted cookies was never asked again, and a visitor was only asked after logging in
- The colours of a reporting configuration and of a maturity level are now chosen in the administration's colour picker, with a swatch and the colour code beside it. The code of a reporting colour was written in its own colour, which left white invisible

### Removed

- The sitemap page, which no page linked to.

## [0.6.2] - 2026-11-25

### Added

- Opt-in read-only APIs for incidents, security-objective declarations, reporting projects and the current user, with expiring personal API keys stored as hashes, account-based key creation/revocation, OpenAPI YAML and Swagger UI. The API is disabled by default; once enabled, platform administrators grant it per module and role under **API access**, and it follows the key owner's current organization, sector and module permissions. An operator's key reads only the company selected when it was created. Incidents and declarations opened through the API are recorded in their Access Log with the action `API READ`, as on the web
- Observers can receive the incidents through connectors to their own systems, set up by the observer administrator in the new **Observer connectors** section of the administration: an RT (Request Tracker) queue, a webhook posting signed JSON to an HTTPS API, or GPG-encrypted JSON sent by email. The platform administrator chooses which connector types each observer may use, in **Available connectors** on the observer, and the observer administrator chooses in **Notification mode** whether the incidents are also sent by email. A notification a connector cannot deliver is retried for about half an hour, then given up; it is not sent by email instead. The RT settings of the observer form are replaced: an observer that had RT configured gets an RT connector with the same URL, queue and token when the platform is updated, and RT among its available connectors; the connector is active only if the URL, queue and token were all set. `RT_SECRET_KEY` in `config.py` is renamed `CONNECTOR_SECRET_KEY`; the former name is still read. The GPG connector needs the `gnupg` package on the server, which the Docker image already has. Each incident a webhook or GPG-encrypted JSON connector delivers is recorded in the incident's Access Log with the action `TRANSMIT`, one entry per report, under the connector's name and the observer; operators do not see these entries. A webhook connector without an HMAC secret sends nothing, and the observer guide explains how to verify the signature of a webhook request (#943)
- A regulator can export only some security objectives standards: tick them in the **Standards** list and choose **Export selected standards** in the **Action** drop-down. The **Export** button also exports only the standards the list shows once it is searched or filtered
- A table of contents button beside the Icon Guide of a security objectives declaration opens a side panel with the number of objectives in each state, and every domain with its objectives, their state and how many of them are filled (operators) or reviewed (regulators); clicking an objective opens it. Unlike the objective selector, it is available on every screen size (#925)

### Changed

- The `PATH_FOR_REPORTING_PDF` setting of `config.py` is renamed `PRIVATE_FILES_ROOT`, as the folder now holds the private files of every module: generated reports, admin import and export files, security objectives exports and incident PDFs. Rename the key in `config.py` when upgrading. Until then the former name is still read, so nothing moves, but a deprecation warning is logged every time the application starts; it will stop being read in a later release
- Two sectors or sub-sectors can no longer share an acronym, as a workflow export and import matches sectors by it (#897). The upgrade renames each duplicated acronym but the earliest: it gets a "1" at the end, or in place of its last letter when it already has four characters, and a higher digit if that acronym is also taken. Every renamed acronym is printed during the migration as `sector <id>: <old> -> <new>`, so administrators can adapt it by hand
- The PDF of an incident, of a single incident report and of a security objectives declaration is now generated as a background task rather than while the page waits (#901), so a large incident or declaration no longer ties up the web server. Clicking the download icon shows the loading spinner and the file downloads by itself once ready. Downloading a PDF now needs the Celery worker and Redis to be running: when they are not, an error message is shown instead. The file is deleted from the server as soon as it is downloaded, or after an hour if it never is
- Background tasks are now sent to one of three Celery queues (#901): `interactive` for the PDFs, exports and imports a user waits for, `reports` for report generation, and `celery` for the scheduled tasks and file cleanups. A worker started as before consumes all three, so an installation that changes nothing keeps working, but restart the worker after upgrading: one still running the former code reads only the `celery` queue. Running one worker per queue, with the new `CELERY_QUEUES` variable of the Docker image or `-Q` on the command line, keeps a report generation from making users wait for their PDFs; the example compose file now does this, as described in "Splitting the workers" of the Docker documentation. When moving to it, start the containers with `docker compose up -d --remove-orphans`, so that the former single worker is removed. Only a worker reading the `reports` queue starts Kaleido's Chrome, which saves its memory in the others. Each worker process now holds at most one task in reserve instead of four, and a PDF, export, risk analysis import or report generation whose queue has no worker running is reported as an error instead of waiting
- Each user's choices on the lists of incidents, security objectives declarations and reporting projects are now saved in their account and restored at the next login, on any browser (#673): the columns shown, the sort order, the filters, the number of rows per page and whether the legend is open. Each list keeps its own choices, and a regulator's two incident lists are kept apart. The search text and the page number are kept only until logout. Column choices saved in the browser by earlier versions are not carried over, so each user picks their columns once more after upgrading. Clearing the search box now clears only the search instead of every filter, and resetting the filters or the sort of a regulator's own incidents now stays on that list instead of returning to all incidents
- The administration interface now uses Django Unfold, including translatable models, inline forms, and import/export screens (#960)
- The content of the incident and security objectives email templates is edited in a rich-text editor instead of being written in Markdown. Existing templates are converted to HTML when the platform is updated, keeping the formatting their emails had. Sector regulation configuration files are now exported in version 2 of the format, whose email content is HTML; files of version 1 can still be imported, their email content being converted on the way in. Security objectives email templates imported from a file must now hold HTML
- A regulator administrator sets the role, export permission and sectors of the regulator accounts only in the **Regulator users** section of the regulator, now one card per account: the **Regulator user** section of the account's own form, which did the same, is gone. An account created with **Add User** is attached to the regulator from that section, whose **User** drop-down lists it
- The objective selector of a security objectives declaration is now grouped by the domains of the evaluation framework, each labelled D1, D2… from its position, and the objectives are numbered domain by domain. When the selector is too narrow for every objective, the other domains collapse to their code and one symbol summing up their objectives, which shows their name and the count of objectives in each state on hover and opens their first objective still to fill or to review on click; if the current domain still does not fit, its objectives are shown a page at a time. A line above each objective names its domain and its place in it; the PDF of the declaration shows the same line and lists the objectives in the same order, domain by domain. A declaration now opens on the first objective still to fill (operators) or to review (regulators) instead of the first one (#925)
- On the security objectives dashboard, the button that starts a declaration is now "New assessment" instead of "New submission", and an empty dashboard now reads "No security objectives statements have been created yet." instead of "…submitted yet." (#934)
- The header of an incident report and of a security objectives declaration now shows the **Reference** of the incident or declaration. Operators no longer see the **Company** there, nor the contact icon, which only regulators (and, for incidents, observers) still have (#942)
- The **HTML preview** below the content of an incident notification email and of a security objectives email template is removed: the rich-text editor added in #915 already shows the content formatted, and the preview showed it without its placeholders replaced (#915)
- Searching an incident or a security objectives declaration by its reference now finds it only when the reference is typed with the characters it has. The search no longer reads O as 0, I or L as 1, or U as V, so a reference transcribed with one of those letters is not found; it is still case-insensitive and still matches part of a reference (#948)

### Fixed

- A regulator user whose account is not attached to a regulator yet is now told so on the login page, instead of a generic "no associated entities" message (#955)
- The access log of a security objectives declaration listed only the actions on its latest version; it now lists those on every version (#951)
- The access logs of an incident, of a security objectives declaration and of a reporting project left the name blank on every line written by a user whose account has since been deleted; they now show the name recorded when the line was written. An operator viewing the access log of an incident or of a declaration could also see the lines of a deleted regulator or observer user, which are hidden from operators while the account exists; they are now hidden in both cases
- Filtering the reporting dashboard by base year had no effect (#673)
- Moving to another page of a list filtered on several values, such as two sectors, kept only one of them, and a search holding a character such as `&` was cut short there (#673)
- A rows-per-page value other than 10, 25, 50 or 100 typed into the address of a list caused a server error; it is now ignored (#673)
- The column chooser of the reporting dashboard labelled the author column "Autor" (#673)
- Unticking every value of a multi-choice filter, such as the sectors, and clicking "Search" left the previous values applied until "Reset" was clicked. The "Filter" button of the incident list also showed "(Active)" after any search from the filter pop-up, even with every field left empty, as a significant impact left on "Unknown" counted as a filter; that default choice now reads "---------", like the other fields of the pop-up (#673)
- Applying a filter, a search or a sort order while on a later page of a list kept that page number, so the new results could open on their last page instead of the first (#673)
- A deactivated account was still listed in the users of its operator, regulator or observer. On an operator's form its row lost its **User**, so the form could not be saved until the account was reactivated; and choosing a deactivated account in the **User** drop-down of a regulator or observer reactivated it. Deactivated accounts are now left out of these sections and of their **User** drop-downs
- The **Submission date** column of the security objectives dashboard, its sorting and declaration exports now keep the date of the first submitted version instead of replacing it with the date of each revised version (#965)
- Adding a user in the administration interface with the email address of an existing account written in a different case (e.g. `Jane.Doe@…` for `jane.doe@…`) now shows "An account with this email address already exists." instead of an error page
- Security objectives framework CSV exports from the administration interface and declaration mass exports from the dashboard now include a UTF-8 byte order mark, so spreadsheet applications display accented headers and data correctly (#953)
- An operator who updated a security objectives declaration still under review got a new version carrying the regulator's unsent review, so the objective selector showed the objectives the regulator had marked for revision, and the **Previous version** pop-up showed the regulator's draft comments. A version updated before the review is sent now starts with every objective not reviewed and no review comment, and the previous version's review comments are shown only once that review is sent (#931)
- A regulator could keep reviewing a security objectives declaration after the operator had submitted a newer version of it, and send the verdict on the older one, which then took the newer version's place on both dashboards, so the newer version was never reviewed. Once a newer version is submitted, the older one can no longer be reviewed, commented on or sent: it shows a banner linking to the newer version, and the dashboards, the export, the version list and **Duplicate** now take the most recently created version instead of the most recently updated one. Only the latest version of a declaration can be updated, and a submission and the sending of a review on the same declaration no longer overlap, so a review sent while the operator submits a newer version is refused (#931)
- The security objectives dashboard offered to submit a fully filled declaration that still had an objective marked for revision, and the submission went through, while the declaration screen kept its Submit button disabled. A declaration can now be submitted only once every objective is fully filled and none is still marked for revision, from the dashboard as from the declaration screen
- The referrer policy set in the configuration was ignored, because the setting was named `REFERRER_POLICY` instead of Django's `SECURE_REFERRER_POLICY`, so pages were always sent with Django's default `Referrer-Policy: same-origin`. That remains the default, and `SECURE_REFERRER_POLICY` in `config.py` now changes it. Rename `REFERRER_POLICY` to `SECURE_REFERRER_POLICY` in an existing `config.py`, as the old name is no longer read (#613)

## [0.6.1] - 2026-10-27

### Added

- Security objectives email templates accept three more placeholders: `#SO_STATUS#` for the status of the declaration as the operator sees it (Under review, Passed or Revision required), `#SO_REVIEW_COMMENT_ADDED#` for a notice when the review sent carries a comment, without the comment itself, and `#PUBLIC_URL#` for the address of the platform. As for incident emails, an "Available placeholders" button above the content field lists them (#912)

### Changed

- The sectors of a security objectives declaration are now those the regulator assigned to the operator in the backend, instead of being picked by the operator from a list that did not match the evaluation framework (#911). The operator no longer chooses sectors when starting or duplicating a declaration, nor does the regulator when importing one, and operators no longer see the sectors anywhere in the module: not on the dashboard (column, column selector, filter and search), on the declaration or on the cover of its PDF; regulators still do. A change to the operator's sectors in the backend applies at once to all its declarations, both for which regulator users see them and for the reporting projects they feed. The sectors operators picked on existing declarations are discarded on upgrade
- On a security objectives declaration, the justification and review comment fields of each security measure now grow with their text instead of showing two lines, up to a maximum height beyond which they scroll
- On the security objectives dashboard, the button that opens a submitted declaration without changing it is now "View" instead of "Review", both in the dialog that offers to view or update a declaration, now titled "View or update security objectives statement", and in the version history (#919)
- On a security objectives declaration, the legend now names the status of an objective that must be corrected "Revision required" instead of "Review required", as the dashboard already did (#922)

### Fixed

- A regulator opening an incident report from a link that named both the incident and the report, without its workflow, got a server error instead of the report editor (#905)
- The XLSX exports of incidents and of security objectives declarations no longer fail when an answer holds invisible control characters, as text pasted from Word or a PDF often does, such as a hyphen arriving as STX (#908). These characters are now removed as the text is saved, from every free-text field of an incident notification (contact details, answers, the details added to a choice, and the regulator's review comment) and of a security objectives declaration (justifications, planned measures and review comments); tabs and line breaks are kept. Answers saved before the upgrade still hold them, so they are also removed from every export, CSV included, and a formula hidden behind such a character is now neutralised like any other
- An operator could see the regulator's review of a security objectives declaration before it was sent: the verdict, on the dashboard, in the version history, on each objective of the declaration and on the cover of its PDF, and the review comments, on the declaration as a whole and on each security measure, both on the page and in the PDF. Until the review is sent, the operator now sees the declaration as "Under review", without verdict or comments. The operator's status filter now offers the four statuses operators see (Unsubmitted, Under review, Passed and Revision required), and "Passed" and "Revision required" now find the declarations whose review was sent, which they used to miss. Regulators still filter on every status (#910)
- A security measure left unimplemented but given a justification counted as not completely filled out, so the declaration could not be submitted until the justification was removed. Explaining why a measure is not implemented is now a valid answer (#920)
- In the incident notification wizard, the error message of an unanswered question was covered by the question's tooltip. The tooltip of a field in error now only shows once the user interacts with the field (#904)
- In the incident notification wizard, clicking "Next" with a required question left empty did not always lead to that question or show a message. Multiple-answer questions, the Sectors step, and required questions shown after picking the answer that opens them are now checked before the step is sent, and the "Please select at least one option." message is shown even when the question is outside the visible part of the page (#906)
- The loading wheel kept spinning after a regulator saved a review comment on a security objectives declaration (#921)

## [0.6.0] - 2026-10-06

### Added

- Security Objectives, a new module: an operator declares how it meets the security objectives of a framework its regulator publishes. A framework groups its objectives into domains, each objective carries the security measures that implement it, and the operator answers measure by measure — marking it implemented or not and writing the justification behind the answer. A declaration is identified by a code prefixed `SO_`, and a new one can be started empty, copied from a declaration of an earlier year, or imported from an Excel workbook
- A security objectives declaration is reviewed by the regulator: the operator submits it, the regulator passes it or returns it for revision, and the decision is sent to the operator by email. Review comments are left on the declaration as a whole and on individual security measures, the declaration is downloadable as a PDF at any point, and every consultation is recorded in an access log
- Reporting, a new module: a regulator builds a report project over a framework, a set of sectors and a range of years, imports the risk analyses its operators produce with MONARC as JSON, and generates one report per operator. A report sets the operator against the average and the ranking of its sector, charts how its risks and its maturity moved from the base year, and lists its risks by treatment — reduced, denied, accepted, shared or untreated — with a configurable threshold marking a risk as high and a Top 3, 5 or 10 ranking
- A report is laid out from a DOCX template the regulator uploads with its own colour scheme, and is produced as DOCX or PDF in each of the languages chosen for the project. Observations and the recommendations attached to them are written once and reused across projects. Generation runs as a background task whose progress is followed from the project dashboard and which can be cancelled while it runs; every report produced is kept for download
- Both modules are switched on by a platform administrator in two steps. First per role: on each functionality the administrator ticks the roles that may use it, from a list holding only the roles that can work with that module, and a new functionality starts with none ticked. Then, for regulator users, per regulator: the Security Objective and Reporting functionalities are granted to their regulator, while operators need only their role. Observers have access to neither module. Until both steps allow it, neither the pages nor their menu entries are reachable, so the security objectives module can be opened to regulators for configuration and to operators once it is done (#895)
- A regulator can export its security objectives declarations from the dashboard, filtered by regulation, evaluation frameworks, years, sectors and statuses, as an XLSX workbook or as a ZIP of CSV files. The file carries the columns the dashboard shows, in the same order and with the same values, alongside a metadata sheet recording who exported it, when, with which parameters and how many rows it returned. The right to export is granted per user by the regulator administrator, to regulator administrators and regulator users alike; operators and observers have no access to it. Every export is written to the log and announced by email to the regulator's notification contacts, and no declaration outside the exporting user's own sectors can be reached, whatever parameters are submitted
- An evaluation framework can be deactivated by its regulator from its configuration page, retiring it without deleting it or disturbing the declarations already made against it. A deactivated framework is no longer offered when an operator starts a declaration, when an operator duplicates one of an earlier year, or when a regulator imports a declaration from an Excel workbook. The declarations already made on it stay readable, editable, reviewable and downloadable, and an operator whose declaration was sent back for revision can still produce a new version of it. The reporting module is unaffected: a report is built over the declarations already made, so a retired framework stays available both for new report projects and for those already built on it
- Platform administrators, regulator administrators, regulator users and observer administrators get the Reset 2FA token button operator administrators already had: in an "Account actions" column of the Users list, and beside "2FA Activated" on the account's own page. The button asks for confirmation first, and appears only on the accounts each role may reset: a regulator administrator resets the accounts of its regulator, and a regulator user those of operators, never another regulator account. Every reset is recorded in the account history (#883)


### Changed

- The "Receives all incident notifications" option of an observer is removed (#886). The incidents an observer sees and is notified of are now set only by its observer regulations, and an observer regulation with no sector selected covers every sector of its regulation, incidents declared without a sector included. An observer that relied on the option receives no incident until a platform administrator gives it observer regulations: one per regulation, with no sector and empty incident rules, restores what it received before
- Resetting the accepted terms of service or the accepted cookies from the user list now asks the platform administrator to confirm first, and the reset can no longer be triggered by simply opening its address (#889)
- The "Reset 2FA" bulk action of the Users list now skips the account of the user running it, whose token is reset from their own profile instead (#883)

### Fixed

- A link back to the previous page, after importing a declaration or a risk analysis or after editing a report project, is now followed only when it points at SERIMA itself. The address was taken from the browser's Referer header and used unchecked, so a crafted link could have bounced a signed-in user onto an outside site
- Generating a report over a range of years in which no declaration was ever submitted no longer fails; the report is produced with its security objectives by priority left empty
- Observer incident rules combining several entity categories in one condition now behave as documented. A condition listing several categories in `include` matched no incident at all, so an observer silently missed, and was never notified of, every incident it should have received through it. A condition pairing an `include` with an `exclude` ignored the `exclude`, so an observer saw and was notified of incidents from operators it should have been kept from


## [0.5.18] - 2026-09-17

### Added

- Operator administrators manage the accounts of their own company from the Users list: an "Account actions" column offers Approve and Reject for an account whose link to the company is still a suggestion, and Set/Unset Administrator and Reset 2FA token for accounts already approved. Every button asks for confirmation first and states what the action implies — approving an incident-notification account, for instance, associates it with the company along with the incidents it has already notified (#861)
- A suggestion waiting to be resolved is announced by a banner above the Users list and the row is highlighted; the account's own page carries the same Approve/Reject prompt (#861)
- Users list columns for "2FA Activated", "Is Administrator" and "Approved" (#861)
- The account history now records approving and rejecting a link, granting and removing the administrator role, resetting the 2FA token, and removing an account from the company (#861)
- Unit tests for incident cleanup, log cleanup, workflow deadline notifications, and incident reminder scripts, helpers of governanceplatform
- Email templates accept four more placeholders: `#INCIDENT_STATUS#` for the status of the incident, and `#REPORT_NAME#`, `#REPORT_REVIEW_STATUS#` and `#REPORT_COMMENT_ADDED#` for the name of the report, its review status, and a notice when the regulator left a review comment on it. The report an email describes is the one it concerns: a reminder or a deadline notice names the report it is chasing, which is generally not the latest one and often has no submission at all (#856)
- The placeholders usable in an email template are listed in the admin: an "Available placeholders" button above the content field opens a dialog naming each one and what it is replaced by, `#PUBLIC_URL#` included, which was supported but undocumented (#856)
- Unit tests for the substitution of email template placeholders (#505)
- Incident dashboard columns for the detection, starting and resolution dates of an incident, hidden by default and selectable from the column settings. The starting and resolution dates are those of the latest submitted report, and all three columns sort like the other ones

### Changed

- An incident reference is now a short code such as `NI_K7M2XQ4P` instead of a number counted per operator, sector and year. The NI_ prefix marks it as an incident notification where one is quoted alongside another kind of reference. The alphabet omits I, L, O and U so a reference survives being read aloud or transcribed from a PDF, and the incident search accepts a reference typed with those letters in place of 1 and 0. References issued before this release keep the form they were issued under, and searching by an operator acronym or sector still finds their incidents through the operator and sector fields
- The incident reference is read-only for regulators. It is assigned when the incident is notified and no longer needs correcting by hand
- A question can be both mandatory and conditionally displayed. Its mandatory flag is enforced only once one of its trigger answers is selected; while the trigger is unselected the question stays hidden and the report is submitted without it
- An account whose link to the company is still awaiting approval is read-only for operator administrators: Approve and Reject are the only actions offered, and editing or deleting it is withheld until one of them is chosen (#861)
- Deleting a user as an operator administrator now asks for confirmation in a dialog on the page instead of on a separate confirmation page (#861)
- The batch action selector is no longer offered to operator administrators on the Users list, which act on one account at a time from the Account actions column. Other roles keep it (#861)
- An account left without any link to a company is deactivated (#861)
- Operator administrator group permissions: `delete` on users added, and the unused `CompanyUser` permissions dropped. Existing deployments must run `python manage.py update_group_permissions` for the change to take effect; until then the delete action is not offered to operator administrators (#861)
- Sector regulation configuration imports now reuse every matching workflow configuration object by default instead of duplicating it; `--create-all` creates a fully independent copy. The mode that reused a question on its reference alone, ignoring the label, type and answers carried by the file, is gone (#826)
- An imported sector regulation is left inactive whatever the `active` value in the file, so the configuration is reviewed before it is offered to operators (#826)
- PostgreSQL upgraded from 15 to 18 in CI and in the shipped Docker compose files. Existing deployments are unaffected and keep running on their current PostgreSQL version. Operators who bump the `postgres` image tag in their own compose file must dump and restore the database first: a major version bump invalidates the PostgreSQL data directory, so an existing volume will not start under the new image

### Fixed

- Two incidents could be given the same reference. The number came from a count of the operator's incidents for the year, so deleting an incident, moving a notification date to another year, or two operators notifying at the same moment all handed the same number out twice, and an incident notified for an entity not yet registered was always numbered 0001. References are now drawn at random and uniqueness is enforced by the database. Existing duplicates are freed by a migration: the earliest incident of each pair keeps the reference its operator already received and the later ones continue the series
- A question conditioned on an answer of a multiple-choice question is displayed again when that answer is selected. django-bootstrap5 26.3 rewrote the template it renders multiple-choice widgets with and stopped emitting the attributes of the widget itself, which is where the map naming the question each answer opens was published, so the map no longer reached the page and the question stayed hidden whatever was selected. The mark now sits on the answer input, and such a widget is rendered from a template held in this project, so the markup of a later release cannot drop it again. Single-option questions were unaffected
- A mandatory conditional question no longer blocks the notification form. The question is rendered hidden until its trigger answer is selected, and a hidden control carrying the HTML5 `required` attribute makes a browser refuse the submit without reporting anything, while the server-side "This field is required" error was rendered inside the hidden wrapper — leaving the Next button doing nothing with no message on screen. The combination was rejected in the admin but a sector regulation configuration import could still create it
- Company selection now returns the user to the page they originally asked for instead of always landing on the home page
- The email announcing that a report status changed is now sent after the new status is saved, so it no longer announces a change while quoting the previous status, and is not sent at all if the save fails (#856)
- An email sent for an incident whose latest report carries no timeline no longer fails: `#INCIDENT_DETECTION_DATE#` falls back to the detection date of the incident and `#INCIDENT_STARTING_DATE#` renders empty (#856)
- Incident export: a report shared by several incident workflows is now offered under each of them. The report list only carried one workflow id per report, so the report was hidden for every other workflow it belongs to
- Removed the unrelated `parler` dependency (a Parler social-network API client, not part of `django-parler`). Both distributions install a `parler/__init__.py`, and the wrong one was shadowing `django-parler`'s, so every Django and Celery process started by globally suppressing urllib3 `HTTPWarning` — including the warning raised for unverified HTTPS requests
- `requests` is now declared explicitly: `governanceplatform/rt.py` imports it directly but it was only installed as a transitive dependency of the removed `parler` package
- Sector regulation configuration import with `--reuse` now recognises a report whose categories sit at the same position as another report's. Category options carry no link back to the report they belong to, so they were matched on category and position alone and resolved to another report's rows, which made the report look different and duplicated it along with all of its questions. A report that is created is now given its own category options instead of sharing another report's (#826)
- Opening the timeline step of an incident report no longer fails when the previous report has no timeline. The migration that moved the timeline from the incident to the report assigned every timeline it created to the latest report, so on incidents that already existed all the earlier reports were left without one, and the comparison with the previous report raised an error instead of simply reporting no change (#871)
- Reports left without a timeline by that migration are backfilled with a copy of their incident's latest report timeline (#871)
- Deleting an incident report, including through the cascade from its incident and from the retention cleanup, now also deletes its timeline. The incident dates of a deleted incident were staying in the database, and the timelines already stranded that way are cleared (#871)
- An account an operator administrator creates with "Create this user as an administrator" ticked is now given the operator administrator role. The link to the company was flagged as administrator, so the Users list showed the account as one, but the account itself was left with the permissions of a plain operator user and no access to the administration interface. The role is assigned when the link to the company is saved, and the link was being created in a way that skipped that step (#786)

## [0.5.17] - 2026-08-04

### Added

- Changes since the previous incident report are highlighted for the reviewer: modified steps are marked in the wizard navigation, and a "View previous version" button opens a modal with the previous answer, including for conditional questions (#585)
- Export and import of a full incident workflow configuration — regulations, reports and questions, plus any missing sectors — as sysadmin commands (#826)

### Fixed

- Text field content is now autosaved for the operator during a declaration (#829)
- Review status colour no longer disappears after an autosave (#828)
- Conditional question content from the previous report is now inherited in the following report (#831)
- Password reset email now actually sent after incident user creation; the reset form no longer tries to re-validate the already-consumed registration captcha (#832)

### Changed

- Attaching a user to an incident no longer bumps the incident's last-update timestamp (#837)

## [0.5.16] - 2026-07-06

### Added

- Conditional question options in incident notification forms: questions can now trigger/hide other question options based on the selected answer, with full history tracking via `ConditionalQuestionOptionsHistory` (#802)
- RT connection test button and view for ObserverAdmin, mirroring the existing operator/regulator RT check (#783)
- Temporary storage for regulator's comments in `WorkflowWizardView` until form submission (#812)
- Autosave functionality for regulator's comment date in `WorkflowWizardView` (#820)

### Fixed

- RT URL encoding in `check_rt_config` to correctly handle special characters (#783)
- Permission check added to `test_rt_connection_view` to return 404 if the user lacks change permission
- `ReportLog` text now set in the application's default language, independent of the acting user's language (#803)
- User session population migration now handles non-existing user IDs gracefully
- Email addresses now base64-encoded to fix delivery with some webmail providers (#818)
- Labels and conditions updated for `IncidentStatusForm` fields, including `is_significative_impact` (#819)

### Changed

- `django-parler` dependency switched from a Git-based reference to the published `>=2.4,<3` release constraint
- Redis Docker image upgraded from `7-alpine` to `8-alpine`
- `UserAdmin` form handling refactored to support the `change` parameter and adjusted fieldsets for `OperatorAdmin` (#798)
- GitHub Actions workflows, docs, and scripts updated to reference `main` instead of `master`
- Routine dependency updates (`poetry.lock`, `package-lock.json`, `docs/requirements-app.txt`)

---

## [0.5.15] - 2026-06-08

### Fixed

- `force_logout_user` O(N) session-table scan replaced by a single indexed query via a custom `UserSession` model with a `user` FK column (#758)
- Operator logs now only show operator activity, excluding regulator and observer actions (#791)
- Operator user is now directly approved when created by operator admin (#785)
- Workflow "Save as New" content is now pre-configured correctly (#778)
- 500 error when creating a new user (#771)

### Added

- `pytest-cov` dev dependency; coverage collection enabled for `governanceplatform` and `incidents` apps
- CI coverage XML report artifact upload in `pytest.yml`
- `detect-private-key` pre-commit hook to block accidental credential commits
- Possibility to format frontend text in incident notification (#638)
- Function to prevent the use of old regulations (#767)
- Option to make a new user an admin when created by an operator admin (#786)
- Sector assignment for observer users (#689)
- Accessibility declaration updated from 22/05/2026 (#795)

### Changed

- `pytest.ini`: `addopts` now includes `--cov` flags for automatic coverage reporting on every test run
- `pytest.yml` CI: enforces 50% coverage floor (`--cov-fail-under=50`) and uploads `coverage.xml` artifact
- `pythonapp.yml` CI: bumped `actions/checkout@v1` → `@v4` to match other workflows
- `.gitignore`: added `.claude/`, `.env*`, `*.pem`, `*.key`, `credentials.json`, `secrets.toml`
- An operator no longer sees all companies in which a user is configured (#792)
- Repository renamed to `SERIMA`; references updated in Docker Compose, local Git configuration, and website links (#779)
- Code review with Claude AI (#761)

---

## [0.5.14] - 2026-05-08

### Added

- Chrome runtime shared libraries in Docker image required by kaleido v1 for static image export (#679)
- Django 6 upgrade with custom django-parler fork
- Enhanced sectors filter in incident notifications (#670)
- Impacts choices in incident export (#677)
- Permission centralisation in `permission.py` (#646)
- `get_sectors_grouped` helper
- `django.contrib.postgres` added to INSTALLED_APPS (#635)
- Sectors readonly field for OperatorAdmin in CompanyAdmin
- User deactivation via signals and improved user validation decorator (#646)
- Bootstrap version update in governance settings

### Fixed

- Code review (#745)
- `plotly_get_chrome` now runs non-interactively during Docker build to avoid `EOFError` (#679)
- Email formatting: markdown and sanitization steps now correctly scoped inside the per-language conditional block in `render_to_string_multi_languages` (#668)

### Changed

- `cryptography` updated from 46.x to 47.x (#679)
- `kaleido` updated from 0.2.1 to 1.2.0; Chrome must now be installed explicitly (#679)
- `pyproject.toml` migrated to Poetry 2.0 / PEP 621: metadata moved to `[project]` table, dependencies converted to PEP 508 syntax, `poetry-core>=2.0.0` pinned in `[build-system]`
- `gunicorn` moved from a standalone Dockerfile `pip install` step into `pyproject.toml` dependencies, tracked in `poetry.lock` (#686)
- `COPYING` renamed to `LICENSE`; `[project.license]` updated to SPDX expression format with `license-files` reference
- Superuser access restricted in `RestrictViewsMiddleware` (#646)
- Removed 'delete' permission for 'company' in RegulatorUser group (#646)
- Permissions cleanup: consolidated controls into `permission.py` (#646)
- `log_action` function fixed for Django 6 compatibility (#635)

---

## [0.5.13] - 2026-03-26

### Added

- Dokploy docker-compose deployment support
- `img` tag support with `alt`, `src`, and `width` attributes in admin rich text (#604)
- Sectors field on company for reporting (#639)

### Changed

- Excluded sectors without children from choice list for operators
- Dependency updates

---

## [0.5.12] - 2026-02-25

### Added

- Honeypot captcha on password reset form (#617)
- Full IP-based validator with migration (#617)
- Captcha field in password reset and signup forms (#617)
- Optional SMTP authentication settings
- Role tag display in incident logs (#600)
- Simplified incident log creation logic (#600)

### Fixed

- Translation placeholders in validator admin (#621)
- OTP debug mode: bypass OTP setup for new users, preserve for existing ones (#664, #665)

### Changed

- Docker base image upgraded to Python 3.12
- 2FA reset rules updated for RegulatorUser (#577)
- HOME environment variable set for `www-data` in Docker

---

## [0.5.11] - 2026-01-26

### Added

- Filter by regulator on incident list for RegulatorUser (#603)

### Fixed

- HTTP error response status codes in access log and export views (#603)
- Escaped and handled `None` values in incident workflow comments
- Modal error response format (#603)

### Changed

- Removed function to assign sector to operators (#593)
- `gettext_lazy` used throughout admin display decorators for translations (#586)

---

## [0.5.10] - 2025-12-09

### Added

- Multilingual email content support (#533)
- Configuration variables view (#543)
- `onchange` classes on review status form (#557)

### Fixed

- RegulatorAdmin 2FA reset rules (#550)
- Prevent RegulatorUser from seeing ObserverUser and resetting 2FA (#550)
- Celery task running (#542)

### Changed

- Script to delete incident users and remove debug traces (#542)

---

## [0.5.9] - 2025-11-12

### Added

- Incident export with file format selection (CSV, XLSX) (#441)
- XLSX export format support via openpyxl (#441)
- Email notification for PlatformAdmin on mass incident export (#441)
- `sectorregulation` field in incident export (#441)

### Fixed

- Question duplication in admin: appends `(copy)` to unique fields (#522)
- `Functionality` choices use a callable to fix dynamic choices in migrations

### Changed

- Removed `sectors` field from `CompanyUser` model; factorised operator permission helpers (#487)

---

## [0.5.8] - 2025-10-14

### Added

- Search field for Governance module (#448)
- Sort on all model fields in Governance module (#448)
- Status log entry created when report status changes (#449)

### Fixed

- `maxDate` format in Dominus date widget (#468)
- PlatformAdmin redirection to admin page on login
- PDF filename timestamp format (#500)
- Report status limited to valid choices with default (#499)
- Redirect to first report when only one unique sector regulation (#501)

---

## [0.5.7] - 2025-09-15

### Added

- Cookies policy and sitemap views (#454)
- Sitemap includes home, account, and notification URLs (#454)
- Custom authentication form with enhanced login validation and inactive user handling (#461)

### Fixed

- Incident user validation in `CompanyUser` model (#459)
- Email address normalised (lowercased) on registration (#460)
- Incident attached to first approved company when user linked to several (#469)
- Only approved companies proposed in company selector (#469)

### Changed

- Incident delta calculated from detection date on incident only

---

## [0.5.6] - 2025-08-28

### Added

- `min_date` support in `TempusDominusV6Widget` (#183)
- Timeline form pre-filled with data from previous report (#183)

### Fixed

- Incident date handling in PDF report generation (#183)
- Date validation in `IncidenteDateForm` (#183)
- Resolution date conversion for report timeline (#183)

---

## [0.5.5] - 2025-06-24

### Added

- Celery async task queue with Redis broker
- Docker volumes for `shared_dir` and theme for Celery workers
- `update_group_permissions` command run at Docker startup
- Debug toolbar conditionally loaded via environment variable
- `poetry-plugin-export` added to pre-commit configuration

### Fixed

- Incident report limit check logic and datetime field warnings

### Changed

- Update script uses `APP_TAG` and `THEME_TAG` variables for clearer deployment
- Cronjob and `update_all_group_permissions` script replaced by Docker startup command

---

## [0.5.4] - 2025-04-24

### Added

- `FROM` field in configuration for contact form sender address

---

## [0.5.3] - 2025-04-23

### Fixed

- Form attributes for `QuestionForm` with multiple-choice questions (#326)
- Reply-to header added to contact form emails

---

## [0.5.2] - 2025-04-16

### Added

- Method to retrieve sectors that have no children

### Fixed

- `EMAIL_FOR_CONTACT` now reads `contact_email` from `REGULATOR_CONTACT` config
- `PUBLIC_URL` and `SITE_NAME` read from environment variables in dev config

---

## [0.3.9] - 2025-01-08

### Fixed

- Admin queryset limitation removed for new question categories (#260)

---

## [0.3.8] - 2025-01-06

### Fixed

- Set correct permission when PlatformAdmin creates a user (#259)

---

## [0.3.7] - 2025-01-03

### Changed

- Theme update

---

## [0.3.6] - 2025-01-02

### Added

- Docker deployment with `docker-compose` and Gunicorn production setup
- Docker cron script for scheduled tasks
- GitHub Actions Docker build and push workflow
- `APP_VERSION` injected at Docker build time
- Bind address configurable via environment variable

---

## [0.3.5] - 2024-12-19

### Added

- Tag selection in the `update.sh` deployment script

---

## [0.3.4] - 2024-12-18

### Fixed

- Incident table filter now persists sector choices in session (#250)
- Initial values correctly selected in dropdown checkboxes (#249)
- `CompanyUser` existence checked before saving to avoid errors (#246)

---

## [0.3.3] - 2024-12-17

### Changed

- Translation updates (BE, FR, NL)

---

## [0.3.2] - 2024-12-05

### Added

- Debug toolbar documentation
- Documentation updates and fixes

---

## [0.3.1] - 2024-11-27

### Added

- Timeline section for reports in PDF output

### Fixed

- Password minimum length enforced to 12 characters (#231)
- CSRF cookie age configured
- PDF and incident list renamed for clarity (#230)

---

## [0.3.0] - 2024-11-22

### Added

- Message reminder mixin for unsaved changes (#229)

### Fixed

- Multiple UI and logic issues (#225–#228)
- `entity_categories` field set to readonly for non-RegulatorUser roles
- Incidents queryset ordered consistently

---

## [0.2.9] - 2024-11-13

### Added

- Security objectives app (`securityobjectives`)
- Log entry created when an operator reads a comment in security objectives

---

## [0.2.8] - 2024-10-29

### Fixed

- Category and question option ordering in admin
- New report no longer shows all categories (only applicable ones)
- `QuestionCategoryOptions` model: removed unnecessary `report` foreign key

---

## [0.2.7] - 2024-10-10

### Added

- Check preventing deletion of a workflow that is in use (#211)

### Fixed

- Answer rendering for RL questions in PDF
- Various queryset and form ID fixes

---

## [0.2.6] - 2024-09-19

### Added

- Impact ordering in reports (#190)

### Fixed

- Operators and regulators now share the same incident history view (#184)

---

## [0.2.5] - 2024-09-04

### Fixed

- Language translation issues (#172)
- Observer inline queryset in admin

### Changed

- Import/export disabled for certain models (#171)
- Removed `receive_all_incident` field from regulator

---

## [0.2.4] - 2024-08-13

### Added

- `pytz` timezone library dependency

### Fixed

- Database migration errors on clean database

---

## [0.2.3] - 2024-08-05

### Fixed

- Base URL path for WeasyPrint PDF report generation

---

## [0.2.2] - 2024-05-30

### Fixed

- Security vulnerability (#154)
- CodeQL-reported security issue (CVE-2023-32681 / GHSA-j8r2-6x86-q33q in `requests`)

---

## [0.2.1] - 2024-05-30

### Added

- Incident list view for RegulatorUser
- Import/export for questions, predefined answers, and question categories
- Documentation for question import/export and user interface

### Fixed

- Email template import issue
- Sector choice list in impacts

---

## [0.2.0] - 2024-04-10

### Added

- Improved incident list layout with clear visual separation

### Fixed

- Translation issues in `globals.py` (#140)
- User rights retained when companies are still linked (#119)

---

## [0.1.12] - 2024-04-03

### Changed

- Light theme is now the default

### Fixed

- Significant impact flag not properly set to `false`

---

## [0.1.11] - 2024-04-03

### Added

- Default timezone set to `Europe/Paris`

### Fixed

- RegulatorUser unable to access PDF and incident history
- RegulatorUser unable to modify status, significant impact, and incident ID

---

## [0.1.10] - 2024-04-03

### Fixed

- RegulatorUser unable to access an incident
- Model choices field accepts only valid two-item iterables

---

## [0.1.9] - 2024-04-03

### Changed

- Release bump

---

## [0.1.7] - 2024-04-03

### Fixed

- Issue when a user is linked to multiple sectors within a company

---

## [0.1.6] - 2024-03-27

### Added

- PlatformAdmin can now create PlatformAdmin, CertUser, and RegulatorUser accounts (#52)
- Documentation: Django Sites configuration, email notifications, admin panel screenshots

### Fixed

- Sector query limited to sectors covered by `SectorRegulations`
- Notification date typo
- Incident starting date handling when null
- Workflow save when detection date is missing from form

---

## [0.1.5] - 2024-03-20

### Changed

- Release bump

---

## [0.1.4] - 2024-02-26

### Added

- Incident list view for CERT users (#105)
- Security enforcement on workflow editing
- Access check before `create_workflow`

### Fixed

- OperatorAdmin view and queryset (#118)
- CERT and RegulatorUser role separation (#105)

---

## [0.1.3] - 2024-02-09

### Added

- Timeline section in each report
- Incident history column in operator incident list (#100)
- Regulation filter for impacts
- Impact ordering in incident reports (#93)

### Fixed

- Various sector and company selection issues

---

## [0.1.2] - 2024-02-01

### Added

- Pagination on operator incident list
- Impacts displayed grouped by sector (#99)

### Fixed

- CL/RL question handling
- Pagination on regulator incident list (#90)

---

## [0.1.1] - 2024-01-26

### Added

- First draft for incident history in regulator view
- Operator incident list with filters and sort (#88)

### Fixed

- Company deletion prevented when users are attached (#73)
- Sector creation and edit issues
- Sector fetching with multilingual support (#88)

---

## [0.1.0] - 2023-09-14

### Added

- Initial release of the SERIMA governance platform
- User management with PlatformAdmin, RegulatorAdmin, RegulatorUser, OperatorAdmin, OperatorUser, and ObserverUser roles
- Incident notification workflow with multi-step reports
- Two-factor authentication (TOTP via `django-otp`)
- Multilingual support (EN, FR, NL, DE) via `django-parler`
- REST API (feature-flagged) via Django REST Framework
- PDF report generation via WeasyPrint
- Admin site with import/export capabilities
- Email notifications for incident events
- Bootstrap 5 frontend

[0.6.2]: https://github.com/informed-governance-project/SERIMA/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/informed-governance-project/SERIMA/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.18...v0.6.0
[0.5.18]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.17...v0.5.18
[0.5.17]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.16...v0.5.17
[0.5.16]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.15...v0.5.16
[0.5.15]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.14...v0.5.15
[0.5.14]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.13...v0.5.14
[0.5.13]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.12...v0.5.13
[0.5.12]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.11...v0.5.12
[0.5.11]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.10...v0.5.11
[0.5.10]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.9...v0.5.10
[0.5.9]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.8...v0.5.9
[0.5.8]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.7...v0.5.8
[0.5.7]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.6...v0.5.7
[0.5.6]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.5...v0.5.6
[0.5.5]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/informed-governance-project/SERIMA/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.9...v0.5.2
[0.3.9]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.8...v0.3.9
[0.3.8]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.7...v0.3.8
[0.3.7]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.6...v0.3.7
[0.3.6]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.5...v0.3.6
[0.3.5]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.4...v0.3.5
[0.3.4]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/informed-governance-project/SERIMA/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.9...v0.3.0
[0.2.9]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.8...v0.2.9
[0.2.8]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.7...v0.2.8
[0.2.7]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.6...v0.2.7
[0.2.6]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.5...v0.2.6
[0.2.5]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.4...v0.2.5
[0.2.4]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/informed-governance-project/SERIMA/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.12...v0.2.0
[0.1.12]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.11...v0.1.12
[0.1.11]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.10...v0.1.11
[0.1.10]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.9...v0.1.10
[0.1.9]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.7...v0.1.9
[0.1.7]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.6...v0.1.7
[0.1.6]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.5...v0.1.6
[0.1.5]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.4...v0.1.5
[0.1.4]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/informed-governance-project/SERIMA/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/informed-governance-project/SERIMA/releases/tag/v0.1.0
