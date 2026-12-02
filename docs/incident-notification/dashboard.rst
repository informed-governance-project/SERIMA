Dashboard
----------------------------------
One of the main functions of this platform is to allow you to report incidents.
You can begin the process by either clicking the :ref:`module selector <module-selector>` and selecting
**Incident notification** or by clicking the **Go to dashboard** button of the **Incident notification** tile in the center of the screen.

.. figure:: /_static/images/incident-notification/dashboard-01.png
   :alt: Incident notification tile on the homepage
   :target: ../_static/images/incident-notification/dashboard-01.png

Either way, you will get to the Incident notification dashboard, where you can see the overview of the reported incidents.
The incident notification dashboard is a central screen where you can manage all your reported incidents.
Which incidents it lists depends on your role: operators see the incidents of their operator, regulators the incidents
notified to them, and observers the incidents forwarded to their organisation (see :doc:`/getting-started/roles-and-permissions`).
Operators also see the incidents they notified that are not linked to any operator yet, whichever operator they selected
at login (see :ref:`incident-assignment`).

Due to the complexity of the screen, its different parts will be presented one by one, with numbered sections describing the functionality of each.

.. figure:: /_static/images/incident-notification/dashboard-02.png
   :alt: Incident notification dashboard with its parts numbered
   :target: ../_static/images/incident-notification/dashboard-02.png

1. **Overview**: By clicking the **Overview** link in the top-right corner, you can return to the landing page of the Incident notification dashboard, which displays an overview of the reported incidents.

2. **Notify an incident**: This red button opens the form for a new incident (see :doc:`report-an-incident`).
   Observers do not have it, and regulators have it only in **My reported incidents**, beside **Overview**,
   where they notify incidents of their own (see :ref:`regulator-own-incidents`).
   Accounts allowed to export incidents also have an **Export** link there (see :ref:`incident-export`).

3. **Search**: The search field is the quickest way to find an incident when there are many of them.
   It looks for the text you enter in the incident reference, the contact and technical contact names, the operator, the regulator, the regulation and the sectors.

4. **Filter**: The **Filter** button opens a panel where you can narrow the list down with the following fields:

   - **Incident Reference**: Shows only the incidents whose reference contains the text you enter.
   - **Incident status**: Shows only the **Ongoing** or only the **Closed** incidents.
   - **Significant impact**: Shows only the incidents with (**Yes**) or without (**No**) a significant impact.
   - **Sectors**: Shows only the incidents affecting the sectors you tick in the drop-down list.
   - **Operator assignment** (regulators only): Shows only the incidents **Assigned to an operator**,
     or only those **Not assigned to any operator**.

   Click **Search** to apply the filter, or **Reset** to clear it.

   For example, if you select **Yes** under **Significant impact** and click **Search**,
   the list shows only the incidents marked as having a significant impact
   (indicated by a white exclamation mark on a red hexagon in the **Status** column).
   While a filter is applied, the **Filter** button shows the label **(Active)**.

   .. note::

      The filter, the sort order and the number of entries per page are saved in your account:
      they still apply after you log out and back in, on any computer or browser.
      The search is kept only until you log out.
      If the list looks incomplete, check whether the **Filter** button shows **(Active)**, and click **Reset** to see all incidents again.

5. **Icon guide**: The Icon guide is represented by a book-shaped icon labeled **AZ**.
   Clicking this icon displays the legend above the incident list.

   .. figure:: /_static/images/incident-notification/dashboard-03.png
      :alt: Legend shown by the icon guide
      :target: ../_static/images/incident-notification/dashboard-03.png

   The first part of the legend explains the icons of the **Status** column: whether the incident has a significant impact, and whether it is ongoing or closed.
   The second part explains the status of each report in the **Report** column: unsubmitted, under review, submission overdue, late submission, revision required or passed.
   You can hide the legend by clicking the Icon guide again. The dashboard remembers whether you left the legend open or closed.
   How a report moves from one status to the next is described in the :doc:`fill-in-a-report` and :doc:`review-a-report` chapters.

