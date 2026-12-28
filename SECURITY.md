# Security and data handling

Run adapters you trust in a disposable test environment. An adapter is Python code with the permissions of the calling process. Use read-only fixtures or an isolated copy of a test database. Keep production keys and customer records out of tests, reports and issue attachments.

A capture records the evidence its observer supplies. A passing report cannot establish that an unobserved query never happened. Treat captured results and row aliases as sensitive if you substitute your own data.

The [display experiment](integrations/oscar_visibility/selection/README.md) trusts a fixed local template and observer. A matching key on a fetched page cannot establish which object reached the screen. The marker replay uses synthetic records and a deterministic render. Do not re-render arbitrary live templates or capture customer identifiers.

The [single-session check](integrations/oscar_visibility/selection/single/README.md) requires a trusted terminal binding and a complete cursor log sealed at the end of lookup. Keep callbacks passive. Driver state checks at Django execution and callback boundaries can flag visible transaction changes. They cannot detect arbitrary raw-driver activity or a transaction replaced entirely between observations. A final probe may start a transaction. Use the check last in a disposable test.

For a security issue, use [private reporting](https://github.com/BryanXu3/RowProbeKit/security/advisories/new). Include a minimal synthetic fixture, the version, the expected verdict and the observed verdict. Do not post live traces or tokens.
