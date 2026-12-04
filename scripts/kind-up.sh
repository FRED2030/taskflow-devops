#!/usr/bin/env bash
# Spin up the whole platform locally on kind (Kubernetes in Docker):
# cluster -> ArgoCD -> TaskFlow app synced from GitHub via GitOps.
set -euo pipefail

CLUSTER=taskflow

if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER"
fi

kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n argocd --server-side \
  -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
kubectl -n argocd rollout status deploy/argocd-server --timeout=300s

kubectl apply -f argocd/local/taskflow.yaml

echo
echo "ArgoCD admin password:"
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
echo "UI:  kubectl -n argocd port-forward svc/argocd-server 8080:443  ->  https://localhost:8080"
echo "App: kubectl -n taskflow port-forward svc/taskflow 8000:80     ->  http://localhost:8000/docs"