6. **Columns and sorting**: The incidents are listed in a table. The screenshot below shows every column an operator can display;
   those hidden by default can be displayed with the **Column settings** (see point 7).

   .. figure:: /_static/images/incident-notification/dashboard-04.png
      :alt: Header of the incident list with all twelve operator columns numbered
      :target: ../_static/images/incident-notification/dashboard-04.png

   The numbers in the table below refer to the screenshot. **Shown by default** tells whether a column is displayed
   before you change anything in the **Column settings**.

   .. list-table::
      :header-rows: 1
      :widths: 5 18 12 65

      * - #
        - Column
        - Shown by default
        - Description
      * - 1
        - Status
        - Yes
        - Whether the incident has a significant impact, and whether it is ongoing or closed.
      * - 2
        - Last update
        - Yes
        - The date and time of the last change to the incident or to one of its reports.
      * - 3
        - Creation date
        - Yes
        - The date and time at which the incident was notified to the regulator.
      * - 4
        - Detection date
        - No
        - The date and time at which the incident was detected.
      * - 5
        - Start date
        - No
        - The date and time at which the incident started, as given in its reports.
      * - 6
        - Resolution date
        - No
        - The date and time at which the incident was resolved, as given in its reports.
      * -
        - Operator Acronym
        - Yes
        - Regulators and observers only: the acronym of the operator that notified the incident.
      * -
        - Operator Name
        - Yes
        - Regulators and observers only: the name of the operator that notified the incident.
          An incident not linked to any operator is marked with a yellow bar on its left and a **Not assigned** badge, and shows the declared name followed by **(Not verified)**.
      * - 7
        - Regulator
        - Yes
        - Operators and observers only: the regulator selected when the incident was notified.
      * - 8
        - Regulation
        - Yes
        - The regulation (legal basis) selected when the incident was notified.
      * - 9
        - Reference
        - No
        - The reference the platform generates for the incident when it is notified.
      * - 10
        - Sectors
        - Yes
        - The sectors selected when the incident was notified.
      * - 11
        - Report
        - Yes
        - The reports of the incident, the steps of its notification workflow, each with its status.
      * - 12
        - Actions
        - Always
        - Download the incident as a PDF report and open the access log from the **More options** menu,
          which also offers **Assign to an operator** on an incident waiting for one (see :ref:`incident-assignment`).
          Operators can also delete the incident as long as none of its reports has been submitted;
          regulators and observers have a **Contacts** icon instead.

   Except for the **Report** and **Actions** columns, each column has an up-and-down arrow beside its header.
   Clicking the header sorts the incidents in ascending or descending order based on that column.
   Only one column can be sorted at a time, and its arrow is shown in a darker grey.
   By default, the list is sorted by **Last update**, with the most recently updated incident at the top.

7. **Column settings**: To hide a column or change which columns are shown, click the **Column settings** icon, which is a white gear icon on a red background.

   Clicking the icon opens the **Choice of columns** pop-up, showing all available columns. A checkmark in front of a column name indicates that the column is currently displayed. To hide a column, remove the checkmark next to its name; the column disappears from the dashboard immediately.
   Besides the default columns, you can display the **Reference**, **Detection date**, **Start date** and **Resolution date** columns.

   .. note::

      Your choice of columns is saved in your account,
      so the dashboard shows the same columns after you log in again, on any computer or browser.

   .. figure:: /_static/images/incident-notification/dashboard-05.png
      :alt: Choice of columns pop-up with the displayed columns ticked
      :target: ../_static/images/incident-notification/dashboard-05.png

8. **Version control**: For each submitted report, version control shows when the report was changed and the status of each version.
   Its icon is beside the report name in the **Report** column.

   Clicking the icon opens the **Version control** pop-up. At the top, you will see the name of the report and the reference of the incident.
   Below that, each version is listed with its date, its status, and action icons to read the regulator's comment, view the version, or download it as a PDF document.
   The review of a report by the regulator is described in the :doc:`review-a-report` chapter.

   .. figure:: /_static/images/incident-notification/dashboard-06.png
      :alt: Version control pop-up listing one version with its date, status and action icons
      :target: ../_static/images/incident-notification/dashboard-06.png

