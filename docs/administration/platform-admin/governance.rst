Governance
----------

The **Governance** section of the console is where you set up the organisations that use the platform
and their first accounts. For a platform administrator, it lists **API access**, **Django Settings**, **Entity categories**,
**Functionalities**, **Observers**, **Regulations**, **Regulators** and **Users**.
This page describes them in the order of the set-up (see :doc:`index`).

Every item works the same way:

- Click its name to open the list. Click **Add** next to the name, or the **Add** button (for example **Add User**)
  next to **Filters** above the list, to create a new one. To open and change an object, click its name in the list,
  or whichever of its values is shown as a link, in red.
- To filter a list, click **Filters** above it: the filters open in a panel on the right. A choice applies at once,
  and the **Filters** button turns red while a filter is active. **Show counts** shows how many objects each choice holds,
  and **Clear all filters** shows the whole list again. Click outside the panel, or press :kbd:`Esc`, to close it.
- To delete objects, tick them in the list, choose **Delete selected** in the **Action** drop-down and click **Run**.
  A confirmation page lists everything that will be deleted along with them.
- Names, labels and descriptions can be translated: the tabs above the form (**English**, **French**, **Dutch**, **German**)
  switch between the languages of the platform. Save your changes before you leave the tab of a language,
  as the banner at the top of the form reminds you.
- Beside a drop-down, the menu (⋮) holds **Change selected**, which changes the selected object, **Add another**,
  which creates a new one in a pop-up, **Delete selected**, where shown, which deletes it, and **View selected**,
  which displays it.

.. _platform-regulators:

Regulators
~~~~~~~~~~

A regulator, also known as a competent authority, supervises one or more regulations.
The **Regulators** list shows the **Name**, **Full name** and **Description** of each of them.

.. figure:: /_static/images/administration/platform-admin/governance-01.png
   :alt: Regulators list with the Regulators entry of the sidebar and the column headers outlined
   :target: ../../_static/images/administration/platform-admin/governance-01.png

Create a regulator
""""""""""""""""""

1. Click **Add regulator** and fill in the **Name** and, optionally, the **Full name** and **Description**,
   then the **Country** and **Address**.
2. In **E-mail address for incident notification**, enter the shared address of the regulator: it receives
   a copy of the emails the platform sends about the incidents and security objectives declarations of the regulator.
3. In **Functionalities**, move the optional modules the regulator may use from **Available Functionalities**
   to **Chosen Functionalities**. Only platform administrators can change this list; regulator administrators see it read-only.
   Incident notification is not listed: it is switched on or off for the whole platform (see :ref:`functionalities`).

   .. figure:: /_static/images/administration/platform-admin/governance-02.png
      :alt: Change Regulator form with the contact fields and the Security Objectives and Report generation functionalities chosen
      :target: ../../_static/images/administration/platform-admin/governance-02.png

   .. note::

      A module chosen here is open to the regulator's accounts only if their role is also chosen on the functionality
      (see :ref:`functionalities`).

4. Add the first regulator administrator, as described below, and click **Save**.

Regulator administrators
""""""""""""""""""""""""

The **Regulator users** section at the bottom of the form lists the regulator administrators.
The other accounts of the regulator are created by these administrators, and are not shown to you.

.. figure:: /_static/images/administration/platform-admin/governance-03.png
   :alt: Regulator users section with a card opened and the Add another User entry of the menu beside its User drop-down outlined
   :target: ../../_static/images/administration/platform-admin/governance-03.png

To add an administrator, click **Add another Regulator user**, then either:

- select the account in the **User** drop-down, which lists the active accounts that have no role yet;
- or open the menu (⋮) beside it and click **Add another User** to create the account in a pop-up, with its **First name**, **Last name**,
  **Email address** and **Phone number**.

Click **Save**: the account becomes a regulator administrator of this regulator.
It has no password yet. Its owner chooses one with **Password forgotten?** on the login page
(see :doc:`/getting-started/login`), then sets up two-factor authentication at the first login
(see :doc:`/getting-started/enable-2fa`).

