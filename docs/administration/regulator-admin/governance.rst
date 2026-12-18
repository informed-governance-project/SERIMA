Governance
----------

The **Governance** section of the console is where you manage your regulator, its accounts, the sectors and
the operators. For a regulator administrator, it lists:

- **Regulators**, **Users**, **Sectors** and **Operators**, which you can change, as described on this page;
- **Entity categories**, **Functionalities**, **Observers** and **Regulations**, set up by the platform administrator,
  which you can only view (see `Read-only items`_).

The lists, forms, language tabs and the icons beside the drop-downs work as described in
:doc:`/administration/platform-admin/governance`.

When the platform administrator enables **Self-registration** for your role and regulator, its menu link
opens the regulator dashboard. It shows the latest visible procedures for your regulator, with
search, filters, sortable columns and pages; the gear icon beside **Actions** chooses the columns shown. As on the
operator dashboard, the filter, the sort order, the hidden columns and the number of entries per page are saved in
your account; the search and the selected status group are kept until you log out. Open an **Under review** procedure and select a questionnaire tab to read the submitted answers.
On the **Confirmation** tab, select **Passed** or **Revision required** and add a review comment if needed.
**Revision required** requires a deadline. Use **Submit review** to save the decision and update the status.
The dashboard shows the latest submitted version of each procedure. Use **More options** (the three-dot icon) and then **Version control**
to read older submissions and their regulator feedback. When a new version is submitted, any earlier version
can be opened from this history in read-only mode.

Use **More options** > **Access Log** to see your regulator’s activity across the submitted versions
of a procedure, including reads, downloads, decisions and register changes. The log hides applicant
activity. **Date** shows when the action took place and **Version submitted at** identifies the submission.
A download of the full history has a dash in that column.

On the dashboard, **Export**, in the Self-registration menu bar, opens a window where you choose the **Regulation**,
the **Status** of the procedures to include (all are selected at first) and the **File format**, Excel (``.xlsx``)
or CSV (``.csv``), and click **Export** to download it. The file lists each procedure of that regulation with one of
these statuses once, at its latest submitted version, most recent first, with its status, creation
date, operator, regulation and reference. The search and filters of the dashboard do not apply to it.
When a procedure has **Passed**, its **Confirmation** tab also shows **Register population**: one row per register
column, with the operator's **Submitted** answer and the **Register value** to save, which you can correct.
**Save to register** adds the operator to the register, or replaces the version shown there, and is then greyed
out until the next passed version. A corrected value shows *Edited by* with the name and date, and is offered again
for the next version as long as the operator's answer to that field has not changed. Saving is always your decision:
a passed procedure does not enter the register on its own.
**Register data** lists the operators saved to the register. Choose a **Register** and click **Show**: the
list groups the editions of each regulation, each edition has its own register, and the current one opens first.
The heading names the register shown.
As on the dashboard, search the register values, use **Filter** to keep the entries last updated or created
before or after a date, click a column header to sort, and use the gear icon beside **Actions** to choose the
columns shown. The filter, the sort order, the hidden columns and the number of entries per page are saved in your
account; the search is kept until you log out.
On **Register data**, **Export** in the menu bar opens a window where you choose the **Register**, its **Form version**
and the **File format**, Excel (``.xlsx``) or CSV (``.csv``), and click **Export** to download it. The window opens on
the register you last looked at. The file holds every entry of that register, most recently updated first, with all
its columns: the search, filter, sort and hidden columns of the **Register data** page do not apply to it.
Choose the columns in **Register configurations**, in the Self-registration administration section. Open a template,
and in **Register columns** pick a question of its pages for each column, its **Position**, and an optional
**Label** shown as the column header instead of the question. The register shows **Last update** and **Creation date**
first, then each column in **Position** order. You can change the columns of a published template;
questions inside a repeatable group cannot be columns.
Use **Settings** to reach the Self-registration administration section. Each **Template** has its own
regulatory scope and questionnaire. Choose the
regulator and regulation when creating it. The **Creation date** and **Last update** are set automatically, and
**Last update** identifies the edition. Enter the initial delay in days and, when applicable, a periodic update interval.
Use the two lists in **Sectors** to move sectors between the available and selected lists.
Select a draft in the template list and use **Publish procedure**. Use **Archive procedure** on the published
template before publishing another one for the same regulator and regulation.

