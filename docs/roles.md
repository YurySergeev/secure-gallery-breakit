# Users and Roles

[Back to README](../README.md)

Every account has exactly one role: guest, employee or admin. A **user** is a login account; a **person** is someone whose movements the gallery tracks (a guest or an employee). A guest account is linked to exactly one person record, and that link is how "own history" is checked.

| Capability | Guest | Employee | Admin |
| --- | --- | --- | --- |
| Log in / log out | yes | yes | yes |
| See own visit history | yes | yes | yes |
| See current occupancy | counts only | names + counts | names + counts |
| Record enter/leave events | no | yes | yes |
| Search all history | no | yes | yes |
| Manage users, roles and rooms | no | no | yes |
| Read the audit log | no | no | yes |

These rules are enforced on the server, not in the browser; see SR-3 and SR-4 in the [security requirements](security-requirements.md).
