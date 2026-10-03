.DEFAULT_GOAL := help
PROJECT ?= $(notdir $(CURDIR))
COMPOSE := docker compose -p $(PROJECT) -f deploy/docker-compose.yml

.PHONY: help bootstrap dev test lint up down logs eval backup

help: ## 列出所有命令
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*## "}{printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

bootstrap: ## 初始化本地环境（复制 .env、检查依赖）
	@bash scripts/bootstrap.sh

dev: ## 本地开发启动（Day07 接入 apps/api）
	@echo "TODO: dev"

test: ## 运行测试（Day07 接入 pytest）
	@echo "TODO: test"

lint: ## 代码检查（Day07 接入 ruff）
	@echo "TODO: lint"

up: ## 启动 compose 服务
	$(COMPOSE) up -d

down: ## 停止并移除 compose 服务
	$(COMPOSE) down

logs: ## 跟踪 compose 日志
	$(COMPOSE) logs -f --tail=100

eval: ## 运行评测（W5 接入）
	@echo "TODO: eval"

backup: ## 备份数据（W7 接入 deploy/scripts/backup.sh）
	@echo "TODO: backup"