When creating or editing a draft **Template**, use **Add another page** in **Pages**. In the **Page** field,
choose a reusable page or use **Add another page** in the field's context menu. Set its position in the template.
Use **Change selected page** or **View selected page** in the same menu to edit or view its reusable definition.
Changes to that definition apply to all templates using the page.
In **Page contents**, choose either a question
or a group on each row and use **Position** to order them together. For individual questions, set whether responses
are required, eligible for autofill, or visible to observers or the public.

Add **Answer choices** on the question form. Only administrators of the owning regulator can change a question
and its choices, and questions used in published or archived forms are locked for editing. Use **Save as new**
to copy any question in the catalogue to a regulator you administer. This copies the saved translations and choices.

Create a group in **Question groups** and set its minimum and maximum occurrences. A minimum of zero makes the group
optional. Save the group and continue editing to add and order its questions. Then select the group in **Page contents**.
Each group can be placed once. After saving the template, use **Edit group** on its row to open the group's question settings.
In **Group contents**, choose a question or a subgroup on each row and set its position. A subgroup can contain
questions. Its minimum and maximum apply to each entry of the parent group separately. For example, each declared
company can have between one and five points of contact. Make at least one question required in each group if
every entry should have an answer saved, such as the company name and the contact's email.

To configure conditional display, tick **Conditional display** on the question or group to reveal and save the
template. Use **Add a conditional question to this procedure**, then select the conditional item, the trigger question
and its answer choice. Only drafts with conditional items are available. The trigger list is restricted to the same
page as the selected conditional item. The trigger must be an unconditional single- or
multiple-choice question, including variants with comments. A trigger inside a repeatable group can reveal a question
or a subgroup in that same occurrence. As in Incident Notification, each trigger answer can reveal one item.
In **Conditional questions**, use **Delete rule** on a draft rule and confirm the deletion. To show its target
unconditionally, also clear **Conditional display** on the target after removing any other rules that target it.
The same category can be selected in several templates. Each template has its own page order and question placements.
Use the inline delete controls to remove pages or question placements from a draft. Catalog definitions stay available.
The **Pages in template** and **Question orders** lists are managed from the template form.
During initial configuration, regulator administrators may delete their own templates, reusable pages and
questions. The confirmation lists the dependent
records that will be removed. Editing the questionnaire on a published or archived version remains disabled.
Use the checkboxes on any Self-registration list to select records, then choose **Delete selected** in the action
menu. The confirmation page shows the related records and applies the same deletion permissions as the individual form.

.. _regulator-own:

Your regulator
~~~~~~~~~~~~~~

The **Regulators** list shows every regulator of the platform. Click your regulator to change it;
the others open read-only, with their accounts.

The form holds the **Name**, **Full name** and **Description** of your regulator, which can be translated,
its **Country** and **Address**, and its **E-mail address for incident notification**: the shared address that receives
a copy of the emails the platform sends about the incidents and security objectives declarations of your regulator.

.. figure:: /_static/images/administration/regulator-admin/governance-01.png
   :alt: Change Regulator form with the contact fields, and the read-only Functionalities field outlined
   :target: ../../_static/images/administration/regulator-admin/governance-01.png

**Functionalities** lists, read-only, the optional modules the platform administrator has opened to your regulator
(see :ref:`functionalities`). You cannot delete your regulator.

.. _regulator-accounts:

Regulator accounts
~~~~~~~~~~~~~~~~~~

The **Regulator users** section at the bottom of the form of your regulator lists all its accounts,
administrators and users, one card each. The cards are closed: each shows the name of the account, followed by
*Administrator* or by the number of sectors of a regulator user. Click the name or the arrow at the right of a card
to open it; a card you add opens by itself.

.. figure:: /_static/images/administration/regulator-admin/governance-02.png
   :alt: Regulator users section with the cards of an administrator and a regulator user opened, the regulator user's card and the Add another Regulator user link outlined
   :target: ../../_static/images/administration/regulator-admin/governance-02.png

Each card has:

- **User**: the account.
- **Is administrator**: a switch, on for a regulator administrator, off for a regulator user.
  Changing it switches the role of the account and logs it out.
