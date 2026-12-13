# Role Home and project dashboard entry repair

Baseline `6474dcd00a5d632ea4452592ed53ed39c6383ed4`. Scope covers P0 route and action contract consumption, P0 record-entry projection, and the P1 construction product card declaration.

Practice RC 109 reproduced both failures through menu clicks. The published workspace route was rewritten to a native page route. The project card retained the retired `project.management` identity and the browser ignored its explicit denial. PIT-027 applies to both paths.

The workspace uses its authorized route. The installed native menu and Action share the title 项目驾驶仓, projected into the product menu and page contracts. The project card projects a record entry from the originating native menu and action. The dashboard Action no longer fixes editing to false. The card and the record form consume effective native permissions for the actor and project. PR #476 introduced the dashboard Form View. PR #574 moved the edit restriction to the dashboard Action and restored neutral View attributes. The collection runtime checks the final action and button status before opening the record. This source change needs no data migration.

- `verify.product.fact_closure.orm` covers the installed kanban Action, its final allowed row action, the materialized clicked record, and the exact installed dashboard Form View and both permitted and denied editing for the same actor, menu and record.
- `verify.nav.pro01r.route_authority.unit` and `verify.frontend.collection_row_action_identity.unit` cover workspace admission and denied row non-execution.
- The candidate frontend against the deployed practice backend verified the Role Home click and the disabled old card. The complete browser journey requires the paired released backend and frontend.
