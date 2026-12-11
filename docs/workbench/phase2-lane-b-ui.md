# Studio Workbench UI

Open the Studio Workbench from the Bambuddy sidebar or at `/workbench/studio`. It shows the local Bambu Studio installation, writes selected settings into a project copy, slices a saved project, and checks the slice result against the candidate. The H2C panel previews the pending CLI remap workflow.

Project fields take paths on the Bambuddy host under a configured Workbench storage root. The settings form accepts scalar key/value edits and zero-based filament edits. It can ask Studio to reopen the candidate and report any tracked settings that changed. The check form carries forward the latest settings candidate and slice result, including the slice status, output path, and estimates.

When authentication is enabled, the route and sidebar entry require either `library:read` or `library:upload`. Viewing status and checking results require `library:read`. Writing settings, slicing, and remapping require `library:upload`. Local Bambu Studio only - nothing is sent to a printer.

All locales carry English Workbench Studio labels for this lane. The locale parity check allows identical English text within `workbenchStudio` and still checks that its keys, placeholders, and plurals match. Remove the exception once the labels are translated.

## Live and mock requests

- Status, settings, slice, and check call the real `/api/v1/workbench/studio` routes by default.
- Set `VITE_WORKBENCH_STUDIO_MOCK=1` to use fixtures for all five calls. Mock results show a **Mock data** badge. Fixture paths and hashes describe sample data.
- Remap uses a fixture by default. With global mock mode off, set `VITE_WORKBENCH_STUDIO_REMAP_LIVE=1` to send the provisional request. Both flags are Vite environment variables and accept the literal value `1`.

## Adopt lane A's remap contract

1. Confirm the published remap route, request fields, response fields, and permission for issue #156.
2. Update the provisional endpoint and types in `frontend/src/api/workbenchStudio.ts`. Adjust the H2C form and results if the contract differs, then update the fixture and tests.
3. Verify the finalized contract against lane A before promoting remap to the normal live path. Remove the provisional markers and update the flag behavior, badge copy, and this guide to match the finalized integration.

## Run the frontend checks

Run these commands from `frontend` using the checkout's installed dependencies.

```powershell
npx tsc -b
npx vitest run src/__tests__/api/workbenchStudio.test.ts src/__tests__/pages/WorkbenchStudioPage.test.tsx
npx vitest run
npm run check:i18n
```

The targeted tests cover the API requests with stubbed fetch, HTTP 400 error details, mock selection, and rendering with mock data. These checks use the test runner and do not invoke Bambu Studio.
