Governance
----------

The **Governance** section of the console is where you create the operators and their accounts.
For a regulator user, it lists:

- **Operators**, which you can add and change, see `Operators`_ and `Operator accounts`_;
- **Users**, where you can add accounts and change those of the operators, see `Users`_.

The lists, forms and the icons beside the drop-downs work as described in
:doc:`/administration/platform-admin/governance`.

.. _regulator-user-operators:

Operators
~~~~~~~~~

The **Operators** list shows the **Acronym**, **Name**, **Address**, **Country**, **Email address** and **Phone number**
of the operators in at least one of your sectors. The other operators, and those with no sector yet,
are managed by a regulator administrator.

.. figure:: /_static/images/administration/regulator-user/governance-01.png
   :alt: Operators list with Operators selected in the sidebar and the column headers outlined
   :target: ../../_static/images/administration/regulator-user/governance-01.png

To create an operator, click **Add Operator** and fill in its **Contact information**, **Configuration information**,
**Entity categories** and **Sectors**, as described in :ref:`regulator-operators`. Then add its first operator
administrator in the **Contacts for company** section at the bottom of the form (see `Operator accounts`_),
and click **Save**.

.. figure:: /_static/images/administration/regulator-user/governance-02.png
   :alt: Change Operator form with its contact information, acronym, entity categories, sectors and the Contacts for company section outlined
   :target: ../../_static/images/administration/regulator-user/governance-02.png

The **Sectors** field only lists your sectors, and a new operator must have at least one of them: otherwise the form
is not saved, with **Select at least one of your sectors: otherwise you will not see this operator after saving.**

Click an operator in the list to change it the same way. The operator keeps the sectors that are not yours:
you add or remove only your own.

.. warning::

   If you remove all your sectors from an operator, a confirmation asks before saving: the operator and its users
   then leave your lists, and only a regulator administrator can give it one of your sectors back.
   After saving, the list shows **… is no longer in any of your sectors: it no longer appears in your lists.**

.. note::

   You cannot delete an operator. To remove one created by mistake, delete its unused accounts
   (see :ref:`regulator-user-delete-account`), then ask a regulator administrator to delete it.

.. _regulator-user-contacts:

Operator accounts
~~~~~~~~~~~~~~~~~

The **Contacts for company** section at the bottom of the form of an operator lists its accounts, one row each.

.. figure:: /_static/images/administration/regulator-user/governance-03.png
   :alt: Contacts for company section with the row of an operator administrator, the Add another User entry of the menu beside its User drop-down and the Add another Contact for company link outlined
   :target: ../../_static/images/administration/regulator-user/governance-03.png

Each row has:

- **User**: the account. The drop-down lists the active accounts you can see in the **Users** list
  (see `Users`_): those of the operators in your sectors, the accounts attached to no operator and the incident users.
- **Is administrator**: a switch, on for an operator administrator, off for an operator user.
  Changing it switches the role of the account and logs it out.
- **Approved**: whether the account is linked to the operator. The platform sets it when you save,
  and it is read-only once the operator has an administrator (see `Incident user accounts`_).
- the remove-person icon at the right of the row (tooltip **Remove this account from the operator**): removes the
  account from the operator (see `Remove an account`_).

Add an account
""""""""""""""

1. Click **Add another Contact for company**.
2. Select the account in the **User** drop-down, or open the menu (⋮) beside it and click **Add another User**
   to create the account in a pop-up,
   with its **First name**, **Last name**, **Email address** and **Phone number**.
3. Turn on **Is administrator** to make it an operator administrator.
4. Click **Save**.

A new account has no password yet. Its owner chooses one with **Password forgotten?** on the login page
(see :doc:`/getting-started/login`), then sets up two-factor authentication at the first login
(see :doc:`/getting-started/enable-2fa`).

.. important::

   An operator that has accounts must keep an administrator among them: the form is not saved otherwise, even
   to remove all its accounts. While an operator has no administrator yet, its first account must be one, so
   create a new operator with its administrator only, save it, then add its other accounts. An operator that has
   no account at all, such as one whose unused accounts were deleted, can still be saved.

