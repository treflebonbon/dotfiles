{ pkgs, ... }:

{
  packages = with pkgs; [
    # Kubernetes
    kubectl
    kubernetes-helm
    kustomize
    skaffold
    k9s

    # Cloud
    flyctl
    # AWS skills は apm.yml が管理するため、agent-toolkit（>= 2.35）不在の 26.05 版で足りる。
    awscli2

    # DevPod
    devpod
  ];
}
