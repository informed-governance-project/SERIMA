The homepage
------------

Before you log in, the homepage shows a card for each module that a new account can use, with
**Access module**: it opens the login form, then that module's dashboard, after the steps login may ask for (choosing your
operator, and for Self-registration, confirming the company). If your account cannot use that module, you land on your homepage instead. **Login** and **Create account** sit in the header, at the top right.
Which modules appear follows the platform administrator's settings (see :ref:`functionalities`).

Once logged in, the homepage shows a card for each module your account can use, with **Go to dashboard**.
If your account can use a single module, the platform opens it directly instead.

Operators whose role has access to **Self-registration** open it from the homepage after login,
beside **Incident notification**.
**Go to dashboard** on its card first opens the **Confirm company** dialog, which asks whether you are working for the operator selected
at login. Choose **Yes, continue for** that operator to work on its procedures, or **No, I want to access the
module for another company** for a new subsidiary or an external company. Procedures started this way are
linked to no operator, as for an account that belongs to no operator: only you see them, every published
procedure is offered, and the entity name and registered address are left empty. Accounts that belong to
no operator skip this step. If you reach the module another way without having confirmed during the
session, the homepage opens the dialog first.
Use **Overview** to return to the dashboard. **New procedure** opens a dialog where you choose a
regulation and then one of its available procedures. The dialog lists regulations with at least
one active, published template applicable to the operator's sectors. **Start procedure** creates
a draft linked to the active operator and opens the questionnaire. The entity name and registered
address come from that operator's record. When a questionnaire field has known values, select the
warning icon to see answers previously submitted in other registrations for the same operator,
including under the same regulation.
Only questions that allow autofill in both forms are eligible. Click **Use** to copy a value and
see its source reference below the field. You can also enter or edit a value yourself. The
questionnaire highlights empty required fields and counts how many remain on the current page.

The dashboard lists the latest version of each procedure
and lets you search by reference, procedure, regulator or regulation. Open the **Filter** dialog to narrow
the list by regulation, last submission date, one or more statuses, sector and regulator. The date
filter uses the most recent submission of any version of the procedure for its regulation.
Procedures with no submission date are excluded when a date filter is active. Click **Search**
to apply the filter, or **Reset** to clear it and the search. While a filter or a search is applied, the
**Filter** button shows the label **(Active)**. Click a column header to sort the list by that column; click it
again to reverse the order, and a third time to return to the default order. The filter, the sort order and the
number of entries per page are saved in your account and still apply after you log out and back in; the search
is kept only until you log out.
Use **AZ** to open the status legend.
The trash icon opens a confirmation dialog for an unsubmitted procedure with no saved answers,
including the draft of a new version of a submitted procedure. Select **Delete** to confirm or
**Cancel** to keep the draft. Deleting a new version's draft keeps the submitted versions.

.. _sr-dashboard-reminders:

.. note::

   When an approved registration needs a periodic update, the dashboard shows the
   deadline and turns orange (**Update required**) at the first reminder. After
   the deadline it turns red (**Update overdue**). For corrections, **Revision required**
   becomes **Revision overdue** after the date set by the regulator. Depending on your
   role and the configured schedule, you may also receive an email.

   Starting a draft keeps the alert visible. Submit the new version to stop reminders
   for the previous one. Approval starts a new update period.

The procedure's pages appear in the step menu after **Procedure information**. Use **Previous**, **Next**
or a link to a step you have already reached to review or change your answers. Each data page checks
its required fields before you can continue. Each repeating group shows how many entries have an answer
out of the maximum allowed. When a repeating group contains another group, use **Add entry** or **Remove**
inside the parent entry you want to change. For example, each company can have its own list of contacts.
Removing a company also removes its contacts from that draft.
Use the calendar to select a date. You can select several countries or regions in each dropdown.
For other choice questions, select one radio button or tick one or more checkboxes, as shown on the form.
**Cancel** discards the draft and its answers and returns to
the dashboard; the procedure's submitted versions are kept. **Confirmation**
shows the answers in expandable, read-only sections. Confirm that the information is accurate and
complete before using **Submit procedure**, or **Next** if a signature is required. **Submit procedure**
saves the answers and returns you to the dashboard, where the procedure appears as **Under review**.
Signing is not yet available. Until you submit, answers stay in the open wizard and reopening
the draft starts a fresh questionnaire.

To revise a submitted procedure, click the pencil icon in its **Actions** column: it starts a new version.
For a draft, the pencil icon reopens the draft.
The new draft keeps the procedure reference and starts with the latest submitted answers.
You can have one draft per procedure. **Version control**, in the **More options** menu (the three-dot icon), opens a dialog listing past
submissions. Open a version to read its answers and regulator feedback. **Close** returns to the dashboard.

Open **More options** > **Access Log** on a procedure to see actions across its versions.
You see the activity of the confirmed operator, or only your own actions for a procedure filed without
a linked operator. Regulator activity is hidden. **Date** shows when the action took place.
**Version submitted at** shows the submission date for that version. A dash marks an action on a
draft or a download of the full history.