Incident user accounts
""""""""""""""""""""""

An incident user account you add to an operator that already has an administrator is not linked straight away.
Unless the account already belongs to another operator, the platform emails a suggestion to link it
to the operator's email address and to its administrators. An operator administrator approves or rejects the link (see :ref:`operator-admin-approve`).
Until then, the account keeps the incident user role, and it cannot be made an administrator.

When the operator has no administrator yet, the account is linked as soon as you save.

Remove an account
"""""""""""""""""

Click the remove-person icon at the right of the row of the account: the row is covered with **This account will be
removed from the operator when you save. It is not deleted; it is deactivated if it belongs to no other operator.**,
and **Click to cancel** keeps it. Then click **Save**. The account is logged out and loses access
to the operator. An account left without any operator is deactivated.

The row of the operator's only administrator warns instead that saving will be refused. To replace the
administrator, tick **Is administrator** on another account and remove the previous one in the same save.

.. _regulator-user-users:

Users
~~~~~

The **Users** list shows your own account, the other regulator users of your regulator, and:

- the accounts of the operators in your sectors;
- the incident users and the accounts attached to no operator, as long as they have notified no incident,
  or have notified your regulator an incident in one of your sectors.

To narrow it down, choose an operator in **By Operators** or a role in **By Roles**
under **Filters**, above the list, or search for a name.

The list shows the contact details of each account, its **Companies** (operators), its **Roles**,
whether the email address is verified and two-factor authentication is activated, and when the account was created.

.. figure:: /_static/images/administration/regulator-user/governance-04.png
   :alt: Users list of a regulator user with the column headers and the Filters button outlined
   :target: ../../_static/images/administration/regulator-user/governance-04.png

Create an account
"""""""""""""""""

Click **Add User**, enter the **First name**, **Last name**, **Email address** and **Phone number** of the account,
and click **Save**. The account is created as an operator user attached to no operator: add it to its operator
in the **Contacts for company** section of the operator (see `Operator accounts`_).

Change an account
"""""""""""""""""

Click a name to open the account. For an operator or incident user account, you can change its contact details
and turn off **Active** to deactivate it: its owner can no longer log in, and it leaves the users of its operators.
Its **Roles**, **Date joined**,
**Email verified** and **2FA Activated** are read-only, and its operators are changed in the form of the operator.

.. figure:: /_static/images/administration/regulator-user/governance-05.png
   :alt: Change User form of an operator user with the Active box and the Reset 2FA token button outlined
   :target: ../../_static/images/administration/regulator-user/governance-05.png

Changing the email address of an account resets its password and two-factor authentication,
as described in :ref:`change-email-address`.

You can also change the contact details of your own account, except its email address. The other accounts of your regulator open read-only:
the regulator administrator manages them (see :ref:`regulator-accounts`).

.. _regulator-user-delete-account:

Delete an unused account
""""""""""""""""""""""""

You can delete an operator or incident user account created by mistake, as long as it has never been used:
nobody has ever logged in with it, its email address was never verified, and it has no two-factor authentication,
no API key, no change in the console and no data in any module, such as an incident it notified or a declaration
it submitted. Open the account and click **Delete**, at the bottom of the form; a confirmation page lists what is
deleted with it. The deletion is recorded in the administration log.

**Delete** is not offered for any other account, and its form says why: turn off **Active** instead, which keeps
its data. You cannot delete the accounts of your regulator.

Reset two-factor authentication
"""""""""""""""""""""""""""""""

You can reset the two-factor authentication of the operator and incident user accounts, with the **Reset 2FA token**
button or the **Reset 2FA** action, as described in :ref:`platform-users`. You cannot reset it for regulator accounts,
nor for your own: use **Account security** in the menu under your name, at the top right of the console.

Self-registration register
~~~~~~~~~~~~~~~~~~~~~~~~~~

When the platform administrator enables **Self-registration** for your role and regulator, you use it as a regulator
administrator does, on every procedure of your regulator whatever its sectors: the dashboard, reviewing procedures,
**Register data**, saving to the register, exports and deregistering operators all work as described in
:doc:`/administration/regulator-admin/governance`. Only the procedure templates and register configurations in the
administration console stay with regulator administrators.
