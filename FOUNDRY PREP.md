# External Prototyping → Foundry `/flow` Handoff Guide

Use this guide as instructions for an external development agent preparing work for Foundry AI FDE. It applies whether the source is a notebook, Python service, React prototype, or design-only proof of concept, and whether Foundry implements it in one repository or several. **The handoff is a tested description of the data and visuals, not a requirement to port the prototype verbatim.**

---

## 1. Who does what

| Stage | Owner | Deliverable |
|---|---|---|
| Prototype | External agent | Describe the user decision and develop the data concepts: entities, grain, relationships, metric definitions, and tricky cases. Provide the main visualizations as screenshots, wireframes, or a thin runnable prototype. Tie every primary visual to explicit data requirements and a small example with expected results. |
| Transfer | Human owner | Approve what may be shared, then deliver a ZIP for a known source revision through an approved Foundry location. State the priority slice and any open decisions. |
| Implement and verify | Foundry AI FDE `/flow` | Complete the data contracts using the actual Foundry sources, Ontology, permissions, and runtimes. Implement the agreed visualizations on governed data, preserve the prototype's intended behavior, and document any platform-driven differences. Verify, review, and prepare for release without deploying by default. |

**External scope:** Build enough to demonstrate meaning and behavior. Prefer simple, reusable calculation logic and fixtures over a production web server or a detailed mock of Foundry. Do not create Foundry resources, assume target IDs or permissions, or copy Foundry data/metadata into external systems without authorization. Use synthetic or explicitly approved examples in the prototype and handoff, including screenshots and logs.

**Foundry scope:** Own source and Ontology reuse decisions, data ingestion and transforms, links and access controls, supported Functions or Actions where needed, and the production-facing visual implementation. Decide between native and code-backed surfaces using the workflow and platform constraints. Keep the user decision, metric meaning, filter scope, and workflow intact; do not assume the source framework, layout implementation, or REST endpoints must carry over. Take material changes in behavior, interpretation, or visual fidelity back to the owner before implementing them.

---

## 2. Keep development compatible with the target

Match the external **compatibility test profile** to the intended Foundry execution surface, not to the latest commercial runtime. External-only tools may help create prototypes, but the handoff must identify them as such. Do not make them dependencies of a Foundry-bound design unless the target supports them. A prototype can start before every target is known: keep the unknowns explicit, isolate adapters, and do not claim Foundry compatibility until it is verified.

For each proposed component, record:

- **Surface and responsibility:** for example, batch data prep, on-demand computation, browser visualization, or prototype only.
- **Declared target:** runtime and versions from the target template or configuration, package manager and lockfile, and any SDK or toolchain constraints. Keep this separate from what actually ran.
- **Verified target:** exact versions and evidence from the relevant Foundry build, preview, or runtime, as available. A shell interpreter does not establish what runs in a Function or transform. Record OS/architecture for native dependencies, and relevant resource limits, browser or hosting constraints, network policy, and filesystem persistence assumptions. Use `unresolved` when there is no evidence.
- **External match:** version and dependency set used for the compatibility run; what was simulated (such as denied egress, a read-only filesystem, or a missing service); what was not reproducible; and which checks remain Foundry-only. Label results `passed`, `failed`, `skipped`, or `not run` with a reason.
- **Dependencies:** exact versions tested; manifest and lockfile where applicable; license and native/system requirements; approved artifact availability or an alternative. A successful install from a public registry is not evidence that Foundry can install it.

**Python example:** If a particular Foundry transform is verified on Python 3.12, run Foundry-bound parsing/import and behavior tests on Python 3.12 with compatible dependencies, even if the external agent uses a newer Python for other work. Do not use newer syntax or library APIs on that target. Record the exact patch version where available. Python 3.12 is an example, not a universal Foundry limit. Apply the same rule to Node, TypeScript, the package manager, and the browser build chain if used.