- **Can export incidents**: read-only. The platform administrator grants it, and it applies to administrators only
  (see :ref:`incident-export`).
- **Can export security objectives**: lets the account export the list of security objectives declarations
  (see :doc:`/security-objectives/review-a-declaration`).
- **Sectors**: the sectors a regulator user handles. They see only the incidents and declarations of these sectors,
  the operators in at least one of them and the accounts of those operators.
  Administrators see all the sectors, whatever is chosen here.

.. important::

   A regulator user with no sector chosen sees no incidents, no declarations and no operators.

Add an account
""""""""""""""

1. Click **Add another Regulator user**.
2. Select the account in the **User** drop-down, which lists the active regulator accounts not yet attached to a regulator,
   or open the menu (⋮) beside it and click **Add another User** to create the account in a pop-up, with its **First name**, **Last name**,
   **Email address** and **Phone number**.
3. Turn on **Is administrator** to make it a regulator administrator. Otherwise, choose its **Sectors**.
4. Turn on **Can export security objectives** if the account may export the declarations.
5. Click **Save**.

The new account has no password yet. Its owner chooses one with **Password forgotten?** on the login page
(see :doc:`/getting-started/login`), then sets up two-factor authentication at the first login
(see :doc:`/getting-started/enable-2fa`).

You can also create the account with **Add User** in the **Users** list: it is created as a regulator user
attached to no regulator. Attach it to your regulator as above: the **User** drop-down lists it.

Remove an account
"""""""""""""""""

Click the remove-person icon at the right of the card of the account (tooltip **Remove this account from the
regulator**): the card is covered with **This account will be removed from the regulator when you save. It is not
deleted, but deactivated.**, and **Click to cancel** keeps it. Then click **Save**. The account is deactivated:
its owner can no longer log in.

.. warning::

   Your own account is listed too. Turning off **Is administrator** or removing your own card
   takes away your own access.

.. _regulator-users:

Users
~~~~~

The **Users** list opens on the accounts of your regulator, and the regulator users not attached to any regulator yet.
To see the other accounts you can manage, the operator and incident user accounts, choose a role in **By Roles**
or an operator in **By Operators** under **Filters**, above the list, or search for a name.

The list shows the contact details of each account, its **Regulator**, its **Companies** (operators), its **Roles**,
whether the email address is verified and two-factor authentication is activated, and when the account was created.

.. figure:: /_static/images/administration/regulator-admin/governance-03.png
   :alt: Users list of a regulator administrator with the column headers and the Filters button outlined
   :target: ../../_static/images/administration/regulator-admin/governance-03.png

Click a name to open the account. You can change its contact details and turn off **Active** to deactivate it:
its owner can no longer log in, and it leaves the **Regulator users** section of your regulator. Whether it is
an administrator, what it may export and its sectors are set in that section (see :ref:`regulator-accounts`).
To add back an account you removed or deactivated, turn on its **Active** switch first: the **User** drop-down lists
active accounts only.

.. figure:: /_static/images/administration/regulator-admin/governance-04.png
   :alt: Change User form of a regulator user with the Active box and the Reset 2FA token button outlined
   :target: ../../_static/images/administration/regulator-admin/governance-04.png

The accounts of an operator are attached to it by a regulator user or by its operator administrators
(see :ref:`regulator-user-contacts` and :ref:`operator-admin-users`), not here.

Changing the email address of an account resets its password and two-factor authentication,
as described in :ref:`change-email-address`.

Reset two-factor authentication
"""""""""""""""""""""""""""""""

You can reset the two-factor authentication of the accounts of your regulator, with the **Reset 2FA token** button
or the **Reset 2FA** action, as described in :ref:`platform-users`. You cannot reset it for operator accounts,
nor for your own: use **Account security** in the menu under your name, at the top right of the console.

.. _regulator-delete-account:

Delete an account
"""""""""""""""""

The **Delete** button of an account behaves differently depending on the account:

- for a regulator account, it deletes the account for good if it has never been used, such as one created by
  mistake with **Add User**; otherwise it deactivates the account rather than deleting it, and the message says so;
- for an operator or incident user account, it deletes the account for good, after a confirmation page,
  and records the deletion in the administration log.

