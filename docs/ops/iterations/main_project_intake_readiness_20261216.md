# Project intake driver readiness

The diagnostic reuses the release locators and observes both standard
Playwright waits and a bounded 40 ms visibility poll on each page. The
existing click-to-driver measurement, assertions and thresholds continue to
decide qualification. Compare both driver observations with the browser
frame and look for the same pattern on the same SHA before changing the
qualification sampler. The payment create samples also record the original
amount-field wait and the short-interval observation.

The mainline report for probe head `e48795a11` had identical driver return
times for both controls in each of ten cold samples. The controls remained
attached and no long task was observed between the ready frame and driver
confirmation. This is consistent with retry scheduling. The paired probe is
needed to distinguish scheduling lag from product latency in a real run.

The paired browser run 49707275840 at `a6b5dbc29` recorded five
cold-open samples with 7–9 ms between the first ready frame and the
bounded driver confirmation. The original confirmation landed 67–417 ms
after the frame. The payment amount wait saved a paired median of 228 ms.
The direct driver confirmation remains the measurement boundary for the
bounded method, and relative qualification fails closed across different
readiness protocols.

A diagnostic dispatch of this evidence commit uses its first parent as the
control. The checkout pair has identical frontend runtime and readiness
measurement code, so both reports use the bounded protocol. This diagnostic
does not qualify a mainline release.

The bounded wait races driver requests against the original deadline. A
never-returning locator test verifies the timeout even when visibility
requests do not resolve. This documentation commit keeps the tested browser
code identical to its first parent for the matched diagnostic.