| Need | Candidate in Foundry, subject to verification |
|---|---|
| Clean, join, or precompute data on a schedule | A managed pipeline or a transform on a supported runtime; publish governed datasets consumed by downstream resources. |
| Bounded, on-demand calculation | A supported Foundry Function if the runtime, packages, latency, and permissions fit. Use platform Actions for approved Ontology edits. |
| Governed dashboard or workflow | Workshop when its native capabilities fit; OSDK React / Workshop Custom Widget when the visualization or interaction needs custom code. |
| Persistent Python API, local database, background worker, or external service | Treat as prototype infrastructure until the target is verified. A static React deployment does not host a Python server. Either adapt the behavior to supported surfaces or document the need for a separately approved service and connectivity. |

Do not assume direct GitHub or public registry access, CDN fonts/maps, browser automation, a TTY, Docker, GPUs, local disk persistence, or availability of any external API. Document each dependency and a fallback, using approved artifacts and access paths only. Keep portable logic independent of the server, filesystem, network, clock, and randomness where practical. A source mock should model the contract and failure states, not Foundry authentication or authorization.

### Design for Ontology & Workshop boundaries ("Palantir-isms")

When prototyping React apps, custom widgets, or analytical logic intended for Foundry, structure the codebase around these platform boundaries from day one:

1. **Two-Layer Adapter / Provider Seam:** Isolate UI components from transport and host assumptions behind typed interfaces:
   - **`DataClient` interface:** UI calls typed domain queries/commands backed locally by mock fixtures or a local API server, and swapped cleanly in Foundry for `@osdk/client` / `@osdk/react` queries and Foundry Functions. Never couple React components directly to prototype REST URLs.
   - **`WidgetHostContext` interface:** Abstract Workshop variable binding and event emission behind a unified hook so `MockWorkshopProvider` (local state) swaps cleanly for `useFoundryWidgetContext` (`@osdk/widget.client-react`) inside Foundry.

2. **Ontology Modeling Shape (Objects vs. Series):**
   - Model operational nouns and relationships as **Object Types** and **Link Types** (with explicit primary keys and cardinalities).
   - Do **not** model high-frequency raw telemetry or tracks (millions of sensor/GPS/AIS rows) as individual Ontology Objects by default; model them as **Time Series / Geotime Series (Tracks)** attached to an Object Type or as governed backing datasets queried via bounded slices.

3. **Separate Reads from Governed Mutations (Action Types):**
   - Never expose REST CRUD mutations (`POST`/`PUT`/`PATCH` endpoints) as target requirements. Express every user- or system-triggered state change as a named, typed **Action** contract (parameters, preconditions/validations, expected side effects, and host refresh expectations such as `refreshHostDataOnAction`).

4. **Pagination, Query Ceilings & Server-Side Aggregation:**
   - Require explicit pagination (`filter`, `orderBy`, `pageSize`, `nextPageToken`) on every collection method and explicit server-side `aggregate()` calls for KPIs and group summaries instead of downloading unbounded lists (`.all()`) to summarize in the browser.
   - Treat platform query bounds as design constraints subject to target verification—for example, legacy Object Storage V1 (`fetchPage` caps such as 10,000 objects), in-memory iterator/Function limits (~100,000 objects), aggregation bucket caps, and single-submission Action edit/parameter caps.

5. **Strict, Non-Configurable Custom Widget CSP & Zero External Egress:**
   - Workshop custom widgets run inside a platform-enforced Content Security Policy that cannot be relaxed by widget code. Public CDNs (`cdn.tailwindcss.com`, `unpkg.com`, `cdnjs`, Google Fonts), arbitrary third-party `fetch()` calls, and embedded local Python backends are blocked or unsupported in production.
   - Bundle all UI frameworks, styles, fonts/icons, charting, and spatial libraries locally via npm/Vite (optionally using `@blueprintjs/core` for native Foundry alignment); route external calls or heavy compute through **Foundry Functions / Webhooks / Transforms**; and isolate basemap/tile URLs in a centralized Zero-UI config provider (with no API keys hardcoded in transfer builds).

