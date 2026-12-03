Modules
=======

SERIMA is a Django application made of a core and three modules:

- **Governance platform** (``governanceplatform``): users, authentication, regulators, observers, operators,
  sectors and regulations, the administration console, and access to the modules.
- **Incident notification** (``incidents``): operators notify incidents to their regulators through
  configurable workflows of reports; regulators review them, and observers receive the incidents
  their forwarding rules select.
- **Security objectives** (``securityobjectives``): operators declare how they meet a regulator's
  framework of security objectives, and regulators review the declarations.
- **Reporting** (``reporting``): regulators build report projects, import MONARC risk analyses,
  and generate DOCX and PDF reports for operators.

Every module is a functionality that the platform administrator switches on or off and opens per role.
Security objectives and reporting also need, for regulator accounts, the module enabled on their regulator;
incident notification is open or closed for the whole platform, for regulators, operators and observers alike.
See :doc:`/getting-started/roles-and-permissions` and :ref:`functionalities`.