Two switches on each card grant export rights:

- **Can export incidents** lets the administrator export the incidents of the regulator (see :ref:`incident-export`).
  Only a platform administrator can turn it on.
- **Can export security objectives** lets the administrator export the list of security objectives declarations
  (see :doc:`/security-objectives/review-a-declaration`).

Every export is recorded in the :doc:`log entries <administration>`.

These switches control only the spreadsheet export. They do not restrict the read-only API, which is granted per role
(see :doc:`/technical/api`).

To remove an administrator from the regulator, click the remove-person icon at the right of its card (tooltip
**Remove this account from the regulator**): the card is covered with **This account will be removed from the
regulator when you save. It is not deleted, but deactivated.**, and **Click to cancel** keeps it. Then click **Save**.
The account is not deleted, but deactivated: its owner can no longer log in.

.. warning::

   The red **Delete** button at the bottom of the form deletes the regulator itself, not the selected administrator.

Delete a regulator
""""""""""""""""""

Tick the regulator in the list and choose **Delete selected Regulators**, or click **Delete** at the bottom of its form.

.. warning::

   Deleting a regulator also deletes its incident notification workflows, security objectives frameworks and
   the rest of its configuration, and deactivates its accounts. Read the confirmation page before confirming.

.. _platform-regulations:

Regulations
~~~~~~~~~~~

The platform handles several regulations, each with its own incident notification workflows, set up by the regulators
in charge of it. The **Regulations** list shows the **Label** of each regulation and its **Regulators**.

To create a regulation, click **Add regulation**, enter its **Label**, move the regulators in charge of it from
**Available Regulators** to **Chosen Regulators**, and click **Save**.

.. figure:: /_static/images/administration/platform-admin/governance-04.png
   :alt: Change Regulation form with its label and the two regulators in charge of it
   :target: ../../_static/images/administration/platform-admin/governance-04.png

A regulator administrator can build workflows and impacts only for the regulations of their regulator.
Observers receive incidents per regulation (see `Observer regulations`_).

.. _functionalities:

Functionalities
~~~~~~~~~~~~~~~

The **Functionalities** list holds the modules of the platform: **Incident notification**, **Security Objective**,
**Reporting** and **Self-registration**. It shows the **Type** of each functionality, its **Name**, whether it is
**Active** and the **Roles** that may use it.

.. figure:: /_static/images/administration/platform-admin/governance-05.png
   :alt: Functionalities list with the Functionalities entry of the sidebar outlined, showing the Reporting and Security Objective functionalities and their roles
   :target: ../../_static/images/administration/platform-admin/governance-05.png

A functionality has:

- a **Type**, the module it opens. There can be only one functionality per type.
- a **Name**, the label of the module in the menu of the platform, which can be translated.
- a **Description**, the text of the module's card on the homepage, which can be translated.
- **Active**, the switch that opens or closes the module for everyone.
- **Roles**, the roles allowed to use the module.

.. figure:: /_static/images/administration/platform-admin/governance-06.png
   :alt: Change Functionality form with its type, name and the four roles chosen
   :target: ../../_static/images/administration/platform-admin/governance-06.png

Who can use a module
""""""""""""""""""""

A module must be **Active**. Access is then checked in two steps, in this order:

1. **By role.** On the functionality, move the roles that may use it from **Available Roles** to **Chosen Roles**.
   Only the roles that can work with the module are accepted:

   - Incident notification: RegulatorAdmin, RegulatorUser, OperatorAdmin, OperatorUser, IncidentUser,
     ObserverAdmin, ObserverUser.
   - Security objectives: RegulatorAdmin, RegulatorUser, OperatorAdmin, OperatorUser.
   - Reporting: RegulatorAdmin, RegulatorUser.
   - Self-registration: RegulatorAdmin, RegulatorUser, OperatorAdmin, OperatorUser, IncidentUser, ObserverAdmin,
     ObserverUser. IncidentUser accounts can file individual applications without a linked operator.
     Observer roles have no Self-registration dashboard.
     Both regulator roles can :ref:`review submissions and manage register entries <sr-regulator-dashboard>`.

   Any other role is refused when you save, with the message *These roles cannot access this functionality*.

