# Every check runs in a container pinned by digest: `make ci` locally runs exactly what
# .github/workflows/ci.yml runs. Nothing here needs cloud credentials or makes a cloud call.
# Needs: docker, make. Network: provider/plugin/rule downloads only.
SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
# Every `for` loop below ends its body with `|| exit 1`: macOS's bash 3.2 does not stop a loop on a
# failing command under -e, so without it a failure in infra/aws was masked by a pass in infra/gcp.
.DEFAULT_GOAL := ci
.PHONY: ci fmt init validate tftest tflint checkov trivy gate gitleaks actionlint zizmor unit lock clean

TERRAFORM_IMAGE  := hashicorp/terraform:1.17.3@sha256:6d6999dfef9c3b8c2e2b34bd13cd8c5f856b17565933d505c62add4893891a0f
TFLINT_IMAGE     := ghcr.io/terraform-linters/tflint:v0.66.0@sha256:65b9944a9274c4989492c1d79998c2801664bf8a55fddb4bd3a9e6d73a006ddc
CHECKOV_IMAGE    := bridgecrew/checkov:3.4.15@sha256:acd111fb24e3d81856817aa2fbd113f39f0d40fcc895fb7670e5421731a053bc
TRIVY_IMAGE      := aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
GITLEAKS_IMAGE   := ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
ACTIONLINT_IMAGE := rhysd/actionlint:1.7.12@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667
ZIZMOR_IMAGE     := ghcr.io/zizmorcore/zizmor:1.33.1@sha256:ecd3ffe6158de1322e05a044ed43749bee12b1dccb7e1a7859bc6ac4b2a1c516
PYTHON_IMAGE     := python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534

# Caches live outside the repo so no scanner ever reads them.
CACHE ?= $(HOME)/.cache/cwl-labs
INFRA := $(patsubst %/,%,$(sort $(dir $(wildcard infra/*/versions.tf))))

RUN      = docker run --rm -v "$(CURDIR)":/repo -w /repo
RUN_USER = $(RUN) --user "$$(id -u):$$(id -g)" -e HOME=/tmp
TF       = $(RUN_USER) -v "$(CACHE)/terraform":/plugin-cache -e TF_PLUGIN_CACHE_DIR=/plugin-cache \
           -e TF_IN_AUTOMATION=1 $(TERRAFORM_IMAGE)
TFLINT   = $(RUN_USER) -v "$(CACHE)/tflint":/tflint-plugins -e TFLINT_PLUGIN_DIR=/tflint-plugins \
           -e GITHUB_TOKEN $(TFLINT_IMAGE)
PY       = $(RUN_USER) -e PYTHONDONTWRITEBYTECODE=1 $(PYTHON_IMAGE)
GIT_SAFE = -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*'

ci: fmt validate tftest tflint checkov trivy gate gitleaks actionlint zizmor unit
	@echo "make ci: all checks passed"

$(CACHE)/%:
	@mkdir -p $@

out:
	@mkdir -p out

fmt: | $(CACHE)/terraform
	$(TF) fmt -check -recursive -diff infra

init: | $(CACHE)/terraform
	@for d in $(INFRA); do \
	  echo "== init $$d (no backend)"; \
	  $(TF) -chdir=$$d init -backend=false -input=false -lockfile=readonly -no-color >/dev/null || exit 1; \
	done

validate: init
	@for d in $(INFRA); do echo "== validate $$d"; $(TF) -chdir=$$d validate -no-color || exit 1; done

tftest: init
	@for d in $(INFRA); do echo "== test $$d"; $(TF) -chdir=$$d test -no-color || exit 1; done

tflint: | $(CACHE)/tflint
	$(TFLINT) --init --config=/repo/.tflint.hcl
	@for d in $(INFRA); do echo "== tflint $$d"; $(TFLINT) --chdir=$$d --config=/repo/.tflint.hcl || exit 1; done

# Scanners write JSON; `gate` decides, using security/exceptions.json.
checkov: | out
	$(RUN) $(CHECKOV_IMAGE) -d /repo --framework terraform github_actions --skip-path out \
	  --skip-download --soft-fail --quiet -o json > out/checkov.json
	@echo "checkov: wrote out/checkov.json"

trivy: | out $(CACHE)/trivy
	$(RUN) -v "$(CACHE)/trivy":/root/.cache/trivy $(TRIVY_IMAGE) config --quiet --format json \
	  --exit-code 0 --skip-dirs out /repo > out/trivy-config.json
	$(RUN) -v "$(CACHE)/trivy":/root/.cache/trivy $(TRIVY_IMAGE) fs --quiet --scanners vuln \
	  --format json --exit-code 0 --skip-dirs out /repo > out/trivy-fs.json
	@echo "trivy: wrote out/trivy-config.json, out/trivy-fs.json"

gate: | out
	$(PY) python tools/findings_gate.py --checkov out/checkov.json \
	  --trivy-config out/trivy-config.json --trivy-fs out/trivy-fs.json

# No exceptions for secrets: any finding fails. History, then uncommitted and staged changes.
gitleaks:
	$(RUN) $(GIT_SAFE) $(GITLEAKS_IMAGE) git --no-banner --redact --exit-code 1 /repo
	$(RUN) $(GIT_SAFE) $(GITLEAKS_IMAGE) git --no-banner --redact --exit-code 1 --pre-commit /repo
	$(RUN) $(GIT_SAFE) $(GITLEAKS_IMAGE) git --no-banner --redact --exit-code 1 --staged /repo

actionlint:
	$(RUN) $(ACTIONLINT_IMAGE) -color

zizmor:
	$(RUN) $(ZIZMOR_IMAGE) --offline .github/workflows

unit:
	$(PY) python -m unittest discover -s tests -t . -v

# Regenerate provider lock files for every platform CI or a laptop uses (after a version bump).
lock: | $(CACHE)/terraform
	@for d in $(INFRA); do \
	  $(TF) -chdir=$$d providers lock -platform=linux_amd64 -platform=linux_arm64 \
	    -platform=darwin_arm64 -platform=darwin_amd64 || exit 1; \
	done

clean:
	rm -rf out infra/*/.terraform
