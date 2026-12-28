# Security and data handling

Run adapters you trust in a disposable test environment. An adapter is Python code with the permissions of the calling process. Use read-only fixtures or an isolated copy of a test database. Keep production keys and customer records out of tests, reports and issue attachments.

A capture records the evidence its observer supplies. A passing report cannot establish that an unobserved query never happened. Treat captured results and row aliases as sensitive if you substitute your own data.

The [display experiment](integrations/oscar_visibility/selection/README.md) trusts a fixed local template and observer. A matching key on a fetched page cannot establish which object reached the screen. The marker replay uses synthetic records and a deterministic render. Do not re-render arbitrary live templates or capture customer identifiers.

For a security issue, use [private reporting](https://github.com/BryanXu3/RowProbeKit/security/advisories/new). Include a minimal synthetic fixture, the version, the expected verdict and the observed verdict. Do not post live traces or tokens.
