# k8s-helm-deploy

A small Python service packaged the way production Kubernetes workloads should be: a non-root container, a Helm chart with real probes and safe rollouts, per-environment values, and CI that installs the chart on a live cluster on every push.

**Stack:** Python 3.12 · Docker · Kubernetes · Helm 3 · kind · GitHub Actions · GitHub Container Registry · Prometheus metrics

## What it shows

| Area | How |
|---|---|
| **Container** | Slim, non-root image (UID 10001), read-only root filesystem, all Linux capabilities dropped, built-in `HEALTHCHECK` |
| **Probes** | Startup, liveness (`/healthz`) and readiness (`/readyz`) probes |
| **Zero-downtime rollouts** | `maxUnavailable: 0`; on SIGTERM the app stops reporting ready, drains, then exits |
| **Config & secrets** | Settings come from a ConfigMap, and pods restart automatically when it changes. Secrets come from an existing Secret and never appear in values files |
| **Scaling & availability** | HorizontalPodAutoscaler, PodDisruptionBudget, and anti-affinity to spread pods across nodes in prod |
| **Observability** | `/metrics` in Prometheus format, scrape annotations on pods, structured JSON logs |
| **Environments** | `deploy/values-dev.yaml` and `deploy/values-prod.yaml` layered on top of the chart defaults |

## CI/CD

```
push / PR ──► ruff + pytest ──► helm lint (default, dev, prod) ──► docker build
                                                                     │
                     kind cluster ◄── kind load image ◄──────────────┘
                          │
                helm install --wait ──► curl smoke test ──► helm upgrade (rolling update)

tag v*.*.* ──► build & push ghcr.io/kamalakar0415/hello-api:<version>
```

Every push really deploys the chart to a throwaway Kubernetes cluster (kind), checks the endpoints, and runs a rolling upgrade, so a broken chart can't reach `main`.

## Layout

```
app/main.py                 the service: /healthz /readyz /api/hello /metrics
tests/                      pytest tests against a running server
Dockerfile                  non-root runtime image
charts/hello-api/           Helm chart: Deployment, Service, ConfigMap, HPA, PDB
deploy/values-*.yaml        per-environment overrides
.github/workflows/          CI (test, lint, deploy to kind) and release (GHCR)
```

## Run it

```bash
# locally
python app/main.py
curl "http://127.0.0.1:8080/api/hello?name=you"

# tests
pip install pytest ruff && ruff check . && pytest -q

# on any cluster
helm upgrade --install hello-api charts/hello-api -f deploy/values-dev.yaml
kubectl port-forward svc/hello-api 8080:80
```

For prod, create the Secret first (for example with External Secrets or Sealed Secrets), then install:

```bash
helm upgrade --install hello-api charts/hello-api -f deploy/values-prod.yaml --set image.tag=0.1.0
```
