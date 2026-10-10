# Runbook

TODO：启动 / 部署 / 备份 / 恢复 / 排障

## 技术债

- dev 阶段 WorkPilot 复用 `infra/compose/.env` 的 MinIO root 凭据（`MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY`）；W7 生产环境必须改为独立的、按 bucket 收敛权限的 access key，不再使用 root 凭据。
