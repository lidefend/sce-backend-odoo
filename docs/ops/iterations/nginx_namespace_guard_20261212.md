# Generated Nginx namespace map verification

Base `932aa3552f9daaebb51196a9374e6450b1b8b987`. P4 updates the gateway validation tool to check the generated serving and private route maps and the declared cookie scope. The shipped routing code and deployment templates are input facts. L0 verifies identity and path ownership. L1 runs the topology guard, its mutation tests and the existing route manifest and daily entry checks. Reverting this change restores the former verifier.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Offline topology, route manifest and daily entry tests | Required |
| remote_integration | Four required checks on exact PR head and main base | Required |
| scheduled_release | Mainline release qualification | Excluded for PR |
| Product ORM, terminal matrix and runtime deployment | Validation-tool change only | Excluded |

Frontend `a4d8c21a3` reproduced five stale diagnostics. The verifier follows the generated include and its read-only mount, checks the namespace maps against the declared routes, and verifies both cookie-scope values.

Independent review verified the generated-map comparison and found that a commented mount and either missing database-hint refusal could still pass. The verifier now checks the active read-only mount and the header and query detection and refusal blocks separately. Mutation tests exercise both cases.

The verifier reads the nginx service's resolved YAML structure for the route mount and environment. Active Nginx directives are checked at their declared scope, including the top-level route include and both hint refusals in the server listening on port 80. The new counterexamples move the mount or environment to the database service, move the refusal to another server, and leave the include only in a comment.
