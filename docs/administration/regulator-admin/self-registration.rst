Self-registration
-----------------

Use **Settings → Self-registration** to build the form operators fill in, decide which
answers belong in the register and schedule reminders. To review a submission or save
an operator to the register, open **Self-registration** from the platform menu and
go to :ref:`sr-regulator-dashboard`.

The platform administrator must enable the module for **RegulatorAdmin** and assign
it to your regulator (see :ref:`functionalities`). You can configure forms for the
regulators you administer. Regulator users with module access can review submissions
and manage register entries. Only regulator administrators can configure the forms.

.. contents:: On this page
   :local:
   :depth: 1

Create a draft template
~~~~~~~~~~~~~~~~~~~~~~~

A **template** defines one edition of a questionnaire for a regulator and a regulation.
Each time an operator submits or updates a registration, the platform saves a **version**
under the same procedure reference. These versions keep the original questionnaire
edition, even after you publish a replacement.

#. Open **Templates** and add a template. Choose your **Regulator** and a **Regulation**
   assigned to it. Both become read-only after the first save.
#. Enter a **Name** and **Description**. Use the language tabs for translations.
   The platform sets **Creation date** and **Last update** automatically.
#. In **Sectors**, move the sectors you want to cover to the selected list. A linked
   operator needs at least one matching sector. Leave the list empty to cover all
   operators. Applicants filing without a linked operator see all active, published
   procedures because their sectors are unknown.
#. For recurring registrations, set **Periodic update**. Enter ``365 00:00:00`` for
   365 days from approval. A number alone is interpreted as seconds. Leave the period
   empty for a one-off registration. **Delay (days)** does not set the reminder schedule.
#. Select **Active** if operators should be able to start the procedure once published.
   Save the draft and continue editing to build its pages.

.. important::

   Signing is not yet available. Clear **Signature required** before publishing a
   form that operators need to submit. Otherwise **Next** on the confirmation page
   takes the operator to the signature step and the procedure stays unsubmitted.

Build the questionnaire
~~~~~~~~~~~~~~~~~~~~~~~

Questions and answer choices
````````````````````````````

Open **Questions** to search the catalogue by label or reference. To add a question,
choose its **Owner** and **Question type**, then enter the **Label** and optional
**Help text**. You can ask for text, an integer, an email address, a phone number,
a date, countries or regions, or a selection from predefined choices.

For single- and multiple-choice questions, including the variants with comments,
add a **Label** and **Position** for each row in **Answer choices**. Save translations
for both the question and its choices.

The catalogue includes questions owned by other regulators. To use one in your form,
open it, choose your regulator under **Copy question** and click **Save as new**.
The copy includes the saved translations and choices. You can also use this action to
change the wording of a question already locked by a published or archived edition.
Place the copy in the new draft.

Pages and their contents
````````````````````````

#. In the draft template, click **Add another page** under **Pages**. Set its
   **Position** and select a **Page**. To create a reusable page title and
   description, use **Add another page** in the menu beside the field.
#. Under **Page contents**, select either a **Question** or a **Question group**
   on each row. Both follow the same **Position** sequence. Choose items owned by
   the template's regulator.
#. For individual questions, set **Mandatory**, **Autofill allowed** and the
   visibility options for observers and the public. Autofill can suggest a previous
   answer for the same operator when both forms allow it for that question.
#. Save the draft. To remove an item from the draft, use the delete control on its
   row. The reusable definition stays in the catalogue.

.. note::

   **View selected page** and **Change selected page** open the shared page
   definition. Changing its title or description affects every edition using it,
   including published editions. Create a separate page if only the new draft
   should change. Page order and contents belong to each template.

Repeatable groups
`````````````````

Use **Question groups** when operators may need to enter several sets of answers.
The following example collects up to five contacts per company.

#. Create a *Contacts* group with a minimum of 1 and a maximum of 5 occurrences.
   Save and continue editing. Add the contact name and email questions in
   **Group contents** and set their positions.
#. Create a *Companies* group, save it and add a mandatory company name followed
   by the *Contacts* subgroup. The limit of five contacts applies separately to
   each company. A subgroup can contain questions only.
#. Select *Companies* in **Page contents**. Once the draft is saved, **Edit group**
   opens the group settings from that row.

A minimum of zero makes a group optional. Make at least one question mandatory in
each group if every entry must contain a saved answer. A group can occupy only
one position across pages and parent groups. Create a separate group to use the
same arrangement elsewhere.

Conditional display
```````````````````