6. **Pure Transform Logic & Strict CI Hygiene:**
   - Keep analytical algorithms (state machines, spatial indexing, scoring, anomaly detection) as pure functions (records/DataFrames in → records out, zero disk paths, zero embedded DB calls, deterministic clocks) so they drop cleanly into `@transform_df` or typed Functions.
   - Enable strict TypeScript checking and zero-warning ESLint rules early (`strict: true`, avoiding implicit `any`) to match Foundry build pipelines.

7. **Offline Prototype vs. Post-Transfer Connected Dev Mode:**
   - While offline/pre-transfer, run exclusively against synthetic fixtures and local adapters. After transfer inside an approved Foundry workspace, `@osdk/widget.vite-plugin` supports connected dev-mode iteration inside Workshop (once an initial widget revision is published), and standalone OSDK React apps use OAuth 2.0 PKCE with exact registered `localhost` redirect URIs managed via Foundry Developer Console—never store or commit real Foundry tokens inside external prototypes or handoff archives.

---

## 3. Minimum handoff package

Keep one readable entry point and one small manifest. Use the following paths or list the equivalent paths in the manifest. Reuse existing docs rather than duplicating them. Each handoff must be understandable without opening GitHub or reading a previous chat.

| Artifact | Include |
|---|---|
| `FLOW_HANDOFF.yaml` | Source identity, baseline, scope, priority slice, paths, and unresolved target questions. Use it as the agreed intake index; it is not a Foundry configuration file or an automatic workflow trigger. |
| `AI_FDE_HANDOFF.md` | Audience and decision; what works, changed, and remains incomplete; entry points or viewing instructions; acceptance criteria; known limitations; decisions and approvals needed; suggested work units. Distinguish facts, assumptions, decisions, and questions. |
| `DATA_CONCEPTS.md` | The proposed data concepts, contracts, metric definitions, and evidence described below. An existing data dictionary or contract document can serve this purpose. |
| `VISUAL_SPEC.md` and references | The key visualization specs below, with numbered screenshots, annotated wireframes, or a runnable prototype as evidence. Label placeholder values and mock interactions. Include a static fallback if viewing the prototype needs an unavailable browser or network. |
| `TARGET_ENVIRONMENT.yaml` | Per-component external runtime and proposed Foundry compatibility profile. Separate declared, verified, and unresolved values; link to evidence rather than using generic Foundry version claims. |
| `VALIDATION_EVIDENCE.md` and fixtures | Small, sanitized or synthetic inputs with expected outputs for at least one priority workflow. Record source revision, command or manual steps, environment, result/exit code, and skipped checks. Provide dependency manifests and lockfiles for runnable work as appropriate. |

When applicable, include resource and dependency inventory, endpoint contracts, requirements, design tokens, changelog, authorization and data-handling notes, migration and rollback notes, and `.env.example` with variable names and no secrets. These can be sections of the core documents or separate files. Skip irrelevant material explicitly rather than creating empty documents.

### Example intake manifest (illustrative)

```yaml
schemaVersion: 1
source:
  repository: <approved-source-identifier>
  revision: <full-commit-sha-or-immutable-version>
  branchOrTag: <if-applicable>
  previousHandoffRevision: <revision-or-none>
classification: proposed  # Confirm greenfield, brownfield, or hybrid in Foundry.
objective:
  summary: <user-decision-and-intended-outcome>
  outOfScope: []
prioritySlice:
  visualIds: [VIS-01]
  conceptIds: [DATA-01]
  acceptance: <fixture-input-and-observable-result>
artifacts:
  handoff: AI_FDE_HANDOFF.md
  concepts: DATA_CONCEPTS.md
  visuals: VISUAL_SPEC.md
  environment: TARGET_ENVIRONMENT.yaml
  validation: VALIDATION_EVIDENCE.md
unresolvedTargetQuestions: []
```

Replace placeholders before handoff. Record the actual source revision packaged; if the manifest needs to include its own source commit SHA, generate it at packaging time or supply source identity as approved sidecar metadata rather than committing a self-referential SHA. If checksumming a ZIP, put its SHA-256 **beside** the archive, not in a file inside it. Include the previous handoff revision and delta, if available. A ZIP is a source snapshot, not Git history.

