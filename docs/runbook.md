# Runbook

TODO：备份 / 恢复 / 排障（部署见下方「部署」章节）

## 部署（Day28 起）

### 服务器信息

- 别名 `wp-prod`（Mac `~/.ssh/config` 里配置，不在此写 IP）
- 部署用户 `deploy`（无密码、无 sudo、已加 docker 组）
- 远端目录 `~/workpilot`，生产配置在 `deploy/Caddyfile.prod` + `deploy/docker-compose.prod.yml`
- 公网地址 `https://wp.<域名>`；仅开放 22/80/443

### 首次初始化清单（新服务器只做一次）

```bash
# 1) 专用密钥（Mac，若还没有）
ssh-keygen -t ed25519 -f ~/.ssh/workpilot_ed25519 -C "workpilot-deploy"

# 2) 把公钥放到管理账号（云厂商给的 root/ubuntu）
ssh-copy-id -i ~/.ssh/workpilot_ed25519.pub root@<IP>

# 3) 服务器（管理账号）初始化
curl -fsSL https://get.docker.com | sudo sh
sudo adduser --disabled-password --gecos "" deploy
sudo usermod -aG docker deploy
sudo mkdir -p /home/deploy/.ssh && sudo cp ~/.ssh/authorized_keys /home/deploy/.ssh/
sudo chown -R deploy:deploy /home/deploy/.ssh && sudo chmod 700 /home/deploy/.ssh && sudo chmod 600 /home/deploy/.ssh/authorized_keys
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' | sudo tee /etc/ssh/sshd_config.d/00-hardening.conf
sudo sshd -t && sudo sshd -T | grep -E '^(passwordauthentication|permitrootlogin)'
sudo systemctl restart ssh
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443 && sudo ufw --force enable && sudo ufw status

# 4) Mac 加别名（~/.ssh/config），之后都用 wp-prod
#   Host wp-prod
#     HostName <IP>
#     User deploy
#     IdentityFile ~/.ssh/workpilot_ed25519

# 5) 域名 A 记录：wp -> <IP>，TTL 600；dig +short wp.<域名> 返回 IP 再继续
```

### 部署（每次发布）

```bash
# 首次：把 .env.prod 传到服务器并收紧权限
ssh wp-prod 'mkdir -p ~/workpilot'
scp .env.prod wp-prod:~/workpilot/.env && ssh wp-prod 'chmod 600 ~/workpilot/.env'

# 之后每次发布一条命令
make deploy            # 等价 DEPLOY_HOST=wp-prod ./deploy/scripts/deploy.sh
```

### 查看日志

```bash
ssh wp-prod 'cd workpilot && docker compose -f deploy/docker-compose.prod.yml logs -f --tail=100 api'
```

### 证书 / 401 排查

- `curl -sI https://wp.<域名> | head -1` 应返回 `HTTP/2 401`；`curl -vI` 看证书 issuer（Let's Encrypt / ZeroSSL）
- 证书申请失败（`challenge failed` / `no such host`）：`dig +short wp.<域名>` 确认 A 记录；确认云安全组放行 80/443
- `too many certificates`：`caddy-data` 卷没持久化导致反复申请；确认 compose 有 `caddy-data` 卷，等待限流窗口
- basic auth 一直 401（密码正确）：`.env` 里 `BASIC_AUTH_HASH` 的 `$` 被插值吃掉，改单引号，或 `docker compose --env-file .env -f deploy/docker-compose.prod.yml config | grep BASIC` 检查

### 轮换 basic auth 密码

```bash
# 1) 生成新哈希（交互输入，不进 shell 历史）
docker run --rm -it caddy:2-alpine caddy hash-password

# 2) 改本地 .env.prod 的 BASIC_AUTH_HASH（单引号包裹）
# 3) 重新上传并重启
scp .env.prod wp-prod:~/workpilot/.env && ssh wp-prod 'chmod 600 ~/workpilot/.env'
make deploy
```

## 技术债

- dev 阶段 WorkPilot 复用 `infra/compose/.env` 的 MinIO root 凭据（`MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY`）；生产环境已改为独立强密码（见 `.env.prod`），后续 W7 应改为按 bucket 收敛权限的 access key，不再使用 root 凭据。
- basic auth 只是 W19 前的 Demo 门禁，无用户区分、无法单独吊销，W19 换登录系统。