To ask for a website address only when the operator answers *Yes*, use two questions
on the same page.

#. Give the question *Do you have a website?* the choices *Yes* and *No*.
   Tick **Conditional display** on the address and save the draft.
#. Click **Add a conditional question to this procedure**. Choose the address as
   **Conditional item**, the first question as **Trigger question** and *Yes*
   as **Selected answer**. Save the rule.
#. Check the rule in **Conditional questions**. To make the address always
   visible, use **Delete rule** for each rule targeting it, confirm, then clear
   **Conditional display** on the address in the draft.

All three lists support text search. To distinguish similar questions, search
for a page or group name in the path shown below each question. On a phone,
the list opens full screen. Select an option to return to the form.

A conditional item stays hidden until at least one of its rules matches.
A rule can reveal a question or a group. Its trigger must be an unconditional
single- or multiple-choice question, with or without comments. Each choice of a
trigger can reveal one item. A trigger inside a repeatable group can reveal an
item only within the same occurrence.

Configure register columns
~~~~~~~~~~~~~~~~~~~~~~~~~~

Open **Register configurations** and select the template edition. Under
**Register columns**, choose a **Question** by its page and label, assign a
unique **Position** and optionally enter a translated **Label** for the column
heading. Leave it empty to use the question label.

Each question placement can appear once. Only questions directly on a page are
eligible. If you need a single contact email in the register, put that question
on the page outside the repeatable *Contacts* group.

The register shows **Last update** and **Creation date** first, followed by
your columns in position order. You can change columns after publication.
See :ref:`sr-register-population` to fill them from an approved submission.

Configure emails and reminders
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In **Emails**, create a message for your regulator. Give it a name, a subject
and content in the default language. Add translations as needed. The subject
uses the default language. The body includes the available translations.
You can reuse the message across procedures of the same regulator.

Click **Available placeholders** to see the variables for the subject and body.
For example, use ``#PROCEDURE# – #REFERENCE#`` as the subject and include
``#OPERATOR#``, ``#DEADLINE#`` and ``#DAYS_REMAINING#`` in the message.
``#REGULATOR#`` and ``#REGULATION#`` identify the scope. ``#PUBLIC_URL#``
inserts the platform address.

#. In **Templates**, click **Manage reminders** for the edition.
#. Choose **Periodic update** for a deadline calculated from approval, or
   **Revision** for the correction deadline set during review. An active
   periodic reminder requires a positive update period on the template.
#. Enter the number of calendar days before the deadline. Zero means the day
   itself. You can add one rule per offset for each deadline type.
#. Choose an email and at least one recipient role. All four roles are selected
   by default. Clear **Active** to suspend a rule. Save the schedule.

For example, select **Operator admins** and **Operator users** at 30 days,
then all four roles at 7 days. The operator receives both reminders. **Regulator
admins** and **Regulator users** receive only the second. Recipients need
active accounts and module access. Operator memberships must be approved.
For an individual application, only its author can receive the operator copy.
An author without an operator account falls under **Operator users**.

The hourly job sends a separate email to each recipient. After downtime it
catches up with the most recent applicable reminder per recipient through the
deadline. A failed send can be attempted up to three times. Changing a rule
does not send messages for thresholds already past when you saved it.

Publish or replace an edition
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Before publication, check **Active**, the sector selection, **Signature required**,
the update period and the conditional rules. In **Templates**, select the draft,
choose **Publish procedure** in the actions menu and apply it.

Only one edition can be published per regulator and regulation. To replace it,
prepare a new draft, select the current edition and run **Archive procedure**,
then publish the new draft. Select one draft per regulator and regulation in
each publication action.

.. list-table:: What you can change after publication
   :header-rows: 1
   :widths: 35 65

   * - Item
     - Published and archived editions
   * - Template settings, page order, question placements and conditional rules
     - Locked. Prepare a new draft to change them.
   * - Questions, answer choices and groups used in the edition
     - Locked. Use **Save as new** for a question or create a new group.
   * - Shared page title and description
     - Editable from the page menu. Changes reach every template using that page.
   * - Register columns and reminders
     - Editable through **Register configurations** and **Manage reminders**.
       Saving them preserves the edition's **Last update**.

