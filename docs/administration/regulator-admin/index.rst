Regulator admin
---------------

As a regulator administrator, you manage your regulator's accounts, sectors and operators.
Depending on the modules enabled for your regulator, you also configure incident notification
workflows, security objectives frameworks and self-registration procedures. The platform
administrator creates the regulators, regulations and modules (see :doc:`/administration/platform-admin/index`).

Besides the administration console, a regulator administrator uses the modules of the platform like a regulator user,
and sees everything of their regulator whatever the sectors (see :doc:`/getting-started/roles-and-permissions`).

Open the console with **Settings** in the header of the platform (see :doc:`/administration/index`).

.. figure:: /_static/images/administration/regulator-admin/index-01.png
   :alt: Site administration page of a regulator administrator with its five sections, the Recent actions panel and the Return to user interface link outlined
   :target: ../../_static/images/administration/regulator-admin/index-01.png

The sections you see depend on which modules are enabled.

- **Administration**: the **Log entries** and **Script execution logs**, see :doc:`administration`.
- **Governance**: your regulator and its accounts, the sectors and operators, and, read-only, the regulations,
  regulators, observers, functionalities and entity categories, see :doc:`governance`.
- **Incident notification**: the workflows, reports, questions, impacts and emails of the incident notification
  module, see :doc:`incident-notification`.
- **Reporting**: the configuration of the generated reports. Its guide will be published once the module is stable.
- **Security objectives**: the frameworks operators declare against, see :doc:`security-objectives`.
- **Self-registration** covers procedure templates, questions, reminders and the register. See :doc:`self-registration`.
- **Recent actions**: your own latest actions, logins included. Each one, except deletions,
  links to the object concerned.

.. note::

   The **Reporting**, **Security objectives** and **Self-registration** sections appear only once the platform
   administrator has enabled the corresponding module for the RegulatorAdmin role and your regulator (see :ref:`functionalities`).

.. tip::

   Once the platform administrator has created your regulator and its regulations, set it up in this order,
   since each step uses what the previous ones created:

   1. Check the contact details of your regulator and add its accounts (see :ref:`regulator-own` and :ref:`regulator-accounts`).
   2. Create the sectors the regulations cover, if they are missing (see :ref:`regulator-sectors`).
   3. Create the operators you supervise (see :ref:`regulator-operators`).
   4. Build the incident notification workflows of your regulations (see :doc:`incident-notification`).
   5. If the module is open to your regulator, set up the security objectives frameworks (see :doc:`security-objectives`).
   6. For self-registration, prepare a questionnaire, configure the register and reminders, then publish the template
      (see :doc:`self-registration`).

.. toctree::
   :maxdepth: 2
   :hidden:

   administration
   governance
   incident-notification
   security-objectives
   self-registration
