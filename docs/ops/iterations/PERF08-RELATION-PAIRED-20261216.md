# Payment create performance comparison

The candidate inherits exact product source c57b34c00d1c58a08ad9ef08d715e4a149f69c8c. The existing manual comparison runs exact 945e as its control. Both arms enable the same payment Scene in the same runtime environment, with all diagnostic measurements disabled.

## PERF-09

The diagnostic branch uses the same product tree to audit the first relation dialog projection in the disposable finance fixture. The comparison runs fresh read-only cursors and exercises baseline, wrapper-free tree parsing and a bounded eight-field omission experiment. Paid record creation, the product branch and deployment remain out of scope. A first-open simulation reconstructs presentation with trusted server context. It exposes no RPC and makes no assertion about an end-to-end first-open journey.
