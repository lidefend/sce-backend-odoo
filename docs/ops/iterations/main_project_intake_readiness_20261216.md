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