Archiving stops new registrations on that edition. Existing registrations keep
their version history, register and applicable reminders. To remove unused
configuration records, select them in the appropriate list and choose
**Delete selected**. Review the dependent records on the confirmation page.
Deletion permissions and protected references still apply.

.. _sr-regulator-dashboard:

Review submissions
~~~~~~~~~~~~~~~~~~

Open **Self-registration → Dashboard**. Each row shows the latest submitted
version for a reference. A newer operator draft stays private. Regulator
administrators and regulator users see submissions for their regulator across
all sectors.

Use **To review** to find submissions awaiting action. Search, filter or sort
the list and use the gear beside **Actions** to choose columns. Your account
keeps the filters, sort order, hidden columns and number of rows per page.
The search and selected status group last until logout.

#. On an **Under review** row, select **Review procedure**. Read the answers
   on each questionnaire tab.
#. On **Confirmation**, choose **Passed** or **Revision required**. For a
   revision, enter a **Revision deadline**. Add a review comment if needed.
#. Select **Submit review**. Approval starts the periodic update cycle when
   the edition has an update period. A requested revision lets the applicant
   submit a corrected version under the same reference.

The dashboard shows **Update required** in orange from the first active
periodic reminder. The day after the deadline, it shows **Update overdue**
in red, even when no reminder is active. A missed correction deadline changes
**Revision required** to **Revision overdue**. An update alert preserves the
original approval for register actions. Starting a draft keeps the alert
visible. Submitting the next version stops reminders for the previous one.
See :ref:`the operator's dashboard <sr-dashboard-reminders>`.

.. _sr-register-population:

Save and consult register entries
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Approval alone does not add an operator to the register.

#. Open the latest approved submission with **Open procedure**. Select
   **Regulator decision & feedback**. If **Register population** is missing,
   check that the edition has register columns and that this is still the
   latest submitted version.
#. Compare each **Submitted** answer with the **Register value**. Correct
   the register value if necessary. The operator's submitted answer stays intact.
#. Click **Save to register**. This adds the entry or replaces its previous
   version. The button then stays disabled for that version. **Edited by**
   identifies a correction and its date. The correction carries over to the
   next version while the submitted answer to that question stays unchanged.

In **Register data**, select a **Register** and click **Show**. Each regulation
groups its current and archived form editions. The page remembers the last
edition you viewed during the session. Check the heading to identify the
edition on display. Search the stored values, filter by creation or update
date, sort by a column or use the gear beside **Actions** to choose columns.
As on the dashboard, your account keeps the display settings and filters.
The search lasts until logout.

Deregister an operator
~~~~~~~~~~~~~~~~~~~~~~

For a registration whose latest submission has passed, open **More options**
on the dashboard or on **Register data** and choose **Deregister operator**.
Enter a **Reason**, an **Effective date** of today or later and a
**Justification**, then click **Deregister**.

.. warning::

   Confirming changes the status to **Deregistered** immediately, even when
   the effective date is in the future. The register keeps the data for consultation.

An operator can also submit a **Request deregistration**. This sets the status
to **Deregistration requested** and leaves the registration active.

History, access logs and exports
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- **More options → Version control** lists earlier submissions and regulator
  feedback. Open a version to read its answers. **Download PDF report** on a
  dashboard row covers all submitted versions, newest first. The PDF icon in
  **Version control** downloads only the selected version.
- **More options → Access Log** shows your regulator's reads, downloads,
  decisions and register changes across versions. Applicant activity is hidden.
  **Date** records the action. **Version submitted at** identifies the submission.
  A dash in that column indicates a download of the full history.
- **Dashboard → Export** lets you choose a **Regulation**, the statuses to include
  (all selected by default) and Excel or CSV. The file lists each matching
  reference once, newest submission first, with dashboard status, creation date,
  operator, regulation and reference.
- **Register data → Export** opens on the last register you viewed. Select the
  **Register**, **Form version** and Excel or CSV. The file includes every entry
  in that edition with all columns, most recently updated first.

The export window determines what goes into the file. The page's search,
filters, sort order and hidden columns do not restrict either export.