Operators and regulators can select **Download PDF report** on a dashboard row to download all
submissions for that reference, newest first. The report includes the answers, decision, feedback
and any deregistration requests or decisions for each version. Drafts are excluded, even when the
latest version is a draft. To download just one submission, open **Version control** and select
the PDF icon next to that submission. The download starts when the report is ready.

Parts of the homepage
~~~~~~~~~~~~~~~~~~~~~

On the homepage, you will find the following main functionalities (as numbered in the screenshot below):

.. figure:: /_static/images/getting-started/homepage-01.png
   :alt: Homepage with its parts numbered from 1 to 7
   :target: ../_static/images/getting-started/homepage-01.png

1. **SERIMA Home button**: Use this button in the top-left corner to come back to the homepage at any time.
2. **Settings**: This option takes you to the settings page. The content of the Settings page may vary depending on the type of user
   account you are logged in with. See :doc:`/administration/index`.
3. **Account menu**: Use the downward-pointing arrow next to your name to open the drop-down menu.
   What each role can do is described in :doc:`roles-and-permissions`.

   .. figure:: /_static/images/getting-started/homepage-02.png
      :alt: Account menu open, with the Account, Security, Password and Log out entries
      :target: ../_static/images/getting-started/homepage-02.png

   - **Account**: By selecting the **Account** option, you can manage your account.
     You may change your first name, last name, and phone number.
     Your email address is your login and cannot be changed here: ask your administrator. You then receive
     a link at the new address to set a new password, and set up two-factor authentication again.
     To proceed, you will need to log in again and provide a token to access the **Account Management** screen.

     .. figure:: /_static/images/getting-started/homepage-03.png
        :alt: Account management form with the first name, last name and phone number
        :target: ../_static/images/getting-started/homepage-03.png

   - **Security**: The Security menu takes you to the Account Security screen,
     where you can generate backup tokens for account access and enable or disable
     two-factor authentication (see :doc:`enable-2fa`).

     .. warning::

        Two-factor authentication is mandatory. If you disable it, you cannot use the platform
        until you enable it again.

   - **Password**: If you select the **Password** menu, you will need to log in again and provide your token to access the **Change Password** screen.
     There, you can update your password. You must enter your current password and then type your new password twice
     (it must follow the :ref:`password requirements <password-requirements>`).

     .. figure:: /_static/images/getting-started/homepage-04.png
        :alt: Change password form with the old password, new password and confirmation fields and the password rules
        :target: ../_static/images/getting-started/homepage-04.png

   - **API keys**: Shown only when the platform's read-only API is enabled and your role may use it
     (see :ref:`platform-api-access`). There you create the personal keys that let your own scripts or tools read
     the data you can see on the web, and revoke them. A new key is displayed only once, when it is created:
     copy it straight away. See :doc:`/technical/api`.

   - **Log out**: Use this link to log out of the application. In case you are not active, the system will log you out for security reasons.

4. **Contact**: Click the envelope icon to open the Contact form, through which you can send a message to the platform's support team.

   .. figure:: /_static/images/getting-started/homepage-05.png
      :alt: Contact form with the account details filled in, the message field and the platform's address
      :target: ../_static/images/getting-started/homepage-05.png

5. **Language selector**: In the top right-hand corner, you can switch between English (**EN**), French (**FR**), Dutch (**NL**), and German (**DE**).
6. **Incident notification**: Use this module to report cybersecurity incidents to the competent authority (see :doc:`/incident-notification/index`).
7. **Security objectives**: A self-assessment module to fulfill security objectives evaluation and provide evidence for security measures in place
   (see :doc:`/security-objectives/index`).

.. note::

   The modules shown depend on your role and on the modules the platform administrator has switched on.
   For a regulator user, security objectives, reporting and self-registration must also be enabled for their regulator;
   incident notification needs no regulator setting.

.. _module-selector:

Module selector
~~~~~~~~~~~~~~~

Once you are away from the homepage, the cards are replaced by a **module selector** next to the SERIMA Home button.
Click it to open a dropdown menu listing the modules available to you, and switch to another one without going back to the homepage.

.. figure:: /_static/images/getting-started/homepage-06.png
   :alt: Module selector open on the incident notification module
   :target: ../_static/images/getting-started/homepage-06.png

Staying logged in
~~~~~~~~~~~~~~~~~

- **Pages that ask you to log in again**: opening **Account**, **Password**, or the backup tokens and two-factor settings
  under **Security** logs you out and asks you to log in again first, so that nobody can change them on an unattended session.
- **Inactivity**: after a period without activity, set by your platform, you are logged out and asked to log in again.
- **Terms of service**: the platform asks you to accept its terms of service at your first login,
  and again once your last acceptance is older than the period set by your platform (usually a year).
