# Studio Workbench UI

Open the Studio Workbench from the Bambuddy sidebar or at `/workbench/studio`. It shows the local Bambu Studio installation, remaps a project copy to another printer's presets, writes selected settings into a project copy, slices a saved project, and checks the slice result against the candidate.

Project fields take paths on the Bambuddy host under a configured Workbench storage root. The settings form accepts scalar key/value edits and zero-based filament edits. It can ask Studio to reopen the candidate and report any tracked settings that changed. The check form carries forward the latest settings candidate and slice result, including the slice status, output path, and estimates.

When authentication is enabled, the route and sidebar entry require either `library:read` or `library:upload`. Viewing status and checking results require `library:read`. Writing settings, slicing, and remapping require `library:upload`. Local Bambu Studio only - nothing is sent to a printer.

Workbench Studio labels are translated in every supported locale. The locale parity check validates their keys, placeholders, and localized text.

## Live and mock requests

- Status, settings, slice, check, and remap call the live `/api/v1/workbench/studio` routes by default.
- Set `VITE_WORKBENCH_STUDIO_MOCK=1` to use fixtures for all five calls. The page shows a **Mock data** badge in this mode. Fixture paths, hashes, and results describe sample data.
- Studio calls can take several minutes. The UI shows a busy state while they run. The shared frontend client leaves the request open without an application timeout.

## Serve a local production build

Run the build from `frontend`. Use the ignored `dist` directory for a local bundle.

```powershell
.\node_modules\.bin\vite.cmd build --outDir dist
node scripts/check-browser-baseline.mjs dist/assets
$env:STATIC_DIR = (Resolve-Path dist).Path
```

With `STATIC_DIR` set to the build directory, start Bambuddy from the repository root and open `/workbench/studio`. The production build uses the live API by default.

## Remap or repair a project

1. Enter the saved project's path and the target printer. The printer defaults to `Bambu Lab H2C`. If Slice lists saved nozzle-state problems, select **Remap / repair** to fill in the path from that slice.
2. Leave the optional machine, process, and filament fields blank to let Studio match system presets. To override the filament presets, enter one for each project filament in slot order, separated by commas or line breaks.
3. Run the remap with slice verification enabled to check that Studio can slice the saved project. The final lane A contract uses `POST /api/v1/workbench/studio/remap` to remap and save the copy. The result shows the chosen presets, preserved process and filament edits, nozzle state before and after, and the settings check. When verification runs, the result also shows the re-slice status and available estimates.
4. Select **Use for Settings and Slice** to fill both forms with the checked project's path. A successful Settings write on that project fills Slice with the new candidate unless you have edited the Slice path.

## Run the frontend checks

Run these commands from `frontend` using the checkout's installed dependencies.

```powershell
npx tsc -b
npx vitest run src/__tests__/api/workbenchStudio.test.ts src/__tests__/pages/WorkbenchStudioPage.test.tsx src/__tests__/pages/SettingsPage.test.tsx src/__tests__/components/Layout.test.tsx
npm run check:i18n
npx eslint src/api/workbenchStudio.ts src/pages/WorkbenchStudioPage.tsx src/__tests__/api/workbenchStudio.test.ts src/__tests__/pages/WorkbenchStudioPage.test.tsx
```

Include any other changed frontend files in the ESLint command. The targeted tests cover API requests with stubbed fetch, HTTP 400 error details, live and mock remap selection, and the slice repair path. They do not invoke Bambu Studio.