2. **By regulator.** Regulator accounts also need the functionality chosen on their regulator
   (see `Create a regulator`_). Operators have no such setting: their role is enough.
   Incident notification skips this step: it is open or closed for the whole platform, never per regulator.

To enable Self-registration, add a functionality of type **Self-registration** and select
the roles that need it. For **RegulatorAdmin** and **RegulatorUser**, also assign it to the relevant regulators.
The module menu opens the regulator dashboard for both regulator roles and the operator dashboard for operators.
Only regulator administrators can configure :doc:`/administration/regulator-admin/self-registration`.

If a role is not chosen, the regulator setting is not checked: the module stays hidden from the menu
and its pages return a "not found" error. A new functionality has no role chosen, so nobody can use it
until roles are added.

Observers can use incident notification only. For the roles, see :doc:`/getting-started/roles-and-permissions`.

Open a module in stages
"""""""""""""""""""""""

The two steps let you open a module in stages. For example, for security objectives:

1. Choose the RegulatorAdmin and RegulatorUser roles on the functionality.
2. Choose the functionality on each regulator that will use it.
3. Let the regulators set up their frameworks (see :doc:`/administration/regulator-admin/security-objectives`).
4. Once they are ready, choose the OperatorAdmin and OperatorUser roles.

Removing a role from the functionality hides the module again for every account with that role.

Before logging in, visitors see on the homepage the active modules whose roles include **IncidentUser**,
the role a new account gets when it signs up: choosing that role on a functionality offers the module to newcomers.

Close a module
""""""""""""""

To close a module for everyone, untick **Active** and save. Its roles and regulators are kept, so ticking
**Active** again opens it as it was. A module whose functionality is missing is closed too.

.. warning::

   Close a module with **Active**; do not delete the functionality, which loses its roles and regulators.
   The incident notification functionality cannot be deleted.

Closing incident notification while incidents are ongoing stops operators and regulators from acting on them,
while their deadlines and reminder e-mails keep running. The form then refuses to save and gives the number of
ongoing incidents. Tick **Switch off despite ongoing incidents** to close it anyway.

.. _platform-api-access:

API access
~~~~~~~~~~

**API access** sets who may use the read-only API, which must also be enabled in the configuration
(see :doc:`/technical/api`). It lists the three modules the API can read: **Incident notification**, **Security objectives** and **Reporting**, with the **Roles**
allowed to read each one through the API. Modules cannot be added or deleted.

Click a module, move the roles that may read it through the API from **Available Roles** to **Chosen Roles**,
and click **Save**. Only the roles that can use the module on the web are offered. No role is chosen on a new
platform, so nobody can use the API until you choose some.

The API never gives more than the web: an account reads a module through the API only if its role is chosen here
and it can use the module on the web, which for security objectives and reporting also depends on the
functionality (see `Functionalities`_). Accounts whose role has no module here have no **API keys** page.

.. _platform-entity-categories:

Entity categories
~~~~~~~~~~~~~~~~~

Entity categories classify the operators, for instance as public or private.
Regulators assign them to their operators, and the incident rules of the observers refer to them
(see `Observer regulations`_). The list shows the **Code** and **Label** of each category.

.. figure:: /_static/images/administration/platform-admin/governance-07.png
   :alt: Entity categories list with the Entity categories entry of the sidebar and the Code and Label columns outlined
   :target: ../../_static/images/administration/platform-admin/governance-07.png

To create one, click **Add entity category**, enter its **Label**, which can be translated, and its **Code**, and click **Save**.

.. tip::

   Incident rules refer to entity categories by their code: changing a code afterwards stops the rules
   that use it from matching. Keep codes short and stable, such as ``PUBLIC`` or ``PRIVATE``.

.. _platform-observers:

Observers
~~~~~~~~~

An observer is an organisation that receives, read-only, the incidents it is entitled to by law.
Which incidents it receives is decided by its observer regulations.

Create an observer
""""""""""""""""""

1. Click **Add observer** and fill in the **Name** and, optionally, the **Full name** and **Description**,
   then the **Country** and **Address**.
2. In **E-mail address for incident notification**, enter the shared address of the observer:
   it receives the emails the platform sends about the incidents the observer receives. The observer administrator
   chooses whether they are sent by email, through connectors to the observer's own systems, or both
   (see :ref:`observer-admin-notification-mode`).
3. In **Available connectors**, tick the connector types the observer may use: **RT (Request Tracker)**,
   **Webhook (HTTPS API)** and **GPG-encrypted JSON (e-mail)** (see :ref:`observer-admin-connectors`).
   None is ticked by default. Unticking a type later turns off the observer's connectors of that type.
4. Add the first observer administrator in the **Observer users** section, as for a regulator
   (see `Regulator administrators`_): click **Add another Observer user**, then select the account or create it
   with **Add another User** in the menu (⋮) beside it. Turn on **Can export incidents** to let it export the incidents the observer receives (see :ref:`incident-export`).

   .. figure:: /_static/images/administration/platform-admin/governance-08.png
      :alt: Change Observer form with its contact fields and the Observer users section outlined
      :target: ../../_static/images/administration/platform-admin/governance-08.png

5. Add its observer regulations, as described below, and click **Save**.

The observer administrator then creates the other accounts of the observer (see :ref:`observer-admin-users`).
Removing an administrator from the **Observer users** section deactivates the account.

Observer regulations
""""""""""""""""""""

An observer receives only the incidents covered by its observer regulations.

.. important::

   An observer without any observer regulation receives no incidents.

Each observer regulation is a card. Saved cards are closed and show the regulation, then what the observer receives
from it: *All sectors* or the number of sectors chosen, and *All incidents* or the number of incident rules.
Click the regulation or the arrow at the right of a card to open it.

Click **Add another Observer regulation** for each regulation the observer is entitled to, and fill in:

- **Legal basis**: the regulation. An observer can have only one observer regulation per regulation.
- **Sectors**: the sectors covered. If none is chosen, it covers every sector of the regulation,
  including the incidents notified without a sector.
- **Incident rules**: a filter, written in JSON, on the entity categories of the operator that notified the incident.
  Enter ``{}`` to receive every incident of the regulation and sectors.

.. figure:: /_static/images/administration/platform-admin/governance-09.png
   :alt: Observer regulations section with the legal basis, sectors and incident rules of two regulations
   :target: ../../_static/images/administration/platform-admin/governance-09.png

.. tip::

   To have an observer receive every incident, add one observer regulation per regulation,
   with no sector chosen and the incident rules set to ``{}``.

The incident rules list one or more **conditions**, which refer to entity categories by their **Code**
(see `Entity categories`_). An incident is received when it matches at least one condition. To match a condition,
the operator must belong to every entity category listed in ``include``, and to none of those listed in ``exclude``.

In the example below, the observer receives the incidents of the operators categorised as ``PUBLIC`` **or** as ``CRITICAL_INFRA``:

.. code-block:: json

    {
        "conditions": [
            {"include": ["PUBLIC"]},
            {"include": ["CRITICAL_INFRA"]}
        ]
    }

In the example below, it receives the incidents of the operators categorised as ``PRIVATE``,
except those also categorised as ``CRITICAL_INFRA``:

.. code-block:: json

    {
        "conditions": [
            {"include": ["PRIVATE"], "exclude": ["CRITICAL_INFRA"]}
        ]
    }

.. _platform-users:

Users
~~~~~

The **Users** list shows the platform administrators, the regulator and observer administrators,
and the accounts that have no role yet. Next to the contact details, it shows the **Regulator** or **Observer**
of each account, its **Roles**, whether the email address is verified and two-factor authentication is activated,
and when the account was created. Narrow the list down with the search field or, under **Filters**,
**By Regulators**, **By Observer** or **By Roles**.

.. figure:: /_static/images/administration/platform-admin/governance-10.png
   :alt: Users list with the Reset accepted terms and Reset accepted cookies buttons and the Filters button outlined
   :target: ../../_static/images/administration/platform-admin/governance-10.png

Create a platform administrator
"""""""""""""""""""""""""""""""

Click **Add user**, fill in the **First name**, **Last name**, **Email address** and **Phone number**, and click **Save**.
As for the regulator administrators, the new administrator chooses a password with **Password forgotten?**
on the login page.

.. warning::

   **Add user** always creates a platform administrator. Create the regulator and observer administrators
   from their regulator or observer instead (see `Regulator administrators`_).

Change or deactivate an account
"""""""""""""""""""""""""""""""

Click a name to open the account. You can change its contact details and, for a platform or regulator administrator,
turn off **Active** to deactivate it: its owner can no longer log in, and a regulator or observer administrator
leaves the **Regulator users** or **Observer users** section of its regulator or observer.

.. figure:: /_static/images/administration/platform-admin/governance-11.png
   :alt: Change User form of a regulator administrator with the Active box and the Reset 2FA token button
   :target: ../../_static/images/administration/platform-admin/governance-11.png

.. note::

   The **Delete** button of a platform or regulator administrator deletes the account for good if it has never been
   used, such as one created by mistake. Otherwise it deactivates the account rather than deleting it, and the
   message says so. It is not offered once the account has log entries, which it has once it has logged in.

.. _change-email-address:

Change an email address
"""""""""""""""""""""""

