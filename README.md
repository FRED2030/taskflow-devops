# TaskFlow DevOps Platform

[![CI/CD](https://github.com/FRED2030/taskflow-devops/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/FRED2030/taskflow-devops/actions/workflows/ci-cd.yml)
[![Terraform](https://github.com/FRED2030/taskflow-devops/actions/workflows/terraform.yml/badge.svg)](https://github.com/FRED2030/taskflow-devops/actions/workflows/terraform.yml)

An end-to-end, production-style DevOps project: a containerised Python API shipped through
CI/CD, deployed to Kubernetes with GitOps, running on AWS infrastructure defined in Terraform,
and observed with Prometheus and Grafana.

## Architecture

```mermaid
flowchart LR
    dev[Developer] -->|git push| gh[GitHub repo]
    gh --> ci[GitHub Actions<br/>lint · test · helm lint · kubeconform]
    ci --> build[Docker build<br/>Trivy scan · smoke test]
    build -->|push| ghcr[(GHCR<br/>container registry)]
    build -->|commit new tag| values[helm/taskflow/values.yaml]
    values --> argo[ArgoCD]
    argo -->|sync| eks[EKS cluster<br/>ap-northeast-1]
    ghcr -->|pull| eks
    tf[Terraform<br/>VPC · EKS] -->|provisions| eks
    eks -->|/metrics| prom[Prometheus] --> graf[Grafana]
```

## Tech stack

| Area | Tools |
|---|---|
| Application | Python 3.13, FastAPI, Prometheus client |
| Containers | Docker multi-stage build, non-root user, healthcheck |
| CI/CD | GitHub Actions, Ruff, pytest (80% coverage gate), Trivy, GHCR |
| Kubernetes | Helm chart with HPA, PDB, probes, Ingress, ServiceMonitor, restricted security context |
| GitOps | ArgoCD with automated sync, prune and self-heal |
| Infrastructure as Code | Terraform, AWS VPC (3 AZs), EKS managed node group (Spot), tflint, Checkov |
| Observability | Prometheus, alert rules (error rate, p95 latency, availability), Grafana dashboard |
| Supply chain | Dependabot for pip, Docker, Actions and Terraform |

## Repository layout

```
app/                  FastAPI service (health, readiness, metrics, task CRUD)
tests/                pytest suite
Dockerfile            multi-stage, non-root image
docker-compose.yml    local stack: API + Prometheus + Grafana
helm/taskflow/        Helm chart for Kubernetes
argocd/               ArgoCD Application (GitOps)
terraform/            AWS VPC + EKS
monitoring/           Prometheus config, alert rules, Grafana dashboard
scripts/kind-up.sh    run the GitOps flow on a local kind cluster
.github/workflows/    CI/CD and Terraform pipelines
```

## Quick start

### 1. Run locally with monitoring

```bash
docker compose up --build
```

- API docs: http://localhost:8000/docs
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (the "TaskFlow API" dashboard is pre-loaded)

### 2. Run the tests

```bash
pip install -r requirements-dev.txt
ruff check . && pytest
```

### 3. GitOps on a local Kubernetes cluster (free)

Requires [kind](https://kind.sigs.k8s.io/) and kubectl.

```bash
./scripts/kind-up.sh
```

This creates a kind cluster, installs ArgoCD, and registers the app. ArgoCD then deploys the
Helm chart straight from this repository.

### 4. Deploy to AWS EKS (costs money)

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply
aws eks update-kubeconfig --region ap-northeast-1 --name taskflow-dev
```

Then install ArgoCD and apply `argocd/application.yaml` as in `scripts/kind-up.sh`.
Run `terraform destroy` when you finish: EKS and the NAT gateway are billed by the hour.

## How a change reaches production

1. A pull request runs lint, unit tests, `helm lint` and kubeconform schema validation.
2. Merging to `main` builds the image, scans it with Trivy (results go to the GitHub Security
   tab), smoke-tests the container, and pushes `ghcr.io/<owner>/taskflow-devops:sha-<commit>`.
3. The pipeline commits the new tag to `helm/taskflow/values.yaml`.
4. ArgoCD sees the commit and rolls out the new version with zero downtime
   (`maxUnavailable: 0`, readiness probes, PodDisruptionBudget).
5. To roll back, revert the deploy commit and ArgoCD syncs back to the previous image.

## Design decisions

- **GitOps over push-based deploys:** the cluster pulls its desired state from Git, so CI
  never holds cluster credentials and every deployment is an auditable commit.
- **Tokyo region and Spot nodes:** low latency for users in Japan, and a cheap dev cluster.
- **Single NAT gateway outside prod:** saves about $60/month per extra AZ in dev.
- **Hardened pods:** non-root, read-only root filesystem, all capabilities dropped,
  `RuntimeDefault` seccomp profile.

## Roadmap

- PostgreSQL via Amazon RDS, with the password in AWS Secrets Manager and External Secrets
- GitHub Actions OIDC role for `terraform plan` on pull requests
- Argo Rollouts canary releases driven by Prometheus analysis
- OpenTelemetry tracing

## License

MIT