9. **More options and access log**: The **More options** icon (three dots) in the **Actions** column opens a menu with further actions on the incident.
   It holds the **Access Log**, which displays all activities that occurred during the incident's lifecycle,
   **Assign to an operator** on an incident waiting for one (see :ref:`incident-assignment`),
   and, for regulators, the incident settings described in :doc:`review-a-report`.

   Clicking **Access Log** opens the log. At the top, you can see the reference of the incident, and below it, a table with the columns **Date, User, Role, Document**, and **Action**.
   Regulators and observers also see an **Entity** column. You can sort the table by clicking a column header; in the example below, the log is sorted by **Date**, from the oldest entry to the newest.

   .. note::

      Operators see only the actions of their own users in the log. When the regulator or an observer opens,
      reviews or downloads a report, the entry appears in the regulator's log but not in the operator's.
      Reports opened through the API appear with the action **API READ**; see :doc:`/technical/api`.
      When a webhook or GPG-encrypted JSON connector sends the incident to an observer's system, each report it
      contains appears with the action **TRANSMIT**, the connector's name as user and the observer as entity;
      operators do not see these entries. See :ref:`observer-admin-connectors`.

   .. figure:: /_static/images/incident-notification/dashboard-07.png
      :alt: Access log sorted by date
      :target: ../_static/images/incident-notification/dashboard-07.png

10. **Download PDF report**: Click the **PDF** icon in the **Actions** column to download the whole incident, with all its reports, as a PDF document.
    To download a single report instead, use the PDF icon of its version in the **Version control** pop-up;
    regulators and observers also have a small PDF icon beside the report in the **Report** column.
    The PDF is prepared in the background: a loading spinner is shown meanwhile, and the file downloads by itself
    once it is ready. If it cannot be prepared, the message **An error occurred while generating the report.**
    is shown instead.

.. _incident-assignment:

Assign an incident to an operator
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An incident is not linked to any operator when it was notified for another legal entity
(see :doc:`report-an-incident`), or from an account that belonged to no operator yet.
No other user of an operator sees it: only you, the regulator, and the observers its rules forward incidents to.
You can still submit its reports.
An operator administrator approving your account as a member of their operator does not change this:
the incidents you notified before may concern another legal entity, so you assign each one yourself.

You can assign an incident once your account belongs to at least one operator. While some of your incidents wait,
a banner at the top of the dashboard says how many, and each of them is marked in the list with a yellow bar
on its left and a **To assign** badge under its status.

.. figure:: /_static/images/incident-notification/dashboard-08.png
   :alt: Dashboard with the banner counting the incidents awaiting assignment (1), an incident marked To assign (2) and its More options menu open on Assign to an operator (3)
   :target: ../_static/images/incident-notification/dashboard-08.png

1. Click **Assign to an operator** in the **More options** menu of the incident (3 in the screenshot above).
2. The pop-up recalls the legal entity declared in the notification. Select the operator from the list,
   which contains only the operators your account is attached to. A red warning appears if the operator differs
   from the declared legal entity.
3. Read who will get access, then click **Confirm assignment**.

.. figure:: /_static/images/incident-notification/dashboard-09.png
   :alt: Assignment pop-up with the declared legal entity, the chosen operator, the mismatch warning and who will get access
   :target: ../_static/images/incident-notification/dashboard-09.png

Once assigned, the incident belongs to that operator. Access to it changes as follows:

.. list-table::
   :header-rows: 1
   :widths: 30 35 35

   * - Who
     - Before the assignment
     - After the assignment
   * - The users of the chosen operator
     - Do not see it.
     - See it and work on its reports while that operator is selected at login.
   * - You, if you belong to the chosen operator
     - See it whichever operator you selected at login.
     - See it only while that operator is selected at login.
   * - You, if a regulator assigned it to an operator you do not belong to
     - See it.
     - No longer see it, nor its reports, unless your account belongs to no operator yet.
   * - The regulator and the observers its rules forward incidents to
     - See it.
     - See it, as before.

.. important::

   An assignment is final: nobody can change it afterwards, not even the regulator.
   Check the declared legal entity and the operator before you click **Confirm assignment**.

If you belong to several operators, select the one you assigned the incident to when you log in, or the incident
will not be in your list. The assignment appears in the access log with the action **ASSIGN** followed by the name
of the operator. To be attached to an operator you do not belong to yet, contact the regulator using **Contact**
at the top right of the screen.
