# Security policy

Please report vulnerabilities privately through GitHub's "Report a vulnerability" (Security tab of https://github.com/oskerine/pytest-sla) or by email to alasdair.thichonov@outlook.com. Do not open a public issue.

pytest-sla makes HTTP requests only when you call its HTTP helpers or send requests through a client you instrumented. It sends no telemetry. Report files are written only to the paths you pass.
