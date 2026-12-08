# Sales Crediting Accelerator

Streamlit app that runs as a **Databricks App**. Users upload input files, map
columns, set the crediting configuration and trigger the Databricks Job that
produces the sales-crediting output.

No VS Code or local setup is needed: the code lives in GitHub and Databricks
deploys it from there.

## Project layout

These files must be at the **root of the GitHub repo** (not inside a
sub-folder). Databricks looks for `app.yaml` at the root; if it can't find it,
the deploy fails with *"No command to run and no Python file found"*.

```
app.yaml                 <- tells Databricks how to start the app (required)
requirements.txt         <- extra Python packages (openpyxl for .xlsx uploads)
app.py                   <- Configure page (entry point): period, file upload and mapping, rules, levels, run
pages/                   <- Results, Customer level detail, QC report, Run history, Downloads
backend/                 <- Databricks client, upload logic, shared UI helpers
config/settings.py       <- ALL paths and IDs (read from environment variables)
config/required_*.py     <- required files and columns
assets/theme.css         <- all styling
.streamlit/config.toml   <- hides Streamlit's default page menu
```

## Configure page

Everything needed for a run is on one page, top to bottom: sales crediting period, the four input files
(PLPD, ZTT, open and closed demographics) with their column mapping, the demographic time period, the
territory conflict rule (and split), the four rule files (Specialty, Customer List, Distribution, ICD) with
their mapping, then the eligibility levels and the Run button.

Eligibility levels: each of Level 1, 2 and 3 takes one or more rules. Inside a level the rules are combined
with OR, and the levels are combined with AND. A rule can sit in one level only, and its file and columns are
required only while the rule is in a level. The saved `configuration.json` holds `levels`
(for example `{"1": ["distribution"], "2": ["speciality", "customer_list"], "3": ["icd"]}`); the notebook
reads it and builds the eligibility SQL from it, so the number of levels and the rules in them are not
hardcoded. The older on/off keys and `filter_levels` are still written so an earlier notebook keeps working.

## How configuration works

Nothing environment-specific is hardcoded. `app.yaml` fills two environment
variables from **App resources** you attach in the Databricks UI:

| Env var       | App resource (key) | Value it receives                                  |
|---------------|--------------------|----------------------------------------------------|
| `JOB_ID`      | Job (`job`)        | ID of the Sales Crediting job                      |
| `VOLUME_ROOT` | Volume (`volume`)  | `/Volumes/ic_implementation/ic_sales_crediting/sales_crediting` |

Attaching them as resources also grants the app's service principal the
permissions it needs automatically.

The app reads/writes these sub-folders of the volume (same as before):
`uploads/`, `config/`, `mapping/`, `output/latest/`.

---

## One-time setup

### 1. Put the code on GitHub (browser only)

1. Open your repository on github.com.
2. **Add file → Upload files**, then drag in the **contents** of this folder
   (select all the files and folders inside it), not the folder itself.
3. Commit to `main`. The repo's main page should now show `app.yaml`,
   `app.py` and `requirements.txt` right at the top level.
4. Check that `app.yaml` and `.streamlit/config.toml` are visible in the repo.
   If the `.streamlit` folder is missing, use **Add file → Create new file**,
   type `.streamlit/config.toml` as the name and paste:
   ```toml
   [client]
   showSidebarNavigation = false
   ```
5. Optional clean-up of old files no longer used: `te`, `test_sdk.py`,
   `backend/pipeline/_init_.py`, and any `__pycache__` folders.

### 2. Connect GitHub to Databricks (private repos only)

**Settings → Linked accounts → Git integration → GitHub**, then link your
account (or add a GitHub personal access token).

### 3. Create the Git folder in Databricks

1. **Workspace →** your user folder **→ Create → Git folder**.
2. Paste the repository URL, provider **GitHub**, then **Create Git folder**.

You now have e.g. `/Workspace/Users/<you>/Sales_Cred_Acc_Git_ready`.

### 4. Attach the App resources

**Compute → Apps →** your app (or **Create app → Custom**) **→ Edit →
App resources → + Add resource**:

- **Job** → select the Sales Crediting job → permission **Can manage run** →
  resource key **`job`**
- **UC Volume** → select `ic_implementation.ic_sales_crediting.sales_crediting`
  → permission **Can read and write** → resource key **`volume`**

Save. The keys must be exactly `job` and `volume` (they match `app.yaml`).

### 5. Deploy

On the app page click **Deploy**, choose the Git folder from step 3, then
**Deploy**. Open the app URL when the status is *Running*.

---

## Day-to-day: making a change

1. Edit the files on GitHub (pencil icon) **or** directly inside the
   Databricks Git folder and use the Git dialog to commit & push.
2. In the Databricks Git folder, click the branch name → **Pull**
   (skip if you edited inside Databricks).
3. On the app page, click **Deploy**.

### Alternative: deploy straight from GitHub (no Git folder)

Databricks Apps can also pull directly from the repo. On the app: **Edit →
Configure Git →** repo URL → then **Deploy → From Git →** branch `main`.
For GitHub you can enable **Auto deploy on push events**, so every commit to
`main` redeploys the app automatically. For a private repo, use
**Configure Git credential** on the app page to give the app's service
principal access.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Deploy fails: *"No command to run and no Python file found"* / *"Failed to load app spec"* | `app.yaml` and `app.py` are not at the repo root (e.g. they are inside a sub-folder). Move them to the root, or set **Source code path** to that sub-folder when deploying. |
| App shows a Python file instead of the UI / exits immediately | `app.yaml` is missing from the repo root. |
| `ModuleNotFoundError: openpyxl` | `requirements.txt` is missing or empty. |
| "JOB_ID is not configured" on Run Pipeline | Add the **Job** resource with key `job`, then redeploy. |
| `PERMISSION_DENIED` when uploading/saving | Add the **Volume** resource with **Can read and write**, key `volume`. |
| Deploy error about resource `job`/`volume` not found | The resource keys in the app don't match `app.yaml`. |
| Deploy can't read the source folder | Share the Git folder with the app's service principal (**Can Read**). |
| Old code still running after a change | You must **Pull** in the Git folder **and** click **Deploy** again. |

Logs: app page → **Logs** tab.
