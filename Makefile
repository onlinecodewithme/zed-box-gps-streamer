.PHONY: run install uninstall test status logs restart stop clean help

# ─── Default ────────────────────────────────────────────────
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

# ─── Development ────────────────────────────────────────────
run: ## Run the GPS streamer (foreground)
	python3 -m gps_streamer --config config/config.yaml

run-debug: ## Run with debug logging
	LOG_LEVEL=DEBUG python3 -m gps_streamer --config config/config.yaml

test: ## Run tests
	python3 -m pytest tests/ -v

# ─── Deployment ─────────────────────────────────────────────
install: ## Install as systemd service (requires sudo)
	sudo bash scripts/install.sh

uninstall: ## Remove systemd service (requires sudo)
	sudo bash scripts/uninstall.sh

# ─── Service Management ────────────────────────────────────
start: ## Start the systemd service
	sudo systemctl start gps-streamer

stop: ## Stop the systemd service
	sudo systemctl stop gps-streamer

restart: ## Restart the systemd service
	sudo systemctl restart gps-streamer

status: ## Show service status
	@systemctl status gps-streamer --no-pager || true

logs: ## Follow service logs
	journalctl -u gps-streamer -f

# ─── Utilities ──────────────────────────────────────────────
health: ## Check GPS streamer health
	@curl -s http://localhost:8080/api/health | python3 -m json.tool 2>/dev/null || echo "Service not reachable"

position: ## Get latest GPS position
	@curl -s http://localhost:8080/api/position | python3 -m json.tool 2>/dev/null || echo "Service not reachable"

subscribe: ## Run ZMQ subscriber (test)
	python3 clients/zmq_subscriber.py --host localhost -v

clean: ## Remove Python cache files
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name '*.pyc' -delete 2>/dev/null || true
