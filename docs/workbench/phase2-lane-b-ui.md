# Studio Workbench UI

Open **Studio Workbench** from the Bambuddy sidebar or at `/workbench/studio`.

1. Choose a saved Bambu Studio `.3mf` from your device.
2. Select **Prepare a copy** to store a separate working file with the project's saved printer preset and settings.
3. Select **Slice and verify** once Bambu Studio is ready. Workbench checks the sliced file against the prepared copy and offers a download when verification passes.

**Advanced tools** contains the Studio status details and the individual settings, slice, check, and remap forms. Their project fields take paths on the Bambuddy host under a configured Workbench storage root. The settings form accepts scalar key/value edits and zero-based filament edits. It can ask Studio to reopen the candidate and report any tracked settings that changed.

When authentication is enabled, the guided workflow requires `library:read` and `library:upload`. The route and advanced tools are available with either permission. Viewing status and checking results require `library:read`. Writing settings, slicing, and remapping require `library:upload`. The workflow runs local Bambu Studio and returns a file for review.

Workbench Studio labels are translated in every supported locale. The locale parity check validates their keys, placeholders, and localized text.

## Live and mock requests

- Guided preparation, slicing, verification and download use the live `/api/v1/workbench/studio` routes by default. The advanced tools use the same API prefix.
- Set `VITE_WORKBENCH_STUDIO_MOCK=1` to use fixtures. The page shows a **Mock data** badge in this mode. Fixture paths, hashes, and results describe sample data.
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

Include any other changed frontend files in the ESLint command. The targeted tests use stubbed requests and cover the guided flow, download gating, HTTP error details, and the advanced slice and remap forms.

## Independent guided workflow check on Pal's Linux VM

The Windows run passed 193 targeted frontend tests and 82 targeted backend tests. With Studio 02.09.02.62, the 20 mm P1S cube passed browser verification and downloaded successfully. Its estimate was 15 min 6 s and 3.72 g. Pal's Linux run is pending. Record its own estimate and hashes. Use the checkout's Node dependencies and a Python venv with `requirements.lock` and `requirements-dev.txt` installed. Start from the repository root.

```bash
python -m pytest -q \
  backend/tests/integration/test_workbench_studio_api.py \
  backend/tests/integration/test_workbench_studio_remap_api.py \
  backend/tests/integration/test_workbench_studio_prepared_api.py \
  backend/tests/unit/test_workbench_serve.py \
  backend/tests/unit/test_workbench_studio_discover.py \
  backend/tests/unit/test_workbench_studio_remap.py

cd frontend
npx vitest run \
  src/__tests__/api/workbenchStudio.test.ts \
  src/__tests__/pages/WorkbenchStudioPage.test.tsx \
  src/__tests__/pages/SettingsPage.test.tsx \
  src/__tests__/components/Layout.test.tsx
npm run typecheck
npm run check:i18n
unset VITE_WORKBENCH_STUDIO_MOCK
npx vite build --outDir dist
node scripts/check-browser-baseline.mjs dist/assets
export STATIC_DIR="$PWD/dist"
cd ..
```

Use the VM's installed Bambu Studio 2.9.2.65 executable and BBL profiles directory. Replace the two example paths below with the VM paths. The build above uses the live API. A separate build with `VITE_WORKBENCH_STUDIO_MOCK=1` exercises the mock UI. To smoke-test the bundle shipped in the PR, point `STATIC_DIR` to the checkout's `static` directory.

The commands below create a scratch database and mark its first-run setup complete with authentication disabled. The fixture runs on loopback with no accounts or printers configured.

```bash
export WORKBENCH_STUDIO_BIN=/path/to/bambu-studio
export WORKBENCH_STUDIO_PROFILES=/path/to/resources/profiles/BBL
export WORKBENCH_VALIDATION="$(mktemp -d)"
export DATA_DIR="$WORKBENCH_VALIDATION/data"
export LOG_DIR="$WORKBENCH_VALIDATION/logs"
export TMPDIR="$WORKBENCH_VALIDATION/temp"
export DATABASE_URL="sqlite+aiosqlite:///$DATA_DIR/bambuddy.db"
mkdir -p "$DATA_DIR" "$LOG_DIR" "$TMPDIR" "$WORKBENCH_VALIDATION/fixture" "$WORKBENCH_VALIDATION/downloads"
printf 'Validation directory: %s\n' "$WORKBENCH_VALIDATION"

python - <<'PY'
import asyncio
import os
from pathlib import Path

from backend.app.core import database
from backend.app.core.db_dialect import upsert_setting
from backend.app.models.settings import Settings
from backend.app.services.workbench_studio import studio_cli
from scripts.workbench.qualify_save import _write_unit_cube_stl


async def initialize_scratch_database():
    await database.init_db()
    async with database.async_session() as session:
        await upsert_setting(session, Settings, 'setup_completed', 'true')
        await upsert_setting(session, Settings, 'auth_enabled', 'false')
        await upsert_setting(session, Settings, 'check_updates', 'false')
        await upsert_setting(session, Settings, 'announcements_enabled', 'false')
        await session.commit()
    await database.engine.dispose()


asyncio.run(initialize_scratch_database())
fixture = Path(os.environ['WORKBENCH_VALIDATION']) / 'fixture'
cube = _write_unit_cube_stl(fixture / 'cube-20mm.stl')
presets = studio_cli.stage_presets(
    fixture, 'Bambu Lab P1S 0.4 nozzle', '0.20mm Standard @BBL X1C', ['Bambu PLA Basic @BBL X1C'],
)
export = studio_cli.export_project([cube], presets, 'p1s-cube.3mf', fixture)
if not export['ok']:
    raise SystemExit(export['result'])
PY

sha256sum "$WORKBENCH_VALIDATION/fixture/p1s-cube.3mf" > "$WORKBENCH_VALIDATION/source.sha256"
python -m backend.app.workbench_serve --host 127.0.0.1 --port 8012
```

Open `http://127.0.0.1:8012/workbench/studio` and confirm in the browser's Network panel that `GET /api/v1/workbench/studio/status` returns HTTP 200. If 8012 is occupied, use a free loopback port starting at 8013 and update the URL. Confirm the Studio version and select `fixture/p1s-cube.3mf` from the printed validation directory. Run **Prepare a copy** and confirm the P1S preset and that the download action is absent. Select **Slice and verify** and confirm matching settings, unchanged source, and estimates. Use **Download verified slice** and put the downloaded file in the validation directory's `downloads` folder. Keep the test instance free of printer connections.

After stopping the local server with Ctrl+C, compare the original with the saved copy and the browser download with the server's verified output. Record the Studio version, test counts, input and output hashes, and the verification result from the Linux run.

```bash
sha256sum -c "$WORKBENCH_VALIDATION/source.sha256"
prepared=$(find "$DATA_DIR/workbench-prepared" -type f -name 'source.3mf' -print -quit)
verified=$(find "$DATA_DIR/workbench-prepared" -type f -name 'verified.gcode.3mf' -print -quit)
download="$WORKBENCH_VALIDATION/downloads/p1s-cube.gcode.3mf"
cmp "$WORKBENCH_VALIDATION/fixture/p1s-cube.3mf" "$prepared"
cmp "$download" "$verified"
sha256sum "$download" "$verified"
python -m zipfile -t "$download"
```
