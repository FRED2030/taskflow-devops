# TaskFlow DevOps Platform

[![CI/CD](https://github.com/FRED2030/taskflow-devops/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/FRED2030/taskflow-devops/actions/workflows/ci-cd.yml)
[![Terraform](https://github.com/FRED2030/taskflow-devops/actions/workflows/terraform.yml/badge.svg)](https://github.com/FRED2030/taskflow-devops/actions/workflows/terraform.yml)

An end-to-end, production-style DevOps project: a containerised Python API backed by
PostgreSQL, shipped through CI/CD, deployed to AWS EKS with GitOps, provisioned with
Terraform, and observed with Prometheus and Grafana.

## Architecture

```mermaid
flowchart LR
    dev[Developer] -->|git push| gh[GitHub]
    gh --> ci[GitHub Actions<br/>lint · tests on Postgres · helm · kubeconform]
    ci --> build[Docker build<br/>Trivy scan · smoke test]
    build -->|push| ghcr[(GHCR)]
    build -->|commit image tag| gh
    gh -->|watches| argo[ArgoCD]

    subgraph aws[AWS ap-northeast-1]
      alb[Application<br/>Load Balancer]
      subgraph eks[EKS cluster]
        argo --> app[TaskFlow pods<br/>HPA · PDB]
        argo --> mon[Prometheus<br/>Grafana]
        eso[External Secrets]
        lbc[AWS LB Controller]
      end
      rds[(RDS PostgreSQL)]
      sm[Secrets Manager]
    end

    user[User] --> alb --> app
    lbc -. creates .-> alb
    sm --> eso -->|K8s Secret| app
    app --> rds
    mon -->|scrapes /metrics| app
    tf[Terraform] -. provisions .-> aws
```

## Tech stack

| Area | Tools |
|---|---|
| Application | Python 3.13, FastAPI, PostgreSQL (psycopg 3 with a connection pool), Prometheus metrics |
| Containers | Docker multi-stage build, non-root user, healthcheck |
| CI/CD | GitHub Actions, Ruff, pytest against a real Postgres (100% coverage), Trivy, GHCR |
| Kubernetes | Helm chart: HPA, PDB, liveness and readiness probes, ALB Ingress, restricted security context |
| GitOps | ArgoCD app of apps with automated sync, prune and self-heal |
| AWS infrastructure | Terraform: VPC over 3 AZs, EKS 1.35 on Spot nodes, RDS PostgreSQL 17, Secrets Manager |
| Cluster platform | AWS Load Balancer Controller, External Secrets Operator, metrics-server, all using EKS Pod Identity (no static keys) |
| Observability | kube-prometheus-stack, ServiceMonitor, PrometheusRule SLO alerts, Grafana dashboard as code |
| Security | GitHub OIDC to AWS (no stored credentials), Trivy, Checkov, tflint, encrypted state and database |

## Repository layout

```
app/                     FastAPI service; in-memory store locally, PostgreSQL when DB_HOST is set
tests/                   pytest suite (runs against both stores)
Dockerfile               multi-stage, non-root image
docker-compose.yml       local stack: API + Postgres + Prometheus + Grafana
helm/taskflow/           Helm chart (values.yaml = any cluster, values-eks.yaml = AWS overlay)
argocd/root-app.yaml     app of apps entry point
argocd/apps/             monitoring + taskflow Applications (EKS)
argocd/local/            kind variant
terraform/bootstrap/     one-time: S3 state bucket + GitHub OIDC plan role
terraform/               VPC, EKS, RDS, Secrets Manager, LB Controller, External Secrets, ArgoCD
monitoring/              Prometheus config for docker compose
.github/workflows/       CI/CD and Terraform pipelines
```

## Run locally

```bash
docker compose up --build
```

- API docs: http://localhost:8000/docs
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (the "TaskFlow API" dashboard is pre-loaded)

Tests:

```bash
pip install -r requirements-dev.txt
ruff check . && pytest                      # in-memory store
DB_HOST=localhost DB_PASSWORD=... pytest    # also runs every test against PostgreSQL
```

GitOps on a free local cluster (needs kind): `./scripts/kind-up.sh`

## Deploy to AWS EKS

> **Cost:** about $6-7 a day while running (EKS control plane, NAT gateway, 2 Spot nodes,
> RDS db.t4g.micro, ALB). Destroy it when you're done (step 6).

**Prerequisites:** an AWS account with admin access through `aws configure sso`, plus Terraform
1.10 or newer, kubectl and Helm.

### 1. Bootstrap (once)

```bash
cd terraform/bootstrap
terraform init && terraform apply
```

Outputs: `state_bucket` and `github_plan_role_arn`. To let CI run `terraform plan`, save
them as GitHub repository variables `TF_STATE_BUCKET` and `AWS_PLAN_ROLE_ARN`.

### 2. Provision the platform (about 20 minutes)

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
terraform init -backend-config="bucket=<state_bucket>"
terraform plan
terraform apply
aws eks update-kubeconfig --region ap-northeast-1 --name taskflow-dev
kubectl get nodes
```

This creates the VPC, EKS, RDS and the database secret, and installs the AWS Load Balancer
Controller, External Secrets and ArgoCD.

### 3. Hand over to GitOps

```bash
kubectl apply -f argocd/root-app.yaml
kubectl -n argocd get applications -w      # wait for monitoring + taskflow: Synced / Healthy
```

ArgoCD UI:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
kubectl -n argocd port-forward svc/argocd-server 8080:443   # https://localhost:8080 (user: admin)
```

### 4. Verify

```bash
ALB=$(kubectl -n taskflow get ingress taskflow -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
curl http://$ALB/ready                       # {"status":"ready",...}: the database is connected
curl -X POST http://$ALB/api/tasks -H 'content-type: application/json' -d '{"title":"hello EKS"}'
kubectl -n taskflow get pods,hpa
```

Grafana: `kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80`. The password is
in the `monitoring-grafana` secret.

### 5. Watch the GitOps loop

Change the app and push. CI builds and scans the image, then commits the new tag. ArgoCD rolls
it out with no downtime (`maxUnavailable: 0`, readiness probes, PodDisruptionBudget). To roll
back, revert the deploy commit.

### 6. Tear down

```bash
kubectl delete -f argocd/root-app.yaml       # removes the app and its ALB first
kubectl -n taskflow get ingress              # wait until nothing is left
cd terraform && terraform destroy
```

## Design decisions

- **GitOps over push-based deploys:** the cluster pulls its desired state from Git, so CI
  never holds cluster credentials and every deployment is an auditable commit.
- **Terraform for the platform, ArgoCD for workloads:** components that need AWS IAM
  wiring (LB Controller, External Secrets, ArgoCD itself) are installed by Terraform together
  with their Pod Identity roles. Everything else is delivered from Git by ArgoCD.
- **No long-lived secrets anywhere:** CI reaches AWS through OIDC, pods reach AWS through
  EKS Pod Identity, and the database password goes from Secrets Manager into the cluster
  through External Secrets.
- **Separate liveness and readiness:** `/health` only checks the process is alive, while
  `/ready` checks the database. A database outage takes pods out of the load balancer but
  doesn't restart them in a loop.
- **Tokyo region, Spot nodes, a single NAT gateway outside prod:** low latency for users
  in Japan and a cheap dev environment. The same code switches to Multi-AZ RDS, deletion
  protection and one NAT gateway per AZ when `environment = "prod"`.
- **Hardened pods:** non-root, read-only root filesystem, all capabilities dropped,
  `RuntimeDefault` seccomp profile.

## Roadmap

- HTTPS with Route 53 and AWS Certificate Manager on the ALB
- Argo Rollouts canary releases driven by Prometheus analysis
- Karpenter instead of the managed node group
- Database migrations with Alembic
- OpenTelemetry tracing
