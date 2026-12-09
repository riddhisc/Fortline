# Fortline UI design

This document explains how the Fortline interface is organised, how colour is used, how the screens behave,
and which choices were made for usability. Observations about screens come from the running app; the
design-token tables are generated from the source files.

## 1. Purpose

Fortline is an **operations workspace**: it should let someone see what needs attention on a shipment in a few seconds,
then open the evidence (documents, journey, exceptions) without leaving the tool.

## 2. Layout and navigation

- **Left sidebar** (always visible on desktop) with the main areas: Overview, Ask Fortline, Exception desk, Approvals,
  Documents, Implementation, Integrations, Journey, Settings, Intake. The current page is highlighted.
- **Top bar** with the workspace label ("Import, export, control / Operations workspace"), a **Demo data** badge,
  and the signed-in user's initials.
- **Overview** opens with a short headline, two primary actions (**Open exception desk**, **Browse documents**) and a
  route panel summarising vessels, rail and road movements.
- **Documents** pairs a filterable table (by type and status) with a detail pane that shows the parse pipeline
  (uploaded, parsing / OCR, parsed) and a preview.

## 3. Colour system

Colour carries meaning; decoration is kept minimal.

| Role | How it is used |
| --- | --- |
| Dark surface | Page background and panels; text is light on dark for long sessions |
| Green accent | Brand colour, primary buttons, "live" and healthy states |
| Amber / orange | Warnings and degraded states, such as the **API offline** banner |
| Red | Errors and failed processing |
| Neutral greys | Borders, secondary text, disabled controls |

The exact values come from the source and are listed in section 5.

## 4. Interaction logic

- **Connection awareness:** if the API cannot be reached, a banner explains what is wrong, retries automatically
  every four seconds, and offers a **Retry now** button. This matters because the free host sleeps and needs about a minute to wake.
- **Demo data badge:** the interface always says when data is demo data, so nothing synthetic is mistaken for live operations.
- **Roles:** admins and analysts can change data; the viewer account is read-only.
- **Upload feedback:** the upload button is disabled while a file is being sent and a message confirms
  "Uploaded and queued for processing". The row then moves through the pipeline stages.
- **Empty and unavailable states:** screens that depend on Portline say that Portline is unavailable instead of showing invented numbers.

## 5. Design tokens (generated)

_This section was generated from the source files listed in the last column._

No CSS custom properties (`--name: value`) were found. Colours are written directly in the style rules, so the most-used literal colours are listed below instead.

### Most-used literal colours

| Colour | Times used |
| --- | --- |
| `#5de68f` | 10 |
| `#e8efed` | 3 |
| `#08100f` | 2 |
| `#123936` | 1 |
| `#91a6a3` | 1 |
| `#effff6` | 1 |
| `#aac5be` | 1 |
| `#8fa5a1` | 1 |
| `#b9cfca` | 1 |

### Fonts

- Web font loaded: **Inter**
- `font-family: Inter, ui-sans-serif, system-ui, sans-serif`
- `font-family: ui-monospace, SFMono-Regular, Menlo, monospace`


## 6. User-friendliness choices

- Plain-language labels and one consistent navigation across pages.
- Primary action first and visually strongest on each screen.
- Honest status messages (offline, queued, parsed, failed) rather than silent spinners.
- Filters for the two things people look for most in documents: type and status.
- A read-only viewer account so reviewers can explore without risk.

## 7. Accessibility and known gaps

- An automated accessibility suite exists in `tests/a11y`, but it is **not yet run in CI**, so no accessibility conformance is claimed.
- The documents list does not refresh itself after an upload; reload to see the final status.
- Voice input depends on the browser's speech recognition and is not available in every browser.
- The layout is designed for desktop first; small screens have not been audited.
