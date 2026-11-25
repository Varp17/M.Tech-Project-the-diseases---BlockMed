# BlockMed research dashboard

React and Vite interface for the local BlockMed research server. The dashboard distinguishes synthetic experiment results from actual image inputs. Images return an uncalibrated research class score only when a compatible offline research model is configured; otherwise the server abstains. No displayed score supports clinical diagnosis. Synthetic test accuracy and F1 do not measure clinical performance.

From this directory:

```sh
npm ci
npm run dev
npm run build
npm run lint
npm test
```

The development server uses the `/api` proxy configured in `vite.config.js`. The Python launcher serves the production bundle from `dist`.

`src/api.js` centralizes bounded requests, validation errors, cancellation, and response-generation checks. New predictions and input changes invalidate older in-flight results, even when an underlying request completes after cancellation. Image disease selection is compatible with its modality and independent of synthetic sample filters. Versioned synthetic results are hidden after telemetry reports a newer checkpoint. Telemetry polling waits for its previous request to finish. Mutations are never automatically retried after a timeout.

The annotation review tab creates and updates metadata through `/api/annotations`, handles optimistic revisions, and exports reviewed manifests. Real images are fingerprinted with SHA-256 in the browser; the registry stores metadata without retaining image files. Use pseudonymous patient/site identifiers and independently established reference labels. Patient and image split restrictions are enforced by the backend. The local review status records an operator assertion, not authenticated clinical approval.

The Node tests cover response ordering, selection cancellation, obsolete errors, abstention display rules, API validation messages, and mutation timeout behavior. They require no additional test dependencies.

The optional `e2e/smoke.cjs` runner uses Playwright and an installed Chrome to
exercise the actual dashboard against a disposable API/database. It creates
clearly labelled QA annotations, checks revisions/export/split protection,
inspects image abstention and captures desktop/mobile screenshots. Run it with
`node frontend/e2e/smoke.cjs <playwright-package-path> http://127.0.0.1:8765`
from the repository root. Playwright is an optional external test dependency;
the application and Node regression tests do not require it.
