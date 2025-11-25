.PHONY: test test-unit test-integration install

install:
	pip install -r requirements.txt

test: test-unit test-integration

test-unit:
	pytest tests/test_mistral_client.py -v -m "not integration"

test-integration:
	@if [ -z "$$MISTRAL_API_KEY" ]; then \
		echo "Skipping integration tests (MISTRAL_API_KEY not set)"; \
	else \
		pytest tests/test_integration_mistral.py -v -m integration; \
	fi

test-all:
	pytest tests/ -v