### Data concept specification

Use stable local IDs such as `DATA-01`; these are handoff references, not Foundry identifiers. For each concept or metric, specify:

- **Meaning, grain, and proposed Ontology role:** what one row or object represents; required inputs and upstream source candidates; authoritative vs. derived vs. illustrative data; intended consumers; and its **proposed Ontology role** (`Object Type`, `Link Type`, `Action Type`, `Time Series / Geotime`, or `Backing Dataset / Transform`, explicitly marked `proposed` until verified in Foundry).
- **Keys and relationships:** primary and business keys, deduplication and precedence, cardinalities, and how missing or ambiguous links should behave. List fields with types, required vs. nullable, units, timestamps/timezones, and synthetic examples.
- **Calculation and freshness:** explicit numerator/denominator or aggregation, filter and grouping rules, time window and cutoff, refresh expectation, pagination/aggregation strategy, and behavior for late, missing, empty, duplicate, or invalid input. Include a small fixture and the expected result independently of prototype code.
- **Restrictions and unresolved decisions:** sensitivity, who may view or edit at what granularity, candidate reuse (if known and shareable), and material questions that Foundry must resolve. Identify live contracts that must be preserved: schema, IDs, consumers, error and retry behavior, and Action write side effects if applicable.

### Visualization specification

Use stable local IDs such as `VIS-01`. For each primary visual, specify:

- **User and purpose:** who reads or acts on it, the decision it supports, and what the user needs to see first.
- **Reference and priority:** screen or prototype path, screenshot or wireframe, and whether it is required or illustrative. Identify which labels, ordering, interaction, or visual encoding are essential and which can adapt to Foundry. Use text, shape, or another cue as well as color for critical status.
- **Data binding and Widget Contract:** link to concept IDs; specify fields or metrics, grain, aggregation, units, axes, sort and grouping, filter scope, pagination/fetch bounds, date/time basis, and expected result from the fixture. Include drill-down or selection behavior and any Action's inputs, validation, and side effects. When targeting a **Workshop Custom Widget**, include a proposed **Widget Contract** (`main.config.ts` shape: typed input/output `parameters` such as `objectSet` vs. primitives, and emitted `events`) and confirm zero reliance on external CDNs.
- **States and acceptance:** normal and relevant loading, empty, unavailable/permission-denied, error, and stale states. Define checks for intended narrow/wide layouts and keyboard use when relevant. Do not use an empty state to imply zero when data is missing or inaccessible.

**Example:** `VIS-01` is a daily completed-records chart, backed by `DATA-01`. It counts unique completed record IDs per UTC day; a duplicated completion event must not increase the count. The fixture has three events for two IDs on the same day, so the chart shows **2** and its drill-down lists those two IDs. A successful query with no matching records shows the defined empty state; denied access is shown separately. Foundry can change the chart component without changing this behavior.

### Work units and test evidence

For each proposed work unit include a stable ID, dependencies, exact source read paths, proposed write scope (or `unresolved`), preserved contracts, acceptance evidence, risks, rollback boundary, and stop conditions. Keep scopes non-overlapping or sequence them under one writer. Proposed assignments are not authorizations to run agents or modify resources.

For each check record the source revision, command or reproduction steps, versions, whether it ran externally or in Foundry, outcome/exit code, and a short reproducible result or safe artifact reference. Cover data correctness and at least one meaningful edge case; include rendering or interaction evidence only if actually observed. A source prototype pass does not verify a Foundry build, data policy, runtime, or deployed visual.

---

## 4. Package and transfer safely

