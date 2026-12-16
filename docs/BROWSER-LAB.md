# Browser wait strategies

Use web to open a page in Quicker’s own Chrome profile. Use page! to get fresh control references. A returned line like "w3 btn Calculate" can be used in the next batch.

~~~text
fill w2 "42"; click w3; wait page "Total 42"; page
~~~

The text must be a visible new outcome specific to the requested operation. If the text is already present, the wait will succeed immediately. When the outcome is unknown, omit the wait and Quicker will watch DOM mutations from before dispatch until a quiet period. Fast uses a 180 ms first-change window and 100 ms of quiet, Balanced uses 250 and 125, and Deliberate uses 400 and 175. A quiet page does not guarantee a pending server request has finished.

If an element has been replaced, renamed, disabled or covered, read page again before retrying. A dropped browser response can mean that an action already occurred. Check the new state before proceeding.

## Reproducing the measurements

From the Quicker folder run python -u -m benchmarks.browser_lab with Chrome, Node and a globally installed @playwright/mcp. It uses a temporary profile and a loopback test page. The benchmark never applies experimental policies to actual tasks. The candidate list contains four timing pairs and an event-driven text predicate. Each runs on immediate, delayed and two-stage updates. Any wrong result disqualifies the candidate. Covered, disabled and cloned elements are checked separately before timing.

Warm medians on this PC with seven repetitions per operation and Playwright MCP 0.0.83 were 17.06 ms for browser_snapshot versus 7.59 ms for unchanged Quicker page, and 572.00 ms for browser_click versus 115.47 ms for Fast click. The Quicker batch with a known result took 16.93 ms. Playwright's linked click snapshot was read outside the timed call. Quicker page replies are compact control deltas and Playwright snapshots include more detail. These measurements exclude model thinking time and real-site variability. No general speed ratio follows from one fixture.
