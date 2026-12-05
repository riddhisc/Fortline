# Fortline go-live checklist

This is a click-by-click checklist for the Fortline repository only. Portline remains a separate
system and is connected only when its endpoint and credentials are supplied.

## 1. Prepare the repository

1. Open GitHub and select `riddhisc/Fortline`.
2. Confirm the deployment branch is `main`.
3. Do not add database passwords, JWT secrets, API keys, or Portline secrets to git.

From Windows Command Prompt:

```cmd
cd /d C:\Users\riddh\OneDrive\Desktop\Projects\Nexus_fde
git switch main
git pull --ff-only
python -m pytest tests\contract -q
```

## 2. Create Neon

1. Sign in to Neon and create a project.
2. Create or select the application database.
3. Copy the pooled or direct connection string.
4. Keep `sslmode=require` in the value.
5. Paste it into the Render API service as `DATABASE_URL`; never paste it into a committed file.

## 3. Create the Render API

1. In Render, choose **New → Web Service** and connect `riddhisc/Fortline`.
2. Select branch `main`.
3. Set **Runtime** to **Docker**, **Root Directory** to `.`, and **Dockerfile Path** to `./Dockerfile`.
4. Select the **Free** instance and set the health check path to `/health`.
5. Add the API variables from [`DEPLOY_RENDER.md`](DEPLOY_RENDER.md).
6. Set `RUN_WORKERS_IN_PROCESS=true`; do not create a separate worker service.
7. Deploy and confirm migration completion, API startup on `0.0.0.0:$PORT`, and one in-process document worker.
8. Open `https://<api-service>.onrender.com/health` and then `/ready` after wake-up.

## 4. Create the Render static site

1. Choose **New → Static Site** and select the same repository and `main` branch.
2. Set **Root Directory** to `.`, build command to `cd frontend && npm ci && npm run build`,
   and publish directory to `frontend/dist`.
3. Set build-time `VITE_API_URL` to the API origin.
4. Add a rewrite from `/*` to `/index.html`.
5. Deploy and confirm the browser can reach `/health` without exposing any secret.

## 5. Connect Portline (optional)

1. Copy the five Portline connection values into Render's secret environment-variable UI.
2. Redeploy the API and check the Fortline Integrations screen.
3. Confirm a Portline-unavailable state is shown when the service is asleep or disconnected; the UI
   must not fabricate operational data.

## 6. Smoke test

From Windows Command Prompt, replace only the placeholder URL:

```cmd
curl -i https://<api-service>.onrender.com/health
curl -i https://<api-service>.onrender.com/ready
```

Use the viewer account for a read-only smoke test. Free instances may sleep and cold starts may take
about a minute; repeat the health check after the service wakes.

## Paste sheet

Leave this section blank in the repository. Fill it only in a private password manager or deployment ticket.

```text
Render API URL:
Render static-site URL:
Neon project/database:
Portline base URL:
Deployment date/time:
Operator:
```

## Honest limitations

The free deployment uses ephemeral local document storage, so uploaded files may disappear after a
restart. Database metadata is retained. Portline, carrier, customs, vessel, and LLM behavior is real
only where an external integration is configured; demo scenarios and fake-provider answers are simulated.