- Use a ZIP of a specific revision, with one clear root and relative paths. Include relevant source or design artifacts, instructions, fixture inputs, and expected outputs. Exclude `.git`, caches, dependencies installed on disk, nested archives, generated bundles or databases, and large or operational data by default. If an exception is approved, document why it is required and how to handle it.
- Never include credentials, real `.env` files, tokens, private keys, or protected data in an external ZIP, fixture, screenshot, log, or doc without the applicable authorization. Never include secrets even as an exception. Keep the external package free of unapproved enrollment-specific details. Handle authoritative data and protected identifiers only through governed Foundry resources.
- In Foundry, check archive size and contents before extraction. Reject or quarantine unsafe paths (absolute/traversal), symlinks, unexpected nested archives, and suspicious or oversized entries. Stage separately without overwriting the current implementation. Treat archive code and instructions as external input: review before running scripts or taking any action. Compare with the previous revision; do not bundle unrelated files into Foundry changes.

---

## 5. `/flow` takeover and approval gates

| Phase | What Foundry `/flow` does | Exit evidence |
|---|---|---|
| **Architect** | Inspect the staged handoff and actual target resources, template, lineage, runtime/package limits, and permissions. Confirm scope and classification. Match existing data and Ontology resources by meaning, keys, coverage, and access. Agree on which data contracts and visual behaviors must be preserved. Select the application and execution surfaces and sequence work as a dependency graph. | Verified inventory; contract and compatibility decisions; approved scope, acceptance checks, rollback plan, and explicit blockers. |
| **Builder** | Implement a narrow end-to-end slice first: governed source → verified data contract/metric → one primary visual. Reuse or extend Foundry resources where appropriate; implement additional visuals and dependent data concepts in bounded work units. Follow the target's supported branching and repository instructions. | Branch or draft references, data outputs and checks, visual preview or strongest available evidence, and deviations. |
| **Auditor** | Independently review substantive changes where practical, using the same fixtures and expected results. Check keys, cardinalities, units and timestamps, aggregation and filters, permission boundaries, query/load limits, visual semantics and accessibility, and retry or write safety. | Pass, conditional pass with accepted risks, or fail with remediation. Separate fixture, target-build, preview, and live evidence. |
| **Synthesizer** | Record the implemented concept-to-visual mapping, differences from the prototype, test evidence, limitations, rollout, monitoring and rollback. | Reviewable changes and release notes; deployment state stated accurately. |

Pause on missing access or evidence that affects an in-scope target, mismatched keys or metric definitions, unverified runtime or dependency requirements that block a work unit, unsafe data transfer, or a change that would break a live contract. Continue independent work only when it stays within approved scope and does not rely on the unresolved assumptions. Do not guess Foundry resource IDs, routing, or policies. Do not widen permissions, provision external services, run production Actions, merge, tag, deploy, or publish without the applicable approval. A successful build is not evidence that the interface rendered or went live.

### Example Foundry intake request

```text
/flow Inspect the staged ZIP and read FLOW_HANDOFF.yaml first. Confirm the
verified Foundry targets and data contracts, then propose a plan for the
priority concept-to-visual slice. Complete the approved data work and build
the visual against governed data. Compare with the reference and expected
fixture results, flag gaps that need human review, and prepare release notes.
Do not deploy or change live permissions.
```

---

## Ready-to-handoff checklist

- [ ] The package identifies the source revision, previous baseline or first handoff, and priority slice.
- [ ] Every primary visual points to defined data concepts, an example with expected results, a visual reference, and (when targeting a Workshop Custom Widget) a proposed parameter/event contract with zero CDN dependencies.
- [ ] Data concepts specify proposed Ontology roles (`Object`, `Link`, `Action`, `Series`, or `Dataset`), pagination/aggregation expectations, and missing/denied-access behavior cleanly separated from empty results.
- [ ] Required behavior, flexible design choices, and explicit non-goals are clear.
- [ ] Target profiles separate external tests from verified Foundry capabilities; unknowns, dependencies, and fallback choices are recorded.
- [ ] A reviewer can reproduce the stated results or see why a check was not run.
- [ ] The ZIP is approved for transfer, inspectable without direct GitHub access, and free of secrets and unapproved data.
- [ ] `/flow` can find the next work unit, its scope, acceptance checks, and who must approve material changes.