.. note::

   **Delete** is offered for an operator or incident user account only if it has never been used: nobody has
   ever logged in with it, its email address was never verified, and it has no two-factor authentication, no API
   key, no change in the console and no data in any module, such as an incident it notified or a declaration it
   submitted. It is meant for accounts created by mistake. The form of any other operator or incident user account
   says why it cannot be deleted: turn off **Active** instead, which keeps its data.
   Regulator users can delete the unused accounts of the operators in their sectors too.

   For a regulator account, **Delete** is not offered once it has log entries, which it has once it has logged in.
   Used or not is judged as for operator accounts.

.. _regulator-sectors:

Sectors
~~~~~~~

The **Sectors** list shows the **Acronym**, **Name** and **Parent Sector** of each sector.

.. figure:: /_static/images/administration/regulator-admin/governance-05.png
   :alt: Sectors list with Sectors selected in the sidebar and the column headers outlined
   :target: ../../_static/images/administration/regulator-admin/governance-05.png

To create one, click **Add Sector**, enter its **Name**, which can be translated, and its **Acronym**,
of up to four characters, and click **Save**. The acronym must be unique among all sectors and sub-sectors,
as the export and import of a workflow find sectors by it: an acronym already in use is refused with
**Sector with this Acronym already exists.**

.. figure:: /_static/images/administration/regulator-admin/governance-06.png
   :alt: Add Sector form with the language tabs and the Name, Parent Sector and Acronym fields
   :target: ../../_static/images/administration/regulator-admin/governance-06.png

To make it a subsector, choose its **Parent Sector**, which lists the sectors that have no parent:
sectors have two levels at most. A sector that has subsectors only groups them: operators, regulator users
and observers are assigned its subsectors, not the sector itself.

.. warning::

   Sectors are shared by every regulator of the platform. Changing or deleting a sector changes or deletes it
   for all of them, and deleting a sector also deletes its subsectors. Read the confirmation page before confirming.

.. _regulator-operators:

Operators
~~~~~~~~~

The **Operators** list shows the **Acronym**, **Name**, **Address**, **Country**, **Email address** and **Phone number**
of each operator. Like sectors, operators are shared by every regulator of the platform.

To create one, click **Add Operator**, then fill in:

- **Contact information**: its **Name**, which must be unique, **Address**, **Country**, **Email address** and **Phone number**.
- **Configuration information**: its **Acronym**, unique, of up to ten characters.
- **Entity categories**: the categories of the operator. The incident rules of the observers refer to them
  (see :ref:`platform-observers`).
- **Sectors**: the sectors the operator is active in. They are also the sectors of all its security objectives
  declarations, which decide the regulator users who see them and the reporting projects they count in.
  A change applies at once to every declaration of the operator, including those already submitted.

Click **Save**.

.. figure:: /_static/images/administration/regulator-admin/governance-07.png
   :alt: Change Operator form with its contact information, acronym, entity categories and sectors
   :target: ../../_static/images/administration/regulator-admin/governance-07.png

The operator then needs its first operator administrator, which a regulator user adds
(see :ref:`regulator-user-contacts`).

.. note::

   A regulator user only sees the operators in at least one of their sectors. An operator with no sector is
   listed for the regulator administrators only: give it its sectors so that the regulator users concerned can
   manage it.

.. note::

   **Delete** is offered for an operator only if it has no account and no data: no incident, no security
   objectives declaration and no reporting data. The form of any other operator says why it cannot be deleted.
   To remove an operator created by mistake, delete its unused accounts first (see :ref:`regulator-delete-account`),
   then the operator; one with data stays.

Read-only items
~~~~~~~~~~~~~~~

The platform administrator sets up the following items; you can open them but not change them:

- **Regulations**: the **Label** of each regulation and its **Regulators**. You build workflows only for the regulations
  of your regulator (see :ref:`platform-regulations`).
- **Functionalities**: the optional modules and the roles that may use them (see :ref:`functionalities`).
- **Entity categories**: the **Code** and **Label** of the categories you assign to operators
  (see :ref:`platform-entity-categories`).
- **Observers**: the name and contact details of each observer, without its accounts or incident rules
  (see :ref:`platform-observers`).
- **Regulators**: the other regulators of the platform and their accounts (see :ref:`platform-regulators`).