The email address is the login of the account. Changing it resets the account, because nothing yet shows that
the new mailbox belongs to the account's owner. Before saving, a confirmation shows the new address, so you can
check its spelling: whoever receives the reset link gets the account. When the new address is at another domain,
for instance a company address replaced by a personal webmail, the confirmation also warns about it.

.. warning::

   Change an address only when the request comes from the account's owner, or from the administrator of their
   operator, through a channel you already know, such as a call back to the phone number of the account.
   Never act on a request sent from the new address: asking a support desk to change an address is a common
   way to take over an account.

Once you confirm:

- the password and the two-factor authentication of the account are reset, its open sessions are closed and its
  API keys revoked;
- **Email verified** is turned off;
- a link to set a new password is sent to the new address. Setting the password verifies the address again, and
  at their next login the user sets up two-factor authentication again (see :doc:`/getting-started/enable-2fa`).
  The link expires after 30 minutes by default; past that, the user asks for a new one with
  **Password forgotten?** on the login page, with the new address;
- a notice without any link is sent to the previous address, giving the new one masked (``j***@example.lu``)
  and whom to contact if the change was not expected;
- the change is recorded in the history of the account, with both addresses.

A change of case only, from ``John@example.lu`` to ``john@example.lu``, is the same address and resets nothing.

You cannot change the email address of your own account: another administrator does it.

Reset two-factor authentication
"""""""""""""""""""""""""""""""

When someone has lost access to their authentication app, click **Reset 2FA token** on their row of the list,
or on their account. To reset several accounts at once, tick them, choose **Reset 2FA** in the **Action** drop-down
and click **Run**. At their next login, they set up two-factor authentication again (see :doc:`/getting-started/enable-2fa`).
You cannot reset your own: use **Account security** in the menu under your name, at the top right of the console.

Terms of service and cookies
""""""""""""""""""""""""""""

Two buttons at the top right of the list apply to every account of the platform, after a confirmation:

- **Reset accepted terms**: every user must accept the terms of service again at their next login.
- **Reset accepted cookies**: the cookie banner is shown again to every user, on the next page they open, including the login page and this console.

Django Settings
~~~~~~~~~~~~~~~

**Django Settings** lists the configuration of the server, read-only: the name and value of each setting.
Most secrets, such as the keys, the database settings and the email password, are left out. The settings are changed on the server
(see :ref:`configuration`).

.. figure:: /_static/images/administration/platform-admin/governance-12.png
   :alt: Variables Django Settings page listing setting names and their values
   :target: ../../_static/images/administration/platform-admin/governance-12.png
